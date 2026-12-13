"""USB bildirimlerini Tk mesaj dongusunden ayri bir thread uzerinde dinler."""

import ctypes
import queue
import threading

import win32con
import win32gui
import win32gui_struct


DBT_DEVNODES_CHANGED = 0x0007
CM_GETIDLIST_FILTER_ENUMERATOR = 0x1
CM_GETIDLIST_FILTER_PRESENT = 0x100


def present_usb_ids():
    """Takili tum USB devnode ID'leri; kurulumu engellenen/baslamayanlar dahil."""
    cm = ctypes.windll.cfgmgr32
    flags = CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    size = ctypes.c_ulong(0)
    if cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags):
        raise OSError("CM_Get_Device_ID_List_SizeW basarisiz.")
    buf = ctypes.create_unicode_buffer(size.value)
    if cm.CM_Get_Device_ID_ListW("USB", buf, size, flags):
        raise OSError("CM_Get_Device_ID_ListW basarisiz.")
    return {i for i in buf[:].split("\0") if i}


class USBEventListener:

    USB_DEVICE_GUID = (
        "{A5DCBF10-6530-11D2-901F-00C04FB951ED}"
    )

    def __init__(self, callback):
        self.callback = callback
        self.hwnd = None
        self.notification_handle = None

        self.class_name = (
            f"SentinelGuardUSBListener_{id(self)}"
        )
        self.class_registered = False
        self._events = queue.Queue()
        self._thread = None
        self._stop_event = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._known = set()
        self._rescan = threading.Event()

    def _rescan_if_needed(self):
        """Engellenen cihaz arayuz olusturmaz; yalniz devnode listesi degisir.

        Normal cihazda arayuz yolu da gelir -> iki USB_CONNECTED olabilir;
        alarm zaten aktifse SecurityManager bunu FOLLOWUP sayar, zararsiz.
        """
        if not self._rescan.is_set():
            return
        self._rescan.clear()
        present = present_usb_ids()
        for instance_id in sorted(present - self._known):
            self._events.put(("USB_CONNECTED", instance_id))
        # Cikanlar da dusulur ki yeniden takilinca tekrar alarm versin.
        self._known = present

    def on_device_change(self, hwnd, msg, event, lparam):

        # lparam 0 gelir; agir isi burada yapma, sadece yeniden tarama iste.
        if event == DBT_DEVNODES_CHANGED:
            self._rescan.set()
            return 1

        if event not in (
            win32con.DBT_DEVICEARRIVAL,
            win32con.DBT_DEVICEREMOVECOMPLETE
        ):
            return 1

        if not lparam:
            return 1

        try:
            info = win32gui_struct.UnpackDEV_BROADCAST(
                lparam
            )

            if info is None:
                return 1

            if info.devicetype != (
                win32con.DBT_DEVTYP_DEVICEINTERFACE
            ):
                return 1

            device_path = getattr(info, "name", None)

            if not device_path:
                print("USB bildirimi: Cihaz yolu okunamadi.")
                return 1

            if event == win32con.DBT_DEVICEARRIVAL:
                event_type = "USB_CONNECTED"
            else:
                event_type = "USB_DISCONNECTED"

            # Windows callback'i icinde alarm veya arayuz kodu calistirma.
            if not self._stop_event.is_set():
                self._events.put((event_type, str(device_path)))

        except Exception as error:
            print(f"USB bildirim hatasi: {error}")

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
        self._rescan.clear()
        try:
            self._known = present_usb_ids()
        except OSError as error:
            print(f"USB taban listesi alinamadi: {error}")
            self._known = set()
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
        print("USB olay dinleyicisi baslatildi.")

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
                try:
                    self._rescan_if_needed()
                except OSError as error:
                    print(f"USB tarama hatasi: {error}")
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

            device_filter = (
                win32gui_struct.PackDEV_BROADCAST_DEVICEINTERFACE(
                    self.USB_DEVICE_GUID
                )
            )

            self.notification_handle = (
                win32gui.RegisterDeviceNotification(
                    self.hwnd,
                    device_filter,
                    win32con.DEVICE_NOTIFY_WINDOW_HANDLE
                )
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
        if self.notification_handle is not None:
            win32gui.UnregisterDeviceNotification(
                self.notification_handle
            )
            self.notification_handle = None

        if self.hwnd is not None:
            win32gui.DestroyWindow(self.hwnd)
            self.hwnd = None

        if self.class_registered:
            win32gui.UnregisterClass(
                self.class_name,
                None
            )
            self.class_registered = False
