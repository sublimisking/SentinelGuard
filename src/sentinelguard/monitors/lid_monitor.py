"""Kapak kapanmasi ve uyku.

Koruma acikken bosta uykuya gecis engellenir. Kapak kapaninca olay gonderilir.
Windows geri cagrisi baska bir is parcaciginda gelir; yalnizca kuyruga yazar.
"""

import ctypes
import queue
from ctypes import wintypes

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
DEVICE_NOTIFY_CALLBACK = 2
PBT_POWERSETTINGCHANGE = 0x8013


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8),
    ]


# GUID_LIDSWITCH_STATE_CHANGE
_LID = _GUID(
    0xBA3E0F4D, 0xB817, 0x4094,
    (ctypes.c_ubyte * 8)(0xA2, 0xD1, 0xD5, 0x63, 0x79, 0xE6, 0xA0, 0xF3),
)


class _Setting(ctypes.Structure):
    _fields_ = [("guid", _GUID), ("length", wintypes.DWORD), ("value", wintypes.DWORD)]


_ROUTINE = ctypes.WINFUNCTYPE(
    wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p
)


class _Subscription(ctypes.Structure):
    _fields_ = [("callback", _ROUTINE), ("context", ctypes.c_void_p)]


class WindowsPower:
    """Gercek Windows cagrilari; testler bunun yerine sahtesini verir."""

    def __init__(self):
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
        self._kernel32.SetThreadExecutionState.restype = wintypes.DWORD
        self._powrprof = ctypes.WinDLL("powrprof")
        self._powrprof.PowerSettingRegisterNotification.argtypes = [
            ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        self._powrprof.PowerSettingUnregisterNotification.argtypes = [ctypes.c_void_p]

    def keep_awake(self, enabled):
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if enabled else 0)
        if not self._kernel32.SetThreadExecutionState(flags):
            raise OSError("SetThreadExecutionState")

    def subscribe(self, on_lid):
        """on_lid(acik_mi) cagrilir; Windows ilk durumu kayit sirasinda bildirir."""

        def routine(_context, kind, data):
            if kind == PBT_POWERSETTINGCHANGE and data:
                on_lid(ctypes.cast(data, ctypes.POINTER(_Setting)).contents.value != 0)
            return 0

        subscription = _Subscription(_ROUTINE(routine), None)
        handle = ctypes.c_void_p()
        code = self._powrprof.PowerSettingRegisterNotification(
            ctypes.byref(_LID), DEVICE_NOTIFY_CALLBACK,
            ctypes.byref(subscription), ctypes.byref(handle),
        )
        if code:
            raise OSError(code, "PowerSettingRegisterNotification")
        # subscription yasadikca geri cagri gecerli kalir.
        return handle, subscription

    def unsubscribe(self, token):
        self._powrprof.PowerSettingUnregisterNotification(token[0])


class LidMonitor:
    """start/check/stop yalnizca ana thread'den cagrilir."""

    def __init__(self, event_router, power=None):
        self.event_router = event_router
        self._power = power
        self._token = None
        self._states = queue.SimpleQueue()
        self._open = None

    def start_session(self):
        self.stop_session()
        if self._power is None:
            self._power = WindowsPower()
        self._states = queue.SimpleQueue()
        self._open = None
        self._power.keep_awake(True)
        self._token = self._power.subscribe(self._states.put)

    def check_lid(self):
        """Yalniz acik -> kapali gecisi olaydir; kapali baslayan (dis ekranli) degil."""
        while True:
            try:
                is_open = self._states.get_nowait()
            except queue.Empty:
                return
            was_open, self._open = self._open, is_open
            if was_open and not is_open:
                self.event_router.handle_event("LID_CLOSED")

    def stop_session(self):
        token, self._token = self._token, None
        if self._power is None:
            return
        try:
            if token is not None:
                self._power.unsubscribe(token)
        finally:
            self._power.keep_awake(False)
