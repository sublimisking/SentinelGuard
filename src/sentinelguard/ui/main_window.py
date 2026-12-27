"""SentinelGuard ana penceresi: yalnizca gorunum ve kullanici eylemleri.

Güvenlik mantığı bu dosyada bulunmaz. Butonlar app.py'den gelen
callback'leri çağırır. status_var, işlem geri bildirimlerini taşır.
"""

import logging
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from sentinelguard.core import event_text, i18n, usb_shield
from sentinelguard.core.alarm_sounds import GROUPS
from sentinelguard.core.i18n import t

import customtkinter as ctk

from sentinelguard.core.camera_capture import make_png_base64
from sentinelguard.updates.version_manager import APP_VERSION

from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    BACKGROUND, CARD, BORDER, PRIMARY, PRIMARY_HOVER, TEXT, MUTED, LAYER_1, LAYER_2,
    LAYER_3, LAYER_4, STRONG_BORDER, font, DANGER, button_style, asset_path,
)


logger = logging.getLogger(__name__)

WHATS_NEW_COUNT = 5


def whats_new_items():
    """Guncel surumun yenilikleri: (baslik, aciklama), secili dilde."""
    return tuple(
        (t(f"whats_new.{number}.title"), t(f"whats_new.{number}.body"))
        for number in range(1, WHATS_NEW_COUNT + 1)
    )


def motion_light_warning():
    return t("settings.motion.warning")


def __getattr__(name):
    # Eski sabit adlari import aninda degil, kullanildiginda secili dille hesaplanir.
    if name == "WHATS_NEW":
        return whats_new_items()
    if name == "MOTION_LIGHT_WARNING":
        return motion_light_warning()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


EVENT_BG = LAYER_3

SENSOR_TRIGGERS = {
    "POWER_DISCONNECTED": "power",
    "USB_CONNECTED": "usb",
    "USB_DISCONNECTED": "usb",
    "INPUT_DETECTED": "input",
    "MOTION_DETECTED": "lift",
    "CAMERA_OBSTRUCTED": "cover",
    "PERSON_DETECTED": "cover",
    "LID_CLOSED": "lift",
}

# Sensor durumu -> i18n anahtari.
SENSOR_OFF = {
    "off_disabled": "card.off.off_disabled",
    "off_no_battery": "card.off.off_no_battery",
    "off_no_adapter": "card.off.off_no_adapter",
    "failed": "card.off.failed",
}


class MainWindow(ctk.CTkFrame):
    def __init__(
        self,
        parent,
        on_arm,
        on_audio_settings,
        on_pin_change=None,
        on_get_events=None,
        on_list_photos=None,
        on_delete_photo=None,
        on_get_camera_enabled=None,
        on_set_camera_enabled=None,
        on_get_motion_settings=None,
        on_set_motion_settings=None,
        on_check_update=None,
        on_install_update=None,
        on_get_language=None,
        on_set_language=None,
        on_get_arm_summary=None,
        on_set_arm_summary=None,
        on_get_usb_shield=None,
        on_set_usb_shield=None,
        on_request_pin=None,
        on_get_last_alarm=None,
        on_get_sound=None, on_set_sound=None, on_preview_sound=None,
    ):
        super().__init__(parent, fg_color=BACKGROUND, corner_radius=0)

        # Butonlar olusturulmadan once callback'leri sakla.
        self.on_arm = on_arm
        self.on_request_pin = on_request_pin
        self.on_get_sound = on_get_sound
        self.on_set_sound = on_set_sound
        self.on_preview_sound = on_preview_sound
        self._sound_buttons = []
        self._protection = None
        self.on_audio_settings = on_audio_settings
        self.on_pin_change = on_pin_change
        self.on_get_events = on_get_events or (lambda: [])
        self.on_get_last_alarm = on_get_last_alarm or self._last_alarm_from_recent_events
        self.on_list_photos = on_list_photos or (lambda: [])
        self.on_delete_photo = on_delete_photo
        self.on_get_arm_summary = on_get_arm_summary
        self.on_set_arm_summary = on_set_arm_summary
        self.on_get_usb_shield = on_get_usb_shield
        self.on_set_usb_shield = on_set_usb_shield
        self.on_get_camera_enabled = on_get_camera_enabled
        self.on_set_camera_enabled = on_set_camera_enabled
        self.on_get_motion_settings = on_get_motion_settings
        self.on_set_motion_settings = on_set_motion_settings
        # PhotoImage referanslari tutulmazsa Tk resmi siler.
        self._photo_refs = []
        self.on_check_update = on_check_update
        self.on_install_update = on_install_update
        self.on_get_language = on_get_language
        self.on_set_language = on_set_language
        self.update_status_var = ctk.StringVar(value=t("update.not_checked"))

        # app.py bu iki alani kullanir.
        self.status_var = ctk.StringVar(value=t("status.disabled"))
        self.arm_button = None

        self.pages = {}
        self.nav_buttons = {}
        self.current_page = None

        self.pack(fill="both", expand=True)
        self._build_sidebar()
        self._build_content()
        self.show_page("home")

    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(
            self, width=200, fg_color=LAYER_1, corner_radius=12
        )
        sidebar.pack(side="left", fill="y", padx=(10, 10), pady=10)
        sidebar.pack_propagate(False)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=14, pady=(20, 26))
        try:
            self._logo_image = tk.PhotoImage(file=str(asset_path("logo_36.png")))
            tk.Label(
                brand, image=self._logo_image, bg=LAYER_1, bd=0, highlightthickness=0
            ).pack(side="left")
        except tk.TclError:
            ctk.CTkFrame(
                brand, width=36, height=36, corner_radius=8, fg_color=LAYER_1,
                border_width=1, border_color=STRONG_BORDER,
            ).pack(side="left")
        ctk.CTkLabel(
            brand, text="Sentinel Guard", font=font(15, "semibold"), text_color=TEXT
        ).pack(side="left", padx=(10, 0))

        for key, name in (
            ("whatsnew", t("nav.whatsnew")),
            ("home", t("nav.home")),
            ("events", t("nav.events")),
            ("photos", t("nav.photos")),
            ("settings", t("nav.settings")),
        ):
            button = ctk.CTkButton(
                sidebar,
                text=name,
                height=38,
                corner_radius=8,
                fg_color="transparent",
                hover_color=LAYER_3,
                font=font(14),
                text_color=MUTED,
                anchor="w",
                command=lambda page=key: self.show_page(page),
            )
            button.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[key] = button

        self.sidebar_version = ctk.CTkLabel(
            sidebar,
            text=f"v{APP_VERSION}",
            font=font(11),
            text_color=MUTED,
        )
        self.sidebar_version.pack(side="bottom", pady=(8, 14))

        self.update_card = ctk.CTkFrame(sidebar, fg_color=LAYER_3, corner_radius=10)
        self.update_version = ctk.CTkLabel(
            self.update_card, text="", font=font(14, "medium"), text_color=TEXT,
        )
        self.update_version.pack(anchor="w", padx=10, pady=(8, 2))
        ctk.CTkLabel(
            self.update_card, textvariable=self.update_status_var, font=font(11),
            text_color=MUTED, wraplength=150, justify="left",
        ).pack(anchor="w", padx=10, pady=(0, 6))
        self.sidebar_update_button = ctk.CTkButton(
            self.update_card, text=t("update.button"), height=30,
            **button_style(), command=self.on_install_update,
            state="normal" if self.on_install_update else "disabled",
        )
        self.sidebar_update_button.pack(fill="x", padx=10, pady=(0, 10))

    def _build_content(self):
        content = ctk.CTkFrame(
            self, fg_color=LAYER_2, corner_radius=12
        )
        content.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=10)

        heading = ctk.CTkFrame(content, fg_color="transparent")
        heading.pack(fill="x", padx=30, pady=(26, 0))
        self.page_title = ctk.CTkLabel(
            heading,
            text="",
            font=font(24, "semibold"),
            text_color=TEXT,
        )
        self.page_title.pack(anchor="w", pady=(0, 4))

        self.page_subtitle = ctk.CTkLabel(
            heading, text="", font=font(13), text_color=MUTED
        )

        self.page_container = ctk.CTkFrame(
            content, fg_color="transparent"
        )
        self.page_container.pack(
            fill="both", expand=True, padx=30, pady=(0, 22)
        )

        self._build_home_page()
        self._build_events_page()
        self._build_photos_page()
        self._build_whatsnew_page()
        self._build_settings_page()

    def _build_home_page(self):
        page = ctk.CTkFrame(self.page_container, fg_color="transparent")
        self.pages["home"] = page

        self.hero = ctk.CTkFrame(
            page, fg_color=LAYER_3, corner_radius=12, border_color=DANGER,
        )
        self.hero.pack(fill="x", pady=(0, 12))

        body = ctk.CTkFrame(self.hero, fg_color="transparent")
        body.pack(fill="x", padx=34, pady=30)
        status = ctk.CTkFrame(body, fg_color="transparent")
        status.pack(anchor="w")
        self.status_dot = ctk.CTkFrame(status, width=10, height=10, corner_radius=5)
        self.status_dot.pack(side="left", padx=(0, 8))
        self.hero_status = ctk.CTkLabel(status, text="", font=font(13), height=18)
        self.hero_status.pack(side="left")
        self.hero_title = ctk.CTkLabel(
            body, text="", font=font(52, "bold"), text_color=TEXT, anchor="w",
        )
        self.hero_title.pack(fill="x", pady=(4, 4))
        description_slot = ctk.CTkFrame(body, fg_color="transparent", height=42)
        description_slot.pack(fill="x")
        description_slot.pack_propagate(False)
        self.hero_description = ctk.CTkLabel(
            description_slot, text="", font=font(13), text_color=MUTED, anchor="w",
            justify="left", wraplength=480,
        )
        self.hero_description.pack(fill="x")
        body.bind("<Configure>", lambda event: self.hero_description.configure(
            wraplength=max(1, event.width)
        ))

        self.arm_button = ctk.CTkButton(
            body, height=44, width=154, corner_radius=8, font=font(15, "semibold"),
            border_color=STRONG_BORDER, text_color_disabled=MUTED,
        )
        self.arm_button.pack(anchor="w", pady=(16, 0))

        self.home_feedback = ctk.CTkLabel(
            page, textvariable=self.status_var, font=font(13), text_color=MUTED,
            anchor="w", justify="left", wraplength=510,
        )
        self._status_trace = self.status_var.trace_add("write", self._refresh_home_feedback)

        sensor_frame = ctk.CTkFrame(page, fg_color="transparent")
        sensor_frame.pack(fill="x")
        for column in range(3):
            sensor_frame.grid_columnconfigure(column, weight=1, uniform="sensor")

        sensors = (
            ("power", t("sensor.power")),
            ("usb", t("sensor.usb")),
            ("input", t("sensor.input")),
            ("lift", t("card.lift")),
            ("cover", t("card.cover")),
        )
        self._sensor_labels = {}
        for index, (key, name) in enumerate(sensors):
            row, column = divmod(index, 3)
            card = ctk.CTkFrame(sensor_frame, fg_color=LAYER_3, corner_radius=10)
            gap = (0 if column == 0 else 5, 0 if column == 2 else 5)
            card.grid(row=row, column=column, sticky="nsew", padx=gap, pady=(0, 10))
            name_label = ctk.CTkLabel(
                card, text=name, font=font(13), text_color=MUTED, height=16,
            )
            name_label.pack(anchor="w", padx=12, pady=(9, 2))
            value = ctk.CTkLabel(
                card, text="", font=font(14.5, "semibold"),
                text_color=TEXT, height=20, justify="left",
            )
            value.pack(anchor="w", padx=12, pady=(0, 9))
            card.bind("<Configure>", lambda event, label=value: label.configure(
                wraplength=max(1, event.width - 24)
            ))
            self._sensor_labels[key] = (name_label, value)
        self._motion_card_labels = {
            key: self._sensor_labels[key] for key in ("lift", "cover")
        }
        self._sensor_fonts = (font(14.5), font(14.5, "semibold"))

        self.last_alarm_row = ctk.CTkFrame(page, fg_color="transparent")
        ctk.CTkFrame(
            self.last_alarm_row, width=8, height=8, corner_radius=4, fg_color=DANGER,
        ).pack(side="left", padx=(0, 8))
        self.last_alarm_label = ctk.CTkLabel(
            self.last_alarm_row, text="", font=font(12.5), text_color=MUTED,
        )
        self.last_alarm_label.pack(side="left")
        self.set_protection_state(False, False, {})

    def destroy(self):
        self.status_var.trace_remove("write", self._status_trace)
        super().destroy()

    def _refresh_home_feedback(self, *_):
        text = self.status_var.get()
        if text in (t("status.disabled"), t("status.disarmed")) or text.startswith(
            t("status.active") + "."
        ):
            self.home_feedback.pack_forget()
        else:
            self.home_feedback.pack(side="bottom", anchor="w")

    def set_protection_state(self, armed, alarm_active, sensor_health, trigger=None):
        state = (armed, alarm_active, dict(sensor_health), trigger)
        if state == self._protection:
            return
        previous = self._protection
        self._protection = state
        if hasattr(self, "usb_shield_switch"):
            self._refresh_usb_shield_switch()
        for button, callback in self._sound_buttons:
            button.configure(state="normal" if callback and not (armed or alarm_active) else "disabled")
        if alarm_active:
            status, title = t("home.alarm.status"), t("pin.siren_active")
            description, action = t("pin.verification_required"), t("pin.unlock")
        elif armed:
            status, title = t("home.armed.status"), t("home.armed.title")
            description = t("home.armed.description")
            action = t("home.armed.action")
        else:
            status, title = t("home.disabled.status"), t("home.disabled.title")
            description = t("home.disabled.description")
            action = t("home.disabled.action")

        panel_color = LAYER_4 if armed or alarm_active else LAYER_3
        dot_color = DANGER if alarm_active else PRIMARY if armed else MUTED
        self.hero.configure(fg_color=panel_color, border_width=int(alarm_active))
        self.status_dot.configure(
            fg_color=dot_color if armed or alarm_active else panel_color,
            border_width=1, border_color=dot_color,
        )
        self.hero_status.configure(text=status, text_color=TEXT if armed else MUTED)
        self.hero_title.configure(text=title)
        self.hero_description.configure(text=description)
        outlined = armed or alarm_active
        self.arm_button.configure(
            text=action, fg_color=LAYER_4 if outlined else PRIMARY,
            hover_color=STRONG_BORDER if outlined else PRIMARY_HOVER,
            text_color=TEXT if outlined else LAYER_1, border_width=int(outlined),
            command=self.on_request_pin if outlined else self.on_arm,
            state="normal",
        )
        self._refresh_motion_cards()
        if previous is not None and previous[:2] != state[:2]:
            self._refresh_last_alarm()

    def _refresh_last_alarm(self):
        try:
            alarm = self.on_get_last_alarm()
        except Exception:
            alarm = None
        if alarm is None:
            self.last_alarm_row.pack_forget()
            return
        occurred_at, message = alarm
        try:
            timestamp = datetime.fromisoformat(occurred_at).strftime("%d.%m.%Y %H:%M")
        except (ValueError, TypeError):
            timestamp = str(occurred_at)
        self.last_alarm_label.configure(text=t(
            "home.last_alarm", time=timestamp,
            message=event_text.localize_stored(message),
        ))
        self.last_alarm_row.pack(side="bottom", fill="x")

    def _last_alarm_from_recent_events(self):
        for event in self.on_get_events():
            if event.code == "ALARM_STARTED":
                return event.occurred_at, event.message
        return None

    def _build_events_page(self):
        page = ctk.CTkFrame(self.page_container, fg_color="transparent")
        self.pages["events"] = page

        toolbar = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
        toolbar.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            toolbar, text=t("events.header"),
            font=font(14, "semibold"), text_color=TEXT,
        ).pack(side="left", padx=14, pady=10)

        ctk.CTkButton(
            toolbar, text=t("common.refresh"), width=90, height=34,
            **button_style("primary"),
            command=self.refresh_events,
        ).pack(side="right", padx=10, pady=8)

        self.events_list, self._events_notice = self._build_list(page)

        ctk.CTkLabel(
            page,
            text=t("events.footer"),
            font=font(11), text_color=MUTED,
        ).pack(anchor="w", pady=(10, 0))

    @staticmethod
    def _build_list(page):
        panel = ctk.CTkFrame(page, fg_color=LAYER_1, corner_radius=12)
        panel.pack(fill="both", expand=True)
        items = ctk.CTkScrollableFrame(panel, fg_color="transparent", corner_radius=12)
        items.pack(fill="both", expand=True, padx=4, pady=4)
        notice = ctk.CTkLabel(panel, text="", font=font(13), wraplength=470)
        return items, notice

    @staticmethod
    def _show_list_notice(notice, text, color=MUTED):
        notice.configure(text=text, text_color=color)
        notice.place(relx=0.5, rely=0.5, anchor="center")
        notice.lift()

    def refresh_events(self):
        """Olay sayfasi acilinca ve Yenile'ye basilinca calisir."""
        self._photo_refs = []
        self._events_notice.place_forget()
        for widget in self.events_list.winfo_children():
            widget.destroy()

        try:
            records = self.on_get_events()
        except Exception as error:
            self._show_list_notice(self._events_notice, t("events.read_error", error=error), DANGER)
            return

        if not records:
            self._show_list_notice(self._events_notice, t("events.empty"))
            return

        event_labels = {"PROTECTION_RESTORED": t("events.label.protection_restored")}
        category_names = {
            "security": t("events.cat.security"),
            "alarm": t("events.cat.alarm"),
            "auth": t("events.cat.auth"),
            "system": t("events.cat.system"),
        }
        category_colors = {
            "security": PRIMARY,
            "alarm": DANGER,
            "auth": PRIMARY,
            "system": MUTED,
        }

        for event in records:
            item = ctk.CTkFrame(
                self.events_list, fg_color=EVENT_BG, corner_radius=10
            )
            item.pack(fill="x", padx=7, pady=5)

            header = ctk.CTkFrame(item, fg_color="transparent")
            header.pack(fill="x", padx=14, pady=(11, 3))

            ctk.CTkLabel(
                header,
                text=event_labels.get(event.code, category_names.get(event.category, t("events.cat.other"))),
                font=font(10, "semibold"),
                text_color=category_colors.get(event.category, MUTED),
            ).pack(side="left")

            try:
                timestamp = datetime.fromisoformat(event.occurred_at).strftime(
                    "%d.%m.%Y  %H:%M:%S"
                )
            except (ValueError, TypeError):
                timestamp = str(event.occurred_at)

            ctk.CTkLabel(
                header, text=timestamp,
                font=font(11), text_color=MUTED,
            ).pack(side="right")

            ctk.CTkLabel(
                item, text=event_text.localize_stored(event.message),
                font=font(13), text_color=TEXT,
                anchor="w", justify="left", wraplength=470,
            ).pack(fill="x", padx=14, pady=(0, 12))

            photo_path = getattr(event, "photo_path", None)
            if photo_path:
                self._add_photo_preview(item, photo_path)

    def _add_photo_preview(self, item, photo_path):
        """Olay satirina kucuk resim ekler; tiklaninca tam boy acar."""
        encoded = (
            make_png_base64(photo_path, 96) if Path(photo_path).is_file() else None
        )
        if encoded is None:
            ctk.CTkLabel(
                item, text=t("photos.missing"),
                font=font(11), text_color=MUTED, anchor="w",
            ).pack(fill="x", padx=14, pady=(0, 12))
            return

        image = tk.PhotoImage(data=encoded)
        self._photo_refs.append(image)
        thumb = tk.Label(
            item, image=image, cursor="hand2", bd=0, bg=EVENT_BG,
        )
        thumb.pack(anchor="w", padx=14, pady=(0, 12))
        thumb.bind("<Button-1>", lambda _e, p=photo_path: self.open_photo(p))

    def open_photo(self, photo_path):
        encoded = make_png_base64(photo_path, 800)
        if encoded is None:
            return
        window = ctk.CTkToplevel(self)
        window.title(t("photos.viewer_title"))
        apply_window_icon(window)
        window.configure(fg_color=LAYER_1)
        image = tk.PhotoImage(data=encoded)
        label = tk.Label(window, image=image, bd=0)
        label.image = image  # referansi pencereye bagla
        label.pack()
        window.after(100, window.lift)

    def _build_photos_page(self):
        page = ctk.CTkFrame(self.page_container, fg_color="transparent")
        self.pages["photos"] = page

        toolbar = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
        toolbar.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            toolbar, text=t("photos.header"),
            font=font(14, "semibold"), text_color=TEXT,
        ).pack(side="left", padx=14, pady=10)

        ctk.CTkButton(
            toolbar, text=t("common.refresh"), width=90, height=34,
            **button_style("primary"),
            command=self.refresh_photos,
        ).pack(side="right", padx=10, pady=8)

        self.photos_list, self._photos_notice = self._build_list(page)

        ctk.CTkLabel(
            page,
            text=t("photos.footer"),
            font=font(11), text_color=MUTED,
        ).pack(anchor="w", pady=(10, 0))

    def refresh_photos(self):
        """Fotograflar sayfasi acilinca, Yenile'de ve silmeden sonra calisir."""
        self._photo_page_refs = []
        self._photos_notice.place_forget()
        for widget in self.photos_list.winfo_children():
            widget.destroy()

        try:
            photos = list(self.on_list_photos())
        except Exception as error:
            self._show_list_notice(self._photos_notice, t("photos.read_error", error=error), DANGER)
            return

        if not photos:
            self._show_list_notice(self._photos_notice, t("photos.empty"))
            return

        for photo in photos:
            self._add_photo_card(photo)

    @staticmethod
    def _photo_time_text(photo):
        stem = Path(photo).stem[:19]
        try:
            return datetime.strptime(stem, "%Y-%m-%d_%H-%M-%S").strftime(
                "%d.%m.%Y  %H:%M:%S"
            )
        except ValueError:
            return Path(photo).name

    def _add_photo_card(self, photo):
        item = ctk.CTkFrame(
            self.photos_list, fg_color=EVENT_BG, corner_radius=10
        )
        item.pack(fill="x", padx=7, pady=5)

        encoded = make_png_base64(photo, 150)
        if encoded is not None:
            image = tk.PhotoImage(data=encoded)
            self._photo_page_refs.append(image)
            thumb = tk.Label(
                item, image=image, cursor="hand2", bd=0, bg=EVENT_BG
            )
            thumb.bind("<Button-1>", lambda _e, p=photo: self.open_photo(p))
        else:
            thumb = ctk.CTkLabel(
                item, text=t("photos.no_preview"), text_color=MUTED, width=150
            )
        thumb.pack(side="left", padx=14, pady=12)

        info = ctk.CTkFrame(item, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, pady=12)

        ctk.CTkLabel(
            info, text=self._photo_time_text(photo),
            font=font(13, "semibold"), text_color=TEXT,
            anchor="w",
        ).pack(fill="x")

        buttons = ctk.CTkFrame(info, fg_color="transparent")
        buttons.pack(anchor="w", pady=(10, 0))

        ctk.CTkButton(
            buttons, text=t("photos.enlarge"), width=90, height=32,
            **button_style("primary"),
            command=lambda p=photo: self.open_photo(p),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            buttons, text=t("photos.delete"), width=90, height=32,
            **button_style("danger"),
            command=lambda p=photo: self.delete_photo(p),
        ).pack(side="left")

    def _confirm_delete(self):
        return messagebox.askyesno(
            t("photos.confirm_title"),
            t("photos.confirm_text"),
            parent=self,
        )

    def delete_photo(self, photo):
        if self.on_delete_photo is None or not self._confirm_delete():
            return
        try:
            self.on_delete_photo(photo)
        except Exception as error:
            messagebox.showerror(
                t("photos.delete_failed_title"),
                t("photos.delete_failed", error=error), parent=self
            )
        self.refresh_photos()

    def _build_whatsnew_page(self):
        page = ctk.CTkScrollableFrame(
            self.page_container, fg_color="transparent", corner_radius=0, border_width=0,
        )
        self.pages["whatsnew"] = page

        for title, description in whats_new_items():
            card = ctk.CTkFrame(
                page, fg_color=CARD, corner_radius=10,
                border_width=1, border_color=BORDER,
            )
            card.pack(fill="x", pady=(0, 10))
            ctk.CTkLabel(
                card, text=title,
                font=font(15, "semibold"), text_color=TEXT,
            ).pack(anchor="w", padx=20, pady=(16, 4))
            ctk.CTkLabel(
                card, text=description,
                font=font(13), text_color=MUTED,
                wraplength=470, justify="left",
            ).pack(anchor="w", padx=20, pady=(0, 16))

    def _build_sound_card(self, page):
        card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10, border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(card, text=t("sounds.heading"), font=font(15, "semibold"), text_color=TEXT).pack(
            anchor="w", padx=24, pady=(20, 6)
        )
        self._sound_labels = {}
        for group, name in GROUPS.items():
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=24, pady=6)
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", expand=True, fill="x")
            ctk.CTkLabel(info, text=name, font=font(13), text_color=TEXT).pack(anchor="w")
            label = ctk.CTkLabel(info, text="", font=font(12), text_color=MUTED)
            label.pack(anchor="w")
            self._sound_labels[group] = label
            self._refresh_sound(group)
            for title, action, callback in (
                (t("sounds.select"), "select", self.on_set_sound),
                (t("sounds.preview"), "preview", self.on_preview_sound),
                (t("sounds.reset"), "reset", self.on_set_sound),
            ):
                button = ctk.CTkButton(
                    row, text=title, width=56, **button_style("outline"),
                    command=lambda g=group, a=action: self._sound_action(g, a),
                    state="normal" if callback else "disabled",
                )
                button.pack(side="left", padx=3)
                self._sound_buttons.append((button, callback))

    def _refresh_sound(self, group):
        path = self.on_get_sound(group) if self.on_get_sound else None
        self._sound_labels[group].configure(text=path.name if path else t("sounds.default"))

    def _sound_action(self, group, action):
        try:
            if action == "preview":
                self.on_preview_sound(group)
                return
            source = None
            if action == "select":
                source = filedialog.askopenfilename(parent=self, filetypes=[("PCM WAV", "*.wav")])
                if not source:
                    return
            self.on_set_sound(group, source)
            self._refresh_sound(group)
        except ValueError as error:
            messagebox.showerror(t("sounds.heading"), str(error), parent=self)
        except Exception:
            messagebox.showerror(t("sounds.heading"), t("sounds.error"), parent=self)

    def _build_settings_page(self):
        # Kartlar 600px pencereye sigmiyor; kaydirilabilir sayfa.
        page = ctk.CTkScrollableFrame(
            self.page_container, fg_color="transparent", corner_radius=0, border_width=0,
        )
        self.pages["settings"] = page

        speaker_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        speaker_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            speaker_card, text=t("audio.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(23, 7))
        ctk.CTkLabel(
            speaker_card,
            text=t("settings.speaker.description"),
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 17))

        self.audio_button = ctk.CTkButton(
            speaker_card, text=t("settings.speaker.button"),
            width=215, height=43,
            **button_style("outline"),
            command=self.on_audio_settings,
        )
        self.audio_button.pack(anchor="w", padx=24, pady=(0, 24))

        self._build_sound_card(page)

        pin_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        pin_card.pack(fill="x")
        ctk.CTkLabel(
            pin_card, text=t("settings.pin.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            pin_card,
            text=t("settings.pin.description"),
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 24))

        self.pin_change_button = ctk.CTkButton(
            pin_card, text=t("pin_change.heading"), width=215, height=43,
            **button_style("outline"),
            command=self.on_pin_change,
            state="normal" if self.on_pin_change is not None else "disabled",
        )
        self.pin_change_button.pack(anchor="w", padx=24, pady=(0, 20))

        camera_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        camera_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            camera_card, text=t("settings.camera.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            camera_card,
            text=t("settings.camera.description"),
            font=font(13), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 17))

        self.camera_switch = ctk.CTkSwitch(
            camera_card, text=t("settings.camera.switch"),
            text_color=TEXT, command=self._on_camera_switch,
            state="normal" if self.on_set_camera_enabled else "disabled",
        )
        self.camera_switch.pack(anchor="w", padx=24, pady=(0, 24))
        try:
            if self.on_get_camera_enabled is not None and self.on_get_camera_enabled():
                self.camera_switch.select()
        except Exception:
            self.camera_switch.deselect()

        self.summary_switch = ctk.CTkSwitch(
            camera_card, text=t("settings.summary.switch"),
            text_color=TEXT, command=self._on_summary_switch,
            state="normal" if self.on_set_arm_summary else "disabled",
        )
        self.summary_switch.pack(anchor="w", padx=24, pady=(0, 24))
        if self.on_get_arm_summary is None or self.on_get_arm_summary():
            self.summary_switch.select()

        usb_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        usb_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            usb_card, text=t("settings.usb_shield.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            usb_card, text=t("settings.usb_shield.description"),
            font=font(13), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 10))
        ctk.CTkLabel(
            usb_card, text=t("settings.usb_shield.emergency"),
            font=font(12), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 17))
        self._usb_installed = usb_shield.status() is not None
        self.usb_shield_switch = ctk.CTkSwitch(
            usb_card, text=t("settings.usb_shield.switch"),
            text_color=TEXT, command=self._on_usb_shield_switch, state="disabled",
        )
        self.usb_shield_switch.pack(anchor="w", padx=24, pady=(0, 24 if self._usb_installed else 7))
        if not self._usb_installed:
            ctk.CTkLabel(
                usb_card, text=t("settings.usb_shield.not_installed"),
                font=font(12), text_color=MUTED,
                wraplength=430, justify="left",
            ).pack(anchor="w", padx=24, pady=(0, 24))
        if self.on_get_usb_shield is None or self.on_get_usb_shield():
            self.usb_shield_switch.select()
        self._refresh_usb_shield_switch()

        motion_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        motion_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            motion_card, text=t("settings.motion.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            motion_card,
            text=t("settings.motion.description"),
            font=font(13), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 10))
        ctk.CTkLabel(
            motion_card, text=motion_light_warning(),
            font=font(12, "semibold"), text_color=PRIMARY,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 17))

        motion_ready = (
            self.on_get_motion_settings is not None
            and self.on_set_motion_settings is not None
        )
        self.motion_switch = ctk.CTkSwitch(
            motion_card, text=t("settings.motion.switch"),
            text_color=TEXT, command=self._on_motion_switch,
            state="normal" if motion_ready else "disabled",
        )
        self.motion_switch.pack(anchor="w", padx=24, pady=(0, 14))
        self.motion_sensitivity = ctk.CTkSegmentedButton(
            motion_card, values=list(self._sensitivity_labels().values()),
            command=self._on_motion_sensitivity,
            state="normal" if motion_ready else "disabled",
        )
        self.motion_sensitivity.pack(anchor="w", padx=24, pady=(0, 24))
        self._motion_enabled = False
        self._motion_level = "medium"
        if self.on_get_motion_settings is not None:
            try:
                enabled, level = self.on_get_motion_settings()
                if level in self._sensitivity_labels():
                    self._motion_enabled, self._motion_level = bool(enabled), level
            except Exception as error:
                logger.warning(
                    f"Kaldırma alarmı ayarı okunamadı: {error}", exc_info=error
                )
        self._show_motion_state()

        update_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        update_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            update_card, text=t("update.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            update_card, textvariable=self.update_status_var,
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 17))

        buttons = ctk.CTkFrame(update_card, fg_color="transparent")
        buttons.pack(anchor="w", padx=24, pady=(0, 20))

        self.check_update_button = ctk.CTkButton(
            buttons, text=t("update.check"), width=150, height=43,
            **button_style("outline"),
            command=self.on_check_update,
            state="normal" if self.on_check_update is not None else "disabled",
        )
        self.check_update_button.pack(side="left", padx=(0, 10))

        self.install_update_button = ctk.CTkButton(
            buttons, text=t("update.button"), width=150, height=43,
            **button_style("primary_disabled"),
            command=self.on_install_update,
            state="disabled",
        )
        self.install_update_button.pack(side="left")

        self._build_language_card(page)

    def _language_choices(self):
        """(ayar degeri, gorunen ad): sistem ilk, dil adlari kendi dilinde."""
        available = i18n.available_languages()
        ordered = [code for code in ("en", "de", "tr") if code in available]
        ordered += [code for code in available if code not in ordered]
        return [
            (code, i18n.language_label(code))
            for code in (i18n.SYSTEM, *ordered)
        ]

    def _build_language_card(self, page):
        card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            card, text=t("language.heading"),
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            card, text=t("language.description"),
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 17))

        choices = self._language_choices()
        self._language_labels = {code: label for code, label in choices}
        self._language_codes = {label: code for code, label in choices}
        self.language_menu = ctk.CTkOptionMenu(
            card, values=[label for _, label in choices],
            command=self._on_language_selected,
            width=215, height=43, dynamic_resizing=False,
            font=font(13), dropdown_font=font(13),
            state="normal" if self.on_set_language else "disabled",
        )
        self.language_menu.pack(anchor="w", padx=24, pady=(0, 24))
        self._saved_language = i18n.SYSTEM
        if self.on_get_language is not None:
            try:
                saved = self.on_get_language()
                if saved in self._language_labels:
                    self._saved_language = saved
            except Exception as error:
                logger.warning(f"Dil ayari okunamadi: {error}", exc_info=error)
        self.language_menu.set(self._language_labels[self._saved_language])

    def _on_language_selected(self, label):
        code = self._language_codes.get(label)
        if code is None or self.on_set_language is None:
            return
        try:
            self.on_set_language(code)
        except Exception as error:
            logger.warning(f"Dil ayari kaydedilemedi: {error}", exc_info=error)
            self.language_menu.set(self._language_labels[self._saved_language])
            return
        self._saved_language = code
        # Canli yeniden cizim yok; mesaj yeni secilen dilde gosterilir.
        target = i18n.resolve_language(code)
        messagebox.showinfo(
            i18n.t_in(target, "language.restart_title"),
            i18n.t_in(target, "language.restart_message"),
            parent=self,
        )

    def _refresh_usb_shield_switch(self):
        # Ayarlar korunma sirasinda kilitli degil; kalkani PIN'siz kapatmayi onle.
        armed = bool(self._protection and (self._protection[0] or self._protection[1]))
        ready = self._usb_installed and self.on_set_usb_shield is not None and not armed
        self.usb_shield_switch.configure(state="normal" if ready else "disabled")

    def _on_usb_shield_switch(self):
        try:
            self.on_set_usb_shield(bool(self.usb_shield_switch.get()))
        except Exception as error:
            logger.warning(f"USB Shield ayarı kaydedilemedi: {error}", exc_info=error)
            if self.on_get_usb_shield():
                self.usb_shield_switch.select()
            else:
                self.usb_shield_switch.deselect()

    def _on_summary_switch(self):
        try:
            self.on_set_arm_summary(bool(self.summary_switch.get()))
        except Exception as error:
            logger.warning(f"Özet ayarı kaydedilemedi: {error}", exc_info=error)
            if self.on_get_arm_summary():
                self.summary_switch.select()
            else:
                self.summary_switch.deselect()

    def _on_camera_switch(self):
        if self.on_set_camera_enabled is None:
            return
        try:
            self.on_set_camera_enabled(bool(self.camera_switch.get()))
        except Exception as error:
            logger.warning(f"Kamera ayarı kaydedilemedi: {error}", exc_info=error)
            # Kayit basarisizsa anahtar gercek durumu gostersin.
            if self.on_get_camera_enabled is not None:
                if self.on_get_camera_enabled():
                    self.camera_switch.select()
                else:
                    self.camera_switch.deselect()

    @staticmethod
    def _sensitivity_labels():
        return {
            "low": t("settings.motion.low"),
            "medium": t("settings.motion.medium"),
            "high": t("settings.motion.high"),
        }

    def _show_motion_state(self):
        # Arayuzu son kaydedilen degerlere esitle.
        if self._motion_enabled:
            self.motion_switch.select()
        else:
            self.motion_switch.deselect()
        self.motion_sensitivity.set(self._sensitivity_labels()[self._motion_level])
        if self.on_set_motion_settings is not None and self.on_get_motion_settings is not None:
            self.motion_sensitivity.configure(
                state="normal" if self._motion_enabled else "disabled"
            )
        self._refresh_motion_cards()

    def _refresh_motion_cards(self):
        armed, alarm_active, health, trigger = self._protection
        motion_enabled = getattr(self, "_motion_enabled", False)
        triggered_sensor = SENSOR_TRIGGERS.get(trigger) if alarm_active else None
        for key, (_, value) in self._sensor_labels.items():
            motion_sensor = key in self._motion_card_labels
            state = health.get("motion" if motion_sensor else key)
            if motion_sensor and not motion_enabled:
                state = "off_disabled"
            triggered = key == triggered_sensor
            off_key = SENSOR_OFF.get(state)
            unavailable = t(off_key) if off_key else None
            highlighted = triggered or state == "failed"
            dimmed = bool(unavailable) and not highlighted
            status = unavailable or (t("card.watching") if armed else t("card.ready"))
            value.configure(
                text=t("card.triggered") if triggered else status,
                text_color=DANGER if highlighted else MUTED if dimmed else TEXT,
                font=self._sensor_fonts[not dimmed],
            )

    def _save_motion(self, enabled, level):
        if self.on_set_motion_settings is None:
            return
        try:
            self.on_set_motion_settings(enabled, level)
            self._motion_enabled, self._motion_level = enabled, level
        except Exception as error:
            logger.warning(
                f"Kaldırma alarmı ayarı kaydedilemedi: {error}", exc_info=error
            )
        # Basarisizsa onceki degerlere don.
        self._show_motion_state()

    def _on_motion_switch(self):
        self._save_motion(bool(self.motion_switch.get()), self._motion_level)

    def _on_motion_sensitivity(self, label):
        for key, text in self._sensitivity_labels().items():
            if text == label:
                self._save_motion(self._motion_enabled, key)
                return

    def set_update_status(self, text):
        self.update_status_var.set(text)

    def set_update_available(self, release):
        available = release is not None
        self.install_update_button.configure(
            state="normal" if available else "disabled",
            **button_style("primary" if available else "primary_disabled"),
        )
        if available:
            tag = release.tag.lstrip("vV")
            self.update_version.configure(text=t("update.ready", version=tag))
            self.update_card.pack(
                before=self.sidebar_version, side="bottom", fill="x", padx=10, pady=(0, 10)
            )
        else:
            self.update_card.pack_forget()

    def show_page(self, page_name):
        if page_name not in self.pages:
            raise ValueError(t("error.unknown_page", page=page_name))

        for page in self.pages.values():
            page.pack_forget()
        self.pages[page_name].pack(fill="both", expand=True)
        self.current_page = page_name

        if page_name == "home":
            self._refresh_last_alarm()
        elif page_name == "events":
            self.refresh_events()
        elif page_name == "photos":
            self.refresh_photos()

        titles = {
            "home": (t("nav.home"), ""),
            "events": (t("nav.events"), t("page.events.subtitle")),
            "photos": (t("nav.photos"), t("page.photos.subtitle")),
            "whatsnew": (t("nav.whatsnew"), t("page.whatsnew.subtitle", version=APP_VERSION)),
            "settings": (t("nav.settings"), t("page.settings.subtitle")),
        }
        title, subtitle = titles[page_name]
        self.page_title.configure(text=title)
        self.page_subtitle.configure(text=subtitle)
        if subtitle:
            self.page_subtitle.pack(anchor="w", pady=(0, 18))
        else:
            self.page_subtitle.pack_forget()

        for name, button in self.nav_buttons.items():
            button.configure(
                fg_color=LAYER_3 if name == page_name else "transparent",
                text_color=TEXT if name == page_name else MUTED,
                font=font(14, "semibold" if name == page_name else "normal"),
            )
