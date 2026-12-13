"""USB Shield add-on: kalkan gorevi icin lease (heartbeat) dosyasini yeniler/siler."""
import os
import time
from pathlib import Path

ROOT = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "SentinelGuard" / "UsbShield"
LEASE = ROOT / "lease" / "heartbeat"
THROTTLE = 5.0
_last_renew = None


def renew(now=None, path=None, on_error=None):
    """Lease klasoru yoksa (eklenti kurulu degil) no-op; en cok 5 sn'de bir mtime gunceller."""
    global _last_renew
    target = LEASE if path is None else Path(path)
    now = time.monotonic() if now is None else now
    if _last_renew is not None and now - _last_renew < THROTTLE:
        return
    try:
        if not target.parent.is_dir():
            return
        target.touch()  # mevcut dosyada mtime'i gunceller
        _last_renew = now
    except OSError as error:
        _last_renew = now  # hata firtinasini da 5 sn'de bire indir
        if on_error:
            on_error(error)


def release(path=None, on_error=None):
    global _last_renew
    _last_renew = None
    try:
        Path(LEASE if path is None else path).unlink(missing_ok=True)
    except OSError as error:
        if on_error:
            on_error(error)


def status():
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\SentinelGuard\UsbShield") as key:
            state, kind = winreg.QueryValueEx(key, "State")
    except (ImportError, OSError):
        return None
    return state if kind == winreg.REG_SZ and isinstance(state, str) else None
