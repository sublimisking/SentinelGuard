import hashlib
import os
import re
import secrets
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sentinelguard.updates.update_checker import (
    ReleaseAsset,
    ReleaseInfo
)
from sentinelguard.updates.update_signing import (
    MAX_SIG_BYTES,
    SIG_SUFFIX,
    SignatureError,
    verify_signature
)


MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024
CHUNK_SIZE = 64 * 1024

DEFAULT_UPDATE_DIR = Path(tempfile.gettempdir()) / "SentinelGuard-Updates"

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_RELEASE_PATH = re.compile(r"^/[^/]+/[^/]+/releases/download/", re.I)
_DIGEST = re.compile(r"^sha256:([0-9a-fA-F]{64})$")


# GitHub release dosyalarinin gercekte yonlendirildigi host
# (HEAD istegiyle dogrulandi).
ALLOWED_HOSTS = frozenset({
    "github.com",
    "release-assets.githubusercontent.com",
})


class _CheckedRedirect(HTTPRedirectHandler):
    """Her yonlendirme hedefini izlemeden once dogrular."""

    def __init__(self, check):
        super().__init__()
        self._check = check

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._check(newurl)
        return super().redirect_request(
            req, fp, code, msg, headers, newurl
        )


def urlopen(request, timeout, redirect_check=None):
    handlers = [_CheckedRedirect(redirect_check)] if redirect_check else []
    return build_opener(*handlers).open(request, timeout=timeout)


class UpdateDownloadError(RuntimeError):
    """Guncelleme dosyasi indirilemedi veya dogrulanamadi."""


def select_installer(release: ReleaseInfo) -> ReleaseAsset | None:
    """Surumdeki Windows kurulum dosyasini secer."""

    for asset in release.assets:
        name = asset.name.lower()

        # UsbShield kurulumu ayri bir yardimci paket; ana guncelleme degil.
        if name.endswith(".exe") and "setup" in name and "usbshield" not in name:
            return asset

    return None


def select_signature(
    release: ReleaseInfo,
    installer: ReleaseAsset
) -> ReleaseAsset | None:
    """Kurulum dosyasinin .sig asset'ini secer."""

    wanted = (installer.name + SIG_SUFFIX).lower()

    for asset in release.assets:
        if asset.name.lower() == wanted:
            return asset

    return None


class UpdateDownloader:

    def __init__(
        self,
        target_dir: Path | None = None,
        timeout: float = 30.0,
        require_digest: bool = True,
        public_key: bytes | None = None,
        owner: str | None = None,
        repo: str | None = None
    ):
        if timeout <= 0:
            raise ValueError("Zaman asimi pozitif olmali.")

        self.target_dir = Path(target_dir or DEFAULT_UPDATE_DIR)
        self.timeout = timeout
        self.require_digest = require_digest
        self.public_key = public_key
        self.owner = owner
        self.repo = repo

    def download(
        self,
        asset: ReleaseAsset,
        progress: Callable[[int, int | None], None] | None = None,
        sig_asset: ReleaseAsset | None = None,
        tag: str = ""
    ) -> Path:
        """Dosyayi indirir, sha256 ve ed25519 imzayi dogrular.

        Imza yoksa veya gecersizse kurulum dosyasi silinir (fail-closed).
        """

        if sig_asset is None:
            raise UpdateDownloadError(
                "Surumde imza dosyasi (.sig) yok; kurulum guvenli degil."
            )

        if not tag:
            raise UpdateDownloadError("Surum etiketi bilinmiyor.")

        if not _SAFE_NAME.match(asset.name):
            raise UpdateDownloadError(
                f"Gecersiz dosya adi: {asset.name}"
            )

        expected_hash = self._expected_hash(asset)

        if asset.size is not None and asset.size > MAX_DOWNLOAD_BYTES:
            raise UpdateDownloadError("Dosya cok buyuk.")

        self.target_dir.mkdir(parents=True, exist_ok=True)

        final_path = self.target_dir / asset.name
        token = secrets.token_hex(8)
        part_path = final_path.with_name(
            f"{final_path.name}.{token}.part"
        )
        sig_tmp = final_path.with_name(
            f"{final_path.name}.{token}.sigpart"
        )

        sig_path = final_path.with_name(final_path.name + SIG_SUFFIX)

        for target in (final_path, sig_path):
            if target.is_symlink():
                raise UpdateDownloadError(
                    "Hedef dosya sembolik baglanti; reddedildi."
                )

        hasher = hashlib.sha256()
        received = 0

        try:
            with self._open_url(asset.download_url) as response:
                out = self._create_new(part_path)

                with out:
                    while True:
                        chunk = response.read(CHUNK_SIZE)

                        if not chunk:
                            break

                        received += len(chunk)

                        if received > MAX_DOWNLOAD_BYTES:
                            raise UpdateDownloadError("Dosya cok buyuk.")

                        hasher.update(chunk)
                        out.write(chunk)

                        if progress:
                            progress(received, asset.size)

            if asset.size is not None and received != asset.size:
                raise UpdateDownloadError("Dosya boyutu tutmuyor.")

            digest_hex = hasher.hexdigest()

            if expected_hash and digest_hex != expected_hash:
                raise UpdateDownloadError("SHA256 dogrulamasi basarisiz.")

            sig_bytes = self._fetch_signature(sig_asset)
            verify_signature(
                sig_bytes, tag, asset.name, digest_hex, self.public_key
            )

            with self._create_new(sig_tmp) as handle:
                handle.write(sig_bytes)

            os.replace(sig_tmp, sig_path)
            os.replace(part_path, final_path)

        except SignatureError as error:
            self._cleanup(part_path, sig_tmp)
            raise UpdateDownloadError(
                "Imza dogrulamasi basarisiz; kurulum yapilmadi."
            ) from error

        except UpdateDownloadError:
            self._cleanup(part_path, sig_tmp)
            raise

        except HTTPError as error:
            self._cleanup(part_path, sig_tmp)
            raise UpdateDownloadError(
                f"Indirme HTTP hatasi: {error.code}"
            ) from error

        except (URLError, TimeoutError, OSError) as error:
            self._cleanup(part_path, sig_tmp)
            raise UpdateDownloadError(
                "Guncelleme indirilemedi."
            ) from error

        except BaseException:
            self._cleanup(part_path, sig_tmp)
            raise

        return final_path

    def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()

        if (
            parts.scheme != "https"
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, 443)
            or host not in ALLOWED_HOSTS
        ):
            raise UpdateDownloadError("Guvenilmeyen indirme adresi.")

    def _check_first_url(self, url: str) -> None:
        self._check_url(url)
        parts = urlsplit(url)

        if (parts.hostname or "").lower() != "github.com":
            raise UpdateDownloadError("Guvenilmeyen indirme adresi.")

        if self.owner and self.repo:
            prefix = f"/{self.owner}/{self.repo}/releases/download/"
            ok = parts.path.lower().startswith(prefix.lower())
        else:
            ok = _RELEASE_PATH.match(parts.path) is not None

        if not ok:
            raise UpdateDownloadError("Guvenilmeyen indirme adresi.")

    def _open_url(self, url: str):
        """Adresi dogrulayip acar; yonlendirme sonrasi son adresi de."""

        self._check_first_url(url)

        request = Request(
            url,
            headers={
                "Accept": "application/octet-stream",
                "User-Agent": "SentinelGuard-UpdateDownloader"
            }
        )

        response = urlopen(
            request,
            timeout=self.timeout,
            redirect_check=self._check_url
        )

        try:
            final = response.geturl()

            if not isinstance(final, str):
                raise UpdateDownloadError("Guvenilmeyen indirme adresi.")

            self._check_url(final)
        except BaseException:
            response.close()
            raise

        return response

    @staticmethod
    def _create_new(path: Path):
        """Yeni dosyayi O_EXCL ile olusturur; sembolik baglanti izlenmez."""

        if path.is_symlink():
            raise UpdateDownloadError(
                "Hedef dosya sembolik baglanti; reddedildi."
            )

        flags = (
            os.O_WRONLY | os.O_CREAT | os.O_EXCL
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )

        return os.fdopen(os.open(path, flags, 0o600), "wb")

    def _cleanup(self, *paths: Path) -> None:
        for path in paths:
            self._remove(path)

    def _fetch_signature(self, sig_asset: ReleaseAsset) -> bytes:

        if sig_asset.size is not None and sig_asset.size > MAX_SIG_BYTES:
            raise SignatureError("Imza dosyasi beklenenden buyuk.")

        with self._open_url(sig_asset.download_url) as response:
            data = response.read(MAX_SIG_BYTES + 1)

        if len(data) > MAX_SIG_BYTES:
            raise SignatureError("Imza dosyasi beklenenden buyuk.")

        return data

    def _expected_hash(self, asset: ReleaseAsset) -> str | None:

        if asset.digest is None:
            if self.require_digest:
                raise UpdateDownloadError(
                    "Dosyanin SHA256 ozeti yok, kurulum guvenli degil."
                )
            return None

        match = _DIGEST.match(asset.digest)

        if not match:
            raise UpdateDownloadError(
                f"Desteklenmeyen ozet: {asset.digest}"
            )

        return match.group(1).lower()

    @staticmethod
    def _remove(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
