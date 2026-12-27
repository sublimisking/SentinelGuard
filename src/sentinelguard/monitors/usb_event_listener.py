"""USB bildirimlerini Tk mesaj dongusunden ayri bir thread uzerinde dinler."""

import logging
import ctypes
import queue
import threading
import time

import win32con
import win32gui


logger = logging.getLogger(__name__)


DBT_DEVNODES_CHANGED = 0x0007
CM_GETIDLIST_FILTER_ENUMERATOR = 0x1
CM_GETIDLIST_FILTER_PRESENT = 0x100


def present_usb_ids():
    """Takili tum USB devnode ID'leri; kurulumu engellenen/baslamayanlar dahil."""
    cm = ctypes.WinDLL("cfgmgr32")
    ulong_p = ctypes.POINTER(ctypes.c_ulong)
    cm.CM_Get_Device_ID_List_SizeW.argtypes = [
        ulong_p, ctypes.c_wchar_p, ctypes.c_ulong]
    cm.CM_Get_Device_ID_List_SizeW.restype = ctypes.c_ulong
    cm.CM_Get_Device_ID_ListW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    cm.CM_Get_Device_ID_ListW.restype = ctypes.c_ulong
    flags = CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    size = ctypes.c_ulong(0)
    cr = cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags)
    if cr:
        raise OSError(f"CM_Get_Device_ID_List_SizeW CR=0x{cr:X}")
    buf = ctypes.create_unicode_buffer(size.value)
    cr = cm.CM_Get_Device_ID_ListW("USB", buf, size, flags)
    if cr:
        raise OSError(f"CM_Get_Device_ID_ListW CR=0x{cr:X}")
    return {i for i in buf[:].split("\0") if i}


class USBEventListener:
    """Tek olay uretici: devnode listesinin anlik goruntu farki.

    Engellenen cihaz arayuz olusturmaz; yalniz DBT_DEVNODES_CHANGED gelir.
    start()/stop() yalnizca ana thread'den cagrilir (USBMonitor).
    """

    RETRY_SECONDS = 1.0
    BASELINE_DELAY = 0.2
    MAX_SCAN_FAILURES = 5

    def __init__(self, callback):
        self.callback = callback
        self.hwnd = None
        self.class_name = (
            f"SentinelGuardUSBListener_{id(self)}"
        )
        self.class_registered = False
        self._events = queue.Queue()
        self._thread = None
        self._stop_event = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._known = {}  # casefold ID -> orijinal ID
        self._rescan = threading.Event()
        self._next_retry = 0.0
        self._failures = 0
        self._clock = time.monotonic

    def _rescan_if_needed(self, now=None):
        if not self._rescan.is_set():
            return
        now = self._clock() if now is None else now
        if now < self._next_retry:
            return
        # Once temizle: tarama sirasinda gelen yeni bildirim kaybolmaz.
        self._rescan.clear()
        try:
            present = {i.casefold(): i for i in present_usb_ids()}
        except Exception as error:
            self._rescan.set()
            # Bekleme, basarisiz taramanin BITISINDEN sayilir.
            self._next_retry = self._clock() + self.RETRY_SECONDS
            self._failures += 1
            if self._failures == 1:
                logger.warning(
                    f"USB tarama hatasi (tekrar denenecek): {error}", exc_info=error
                )
            if self._failures >= self.MAX_SCAN_FAILURES:
                raise RuntimeError("USB taramasi surekli basarisiz.") from error
            return
        self._failures = 0
        new = sorted(present[k] for k in present.keys() - self._known.keys())
        gone = sorted(self._known[k] for k in self._known.keys() - present.keys())
        self._known = present
        if new:
            self._events.put(("USB_CONNECTED", ", ".join(new)))
        if gone:
            self._events.put(("USB_DISCONNECTED", ", ".join(gone)))

    def on_device_change(self, hwnd, msg, event, lparam):
        # lparam 0 gelir; agir isi burada yapma, sadece yeniden tarama iste.
        if event == DBT_DEVNODES_CHANGED:
            self._rescan.set()
        return 1

    def start(self):
        """Ana uygulama thread'inden cagrilir; kayit bitmeden donmez."""
        if self._thread is not None and self._thread.is_alive():
            if self._stop_event.is_set():
                raise RuntimeError("USB dinleyicisi henuz durmadi.")
            return

        self._clear_events()
        self._stop_event.clear()
        self._ready.clear()
        self._error = None
        self._next_retry = 0.0
        self._failures = 0
        for attempt in range(3):
            try:
                self._known = {i.casefold(): i for i in present_usb_ids()}
                break
            except Exception as error:
                if attempt == 2:
                    raise RuntimeError("USB taban listesi alinamadi.") from error
                time.sleep(self.BASELINE_DELAY)
        # Pencere olusunca ilk dongu bir kez fark alir: taban-pencere boslugu kapanir.
        self._rescan.set()
        self._thread = threading.Thread(
            target=self._run,
            name="SentinelGuardUSBListener",
            daemon=True,
        )
        self._thread.start()
        if not self._ready.wait(5.0):
            self._stop_event.set()
            raise RuntimeError("USB dinleyicisi zamaninda baslatilamadi.")
        if self._error is not None:
            self._thread.join(timeout=5.0)
            raise RuntimeError("USB dinleyicisi baslatilamadi.") from self._error
        logger.info("USB olay dinleyicisi baslatildi.")

    def _run(self):
        try:
            self._create_window()
            self._ready.set()
            while not self._stop_event.is_set():
                # Yalnizca bu thread'in mesajlari islenir; Tk'ye dokunulmaz.
                if win32gui.PumpWaitingMessages():
                    if not self._stop_event.is_set():
                        raise RuntimeError("USB mesaj dongusu beklenmedik sekilde kapandi.")
                    break
                self._rescan_if_needed()
                self._stop_event.wait(0.01)
        except Exception as error:
            self._error = error
        finally:
            try:
                self._destroy_window()
            except Exception as error:
                if self._error is None:
                    self._error = error
            self._ready.set()

    def _create_window(self):
        window_class = win32gui.WNDCLASS()
        window_class.lpszClassName = self.class_name

        window_class.lpfnWndProc = {
            win32con.WM_DEVICECHANGE:
                self.on_device_change
        }

        win32gui.RegisterClass(window_class)
        self.class_registered = True

        try:
            self.hwnd = win32gui.CreateWindow(
                self.class_name,
                "SentinelGuard USB Listener",
                win32con.WS_CAPTION,
                0, 0, 0, 0,
                0, 0, 0, None
            )

        except Exception:
            # _run finally blogu kaynaklari ayni thread uzerinde temizler.
            raise

    def process_events(self):
        """Mevcut uygulama dongusunden cagrilir; sadece kuyrugu bosaltir."""
        if self._stop_event.is_set():
            return
        if self._error is not None:
            raise RuntimeError("USB olay dinleyicisi calismiyor.") from self._error
        # Bir USB olay firtinasinda arayuzun kilitlenmesini onle.
        for _ in range(100):
            if self._stop_event.is_set():
                break
            try:
                event_type, device_path = self._events.get_nowait()
            except queue.Empty:
                break
            self.callback(event_type, device_path)

    def _clear_events(self):
        while True:
            try:
                self._events.get_nowait()
            except queue.Empty:
                return

    def stop(self):
        """Pencereyi olusturan thread'in kaynaklari kapatmasini bekle."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            if thread is threading.current_thread():
                return
            thread.join(timeout=5.0)
            if thread.is_alive():
                raise RuntimeError("USB dinleyicisi zamaninda durmadi.")
            self._thread = None
        self._clear_events()

    def _destroy_window(self):
        if self.hwnd is not None:
            win32gui.DestroyWindow(self.hwnd)
            self.hwnd = None

        if self.class_registered:
            win32gui.UnregisterClass(
                self.class_name,
                None
            )
            self.class_registered = False
