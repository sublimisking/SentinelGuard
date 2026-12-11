import hashlib
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from sentinelguard.updates.update_downloader import DEFAULT_UPDATE_DIR
from sentinelguard.updates.update_signing import (
    SIG_SUFFIX,
    MAX_SIG_BYTES,
    SignatureError,
    verify_signature
)


class UpdateInstallError(RuntimeError):
    """Kurulum baslatilamadi."""


class UpdateInstaller:
    """Inno Setup kurulumunu sessiz modda baslatir.

    Kurulum ayri surecte calisir. Uygulama hemen kapanmali ki
    kurulum dosyalari degistirebilsin. Kurulum bitince .iss
    icindeki [Run] satiri uygulamayi tekrar acar.
    """

    def __init__(
        self,
        allowed_dir: Path | None = None,
        popen: Callable[..., object] = subprocess.Popen,
        public_key: bytes | None = None
    ):
        self.allowed_dir = Path(allowed_dir or DEFAULT_UPDATE_DIR)
        self._popen = popen
        self._public_key = public_key

    def build_command(self, installer: Path) -> list[str]:
        log_path = installer.with_suffix(".log")

        return [
            str(installer),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            f"/LOG={log_path}"
        ]

    def launch(
        self,
        installer: Path,
        shutdown: Callable[[], None],
        tag: str = ""
    ) -> None:
        """Kurulumu baslatir, sonra shutdown() ile uygulamayi kapatir."""

        if sys.platform != "win32":
            raise UpdateInstallError(
                "Otomatik kurulum sadece Windows'ta calisir."
            )

        path = self._validate(installer)

        # TOCTOU: dosya yazma/silme paylasimi olmadan kilitli acilir;
        # sha256 ve imza bu tutamactan okunan baytlarla dogrulanir,
        # tutamac Popen baslayana kadar acik kalir.
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

        try:
            with self._open_locked(path) as locked:
                try:
                    if not tag:
                        raise SignatureError("Surum etiketi yok.")

                    with open(
                        path.with_name(path.name + SIG_SUFFIX), "rb"
                    ) as handle:
                        sig = handle.read(MAX_SIG_BYTES + 1)

                    verify_signature(
                        sig, tag, path.name,
                        self._hash_stream(locked), self._public_key
                    )
                except (SignatureError, OSError) as error:
                    raise UpdateInstallError(
                        "Kurulum dosyasinin imzasi dogrulanamadi; "
                        "kurulum baslatilmadi."
                    ) from error

                try:
                    self._popen(
                        self.build_command(path),
                        creationflags=flags,
                        close_fds=True,
                        cwd=str(path.parent)
                    )
                except OSError as error:
                    raise UpdateInstallError(
                        "Kurulum baslatilamadi."
                    ) from error
        except OSError as error:
            raise UpdateInstallError(
                "Kurulum dosyasi kilitlenemedi."
            ) from error

        shutdown()

    @staticmethod
    def _hash_stream(stream) -> str:
        hasher = hashlib.sha256()

        while True:
            chunk = stream.read(1024 * 1024)

            if not chunk:
                break

            hasher.update(chunk)

        return hasher.hexdigest()

    @staticmethod
    def _open_locked(path: Path):
        """Dosyayi yalniz okuma paylasimiyla acar (yazma/silme engelli).

        Windows'ta pywin32 ile; yoksa veya Windows disinda yedek yol:
        kilitsiz normal acilis.
        """

        try:
            import msvcrt
            import win32file
        except ImportError:
            return open(path, "rb")

        handle = win32file.CreateFile(
            str(path),
            win32file.GENERIC_READ,
            win32file.FILE_SHARE_READ,
            None,
            win32file.OPEN_EXISTING,
            0,
            None
        )
        fd = msvcrt.open_osfhandle(int(handle.Detach()), os.O_RDONLY)

        return os.fdopen(fd, "rb")

    def _validate(self, installer: Path) -> Path:

        try:
            path = Path(installer).resolve(strict=True)
            allowed = self.allowed_dir.resolve(strict=True)
        except OSError as error:
            raise UpdateInstallError(
                "Kurulum dosyasi bulunamadi."
            ) from error

        if not path.is_file() or path.suffix.lower() != ".exe":
            raise UpdateInstallError(
                "Kurulum dosyasi gecersiz."
            )

        if path.parent != allowed:
            raise UpdateInstallError(
                "Kurulum dosyasi guvenilir klasorde degil."
            )

        if os.path.getsize(path) == 0:
            raise UpdateInstallError("Kurulum dosyasi bos.")

        return path
