
import ctypes
import logging
from pathlib import Path
import sys
from functools import lru_cache

import customtkinter as ctk


LAYER_0 = "#070B1B"
LAYER_1 = "#0A0F24"
LAYER_2 = "#0E1430"
LAYER_3 = "#131B3A"
LAYER_4 = "#1A2346"
TEXT = "#DDE2EE"
MUTED = "#7A85A4"
SILVER = "#B4BDD2"
ALARM = "#E9975A"
BORDER = "#1F2848"
STRONG_BORDER = "#3B4770"

BACKGROUND = LAYER_0
CARD = LAYER_3
PRIMARY = SILVER
PRIMARY_HOVER = TEXT
SUCCESS = SILVER
DANGER = ALARM
FONT_FAMILY = "Schibsted Grotesk"
FR_PRIVATE = 0x10


def asset_path(name):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return root / "assets" / name


APP_USER_MODEL_ID = "SentinelGuard.App"
logger = logging.getLogger(__name__)
WINDOW_ICON_DELAYS_MS = (250, 700)


def apply_app_icon(root):
    """Pencere ve gorev cubugu ikonunu SentinelGuard logosu yapar."""
    if sys.platform != "win32":
        return
    try:
        # Python ile calisirken Windows uygulamayi python.exe grubuna koyar.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass
    icon = str(asset_path("icon.ico"))

    def _set():
        try:
            root.iconbitmap(bitmap=icon, default=icon)
        except Exception:
            pass
        try:
            # Gorev cubugu buyuk ikonu: yoksa Tk'nin tuy ikonu gorunur.
            import tkinter as tk
            root._sg_icon = tk.PhotoImage(file=str(asset_path("icon_256.png")))
            root.iconphoto(True, root._sg_icon)
        except Exception:
            pass

    def _win32():
        # Tk sinifinin tuy ikonunu ezmek icin ikonu dogrudan pencereye yaz.
        try:
            user32 = ctypes.windll.user32
            user32.GetParent.restype = ctypes.c_void_p
            user32.LoadImageW.restype = ctypes.c_void_p
            user32.SendMessageW.argtypes = (
                ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
            )
            user32.SetClassLongPtrW.argtypes = (
                ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
            )
            hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
            for size, kind, cls in ((256, 1, -14), (16, 0, -34)):
                hicon = user32.LoadImageW(None, icon, 1, size, size, 0x10)
                if hicon:
                    user32.SendMessageW(hwnd, 0x80, kind, hicon)
                    user32.SetClassLongPtrW(hwnd, cls, hicon)
        except Exception:
            pass

    _set()
    root.after(50, _win32)
    root.after(400, _win32)
    # CustomTkinter 200 ms sonra kendi ikonunu koyar; ustune tekrar yaziyoruz.
    root.after(300, _set)


def apply_window_icon(window):
    """Ikincil (CTkToplevel/Toplevel) pencereye SentinelGuard logosunu koyar.

    CustomTkinter CTkToplevel acildiktan ~200 ms sonra kendi ikonunu koyar;
    bu yuzden hem hemen hem de gecikmeli olarak tekrar uygulanir. Hicbir
    hata pencere acilisini bozmaz.
    """
    try:
        if sys.platform != "win32":
            return
        icon = str(asset_path("icon.ico"))

        def _apply():
            try:
                if not window.winfo_exists():
                    return
                window.iconbitmap(icon)
                import tkinter as tk
                photo = tk.PhotoImage(file=str(asset_path("icon_256.png")))
                window._sg_icon = photo  # referansi pencereye bagla
                window.iconphoto(False, photo)
            except Exception:
                logger.warning("Pencere ikonu uygulanamadi", exc_info=True)

        _apply()
        for delay in WINDOW_ICON_DELAYS_MS:
            window.after(delay, _apply)
    except Exception:
        logger.warning("Pencere ikonu planlanamadi", exc_info=True)


@lru_cache(maxsize=1)
def load_font():
    if sys.platform != "win32":
        return False
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    path = root / "assets" / "fonts" / "SchibstedGrotesk-wght.ttf"
    try:
        if not path.is_file():
            return False
        add_font = ctypes.windll.gdi32.AddFontResourceExW
        add_font.argtypes = (ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p)
        add_font.restype = ctypes.c_int
        return bool(add_font(str(path), FR_PRIVATE, None))
    except (AttributeError, OSError):
        return False


def font(size, weight="normal"):
    # Tk exposes normal and bold weights and whole pixel sizes.
    tk_weight = "bold" if weight in ("semibold", "bold") else "normal"
    return FONT_FAMILY, int(size + 0.5), tk_weight


def button_style(kind="secondary"):
    style = dict(
        corner_radius=8, font=font(13, "semibold"),
        fg_color=LAYER_4, hover_color=STRONG_BORDER, text_color=TEXT,
        border_width=1, border_color=STRONG_BORDER, text_color_disabled=MUTED,
    )
    if kind == "primary":
        style.update(fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
                     text_color=LAYER_1, border_width=0)
    elif kind == "primary_disabled":
        style.update(border_width=0)
    elif kind == "outline":
        style.update(fg_color="transparent", hover_color=LAYER_4)
    elif kind == "danger":
        style.update(text_color=DANGER, border_color=DANGER)
    return style


def entry(parent, **kwargs):
    field = ctk.CTkEntry(
        parent, corner_radius=8, fg_color=LAYER_1, border_width=1,
        border_color=BORDER, text_color=TEXT, placeholder_text_color=MUTED,
        **kwargs,
    )
    field.bind("<FocusIn>", lambda _event: field.configure(border_color=STRONG_BORDER))
    field.bind("<FocusOut>", lambda _event: field.configure(border_color=BORDER))
    return field


def configure_theme():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    theme = ctk.ThemeManager.theme
    load_font()
    theme["CTkFont"].update(family=FONT_FAMILY, size=13)
    theme["CTkLabel"].update(text_color=TEXT)
    theme["CTkSwitch"].update(
        fg_color=BORDER, progress_color=STRONG_BORDER,
        button_color=SILVER, button_hover_color=TEXT, text_color_disabled=MUTED,
    )
    theme["CTkCheckBox"].update(
        fg_color=SILVER, border_color=STRONG_BORDER, hover_color=LAYER_4,
        checkmark_color=LAYER_1, text_color=TEXT, text_color_disabled=MUTED,
    )
    theme["CTkSegmentedButton"].update(
        corner_radius=8, fg_color=BORDER, selected_color=STRONG_BORDER,
        selected_hover_color=STRONG_BORDER, unselected_color=LAYER_1,
        unselected_hover_color=LAYER_4, text_color=TEXT, text_color_disabled=MUTED,
    )
    theme["CTkOptionMenu"].update(
        corner_radius=8, fg_color=LAYER_1, button_color=LAYER_4,
        button_hover_color=STRONG_BORDER, text_color=TEXT, text_color_disabled=MUTED,
    )
    theme["DropdownMenu"].update(fg_color=LAYER_1, hover_color=LAYER_4, text_color=TEXT)
    theme["CTkScrollbar"].update(button_color=STRONG_BORDER, button_hover_color=MUTED)


def center_window(window, width, height, parent=None):
    """Pencereyi ekranda veya gorunur ust pencerede ortala."""

    window.update_idletasks()

    if parent is not None and parent.winfo_viewable():
        x = (
            parent.winfo_rootx()
            + (parent.winfo_width() - width) // 2
        )
        y = (
            parent.winfo_rooty()
            + (parent.winfo_height() - height) // 2
        )
    else:
        x = (window.winfo_screenwidth() - width) // 2
        y = (window.winfo_screenheight() - height) // 2

    window.geometry(
        f"{width}x{height}+{max(0, x)}+{max(0, y)}"
    )
