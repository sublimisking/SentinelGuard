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


_IS_WINDOWS = os.name == "nt"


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
            locked, real_path = self._open_locked(path)

            with locked:
                try:
                    self._check_real_path(real_path, path)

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
                except UpdateInstallError:
                    raise
                except (SignatureError, OSError) as error:
                    raise UpdateInstallError(
                        "Kurulum dosyasinin imzasi dogrulanamadi; "
                        "kurulum baslatilmadi."
                    ) from error

                try:
                    self._popen(
                        self.build_command(real_path),
                        creationflags=flags,
                        close_fds=True,
                        cwd=str(real_path.parent)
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

    def _check_real_path(self, real: Path, expected: Path) -> None:
        """Kilitli tutamacin gercek yolu beklenen klasorde olmali."""

        allowed = self.allowed_dir.resolve(strict=True)

        if (
            os.path.normcase(str(real.parent)) != os.path.normcase(str(allowed))
            or os.path.normcase(real.name) != os.path.normcase(expected.name)
        ):
            raise UpdateInstallError(
                "Kurulum dosyasi guvenilir klasorde degil."
            )

    @staticmethod
    def _open_locked(path: Path):
        """(dosya, gercek yol) dondurur; yalniz okuma paylasimiyla acar.

        Windows'ta pywin32 zorunlu: yoksa kurulum reddedilir (fail-closed).
        Kilitsiz yedek yol yalniz Windows disinda kullanilir.
        """

        if not _IS_WINDOWS:
            return open(path, "rb"), path

        try:
            import msvcrt
            import pywintypes
            import win32file
        except ImportError as error:
            raise UpdateInstallError(
                "Dosya kilitleme bileseni (pywin32) yuklenemedi; "
                "guvenlik nedeniyle kurulum baslatilmadi."
            ) from error

        try:
            handle = win32file.CreateFile(
                str(path),
                win32file.GENERIC_READ,
                win32file.FILE_SHARE_READ,
                None,
                win32file.OPEN_EXISTING,
                0,
                None
            )
        except pywintypes.error as error:
            raise UpdateInstallError(
                "Kurulum dosyasi kilitlenemedi."
            ) from error

        try:
            final = win32file.GetFinalPathNameByHandle(handle, 0)
        except pywintypes.error as error:
            handle.Close()
            raise UpdateInstallError(
                "Kurulum dosyasinin gercek yolu dogrulanamadi; "
                "kurulum baslatilmadi."
            ) from error
        except BaseException:
            handle.Close()
            raise

        if final.startswith("\\\\?\\UNC\\"):
            final = "\\\\" + final[8:]
        elif final.startswith("\\\\?\\"):
            final = final[4:]

        fd = msvcrt.open_osfhandle(int(handle.Detach()), os.O_RDONLY)

        return os.fdopen(fd, "rb"), Path(final)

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
