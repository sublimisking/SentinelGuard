"""USB Shield registry heartbeat and status."""
import time

try:
    import winreg
except ImportError:
    winreg = None

STATE = r"SOFTWARE\SentinelGuard\UsbShield"
LEASE = STATE + "Lease"
THROTTLE = 5.0
_last_renew = None


def _open(path, access):
    return winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, access | winreg.KEY_WOW64_64KEY)


def renew(now=None, on_error=None):
    global _last_renew
    now = time.monotonic() if now is None else now
    if not winreg or (_last_renew is not None and now - _last_renew < THROTTLE):
        return
    _last_renew = now
    try:
        with _open(LEASE, winreg.KEY_SET_VALUE) as key:
            # 100 ns ticks since 1601-01-01 UTC.
            ticks = time.time_ns() // 100 + 116444736000000000
            winreg.SetValueEx(key, "Heartbeat", 0, winreg.REG_QWORD, ticks)
    except FileNotFoundError:
        pass
    except OSError as error:
        if on_error:
            on_error(error)


def release(on_error=None):
    global _last_renew
    _last_renew = None
    if not winreg:
        return
    try:
        with _open(LEASE, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "Heartbeat")
    except FileNotFoundError:
        pass
    except OSError as error:
        if on_error:
            on_error(error)


def status(on_error=None):
    if not winreg:
        return None
    try:
        with _open(STATE, winreg.KEY_READ) as key:
            state, kind = winreg.QueryValueEx(key, "State")
    except OSError as error:
        if on_error:
            on_error(error)
        return None
    return state if kind == winreg.REG_SZ and isinstance(state, str) else None
