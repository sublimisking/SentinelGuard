"""SentinelGuard ana penceresi: yalnizca gorunum ve kullanici eylemleri.

Güvenlik mantığı bu dosyada bulunmaz. Butonlar app.py'den gelen
callback'leri çağırır. status_var, işlem geri bildirimlerini taşır.
"""

from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from sentinelguard.core.alarm_sounds import GROUPS

import customtkinter as ctk

from sentinelguard.core.camera_capture import make_png_base64
from sentinelguard.updates.version_manager import APP_VERSION

from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    BACKGROUND, CARD, BORDER, PRIMARY, PRIMARY_HOVER, TEXT, MUTED, LAYER_1, LAYER_2,
    LAYER_3, LAYER_4, STRONG_BORDER, font, DANGER, button_style, asset_path,
)

# Guncel surumun yenilikleri: (baslik, aciklama)
WHATS_NEW = (
    (
        "Yeni logo",
        "SentinelGuard'ın baykuş logosu uygulama ikonu, pencere ve kenar menüde kullanılıyor.",
    ),
    (
        "Yeni görünüm",
        "Uygulama baştan tasarlandı: gece mavisi tema, yeni yazı tipi ve sade bir düzen.",
    ),
    (
        "Sensörler bir bakışta",
        "Ana sayfada her sensörün hazır, izleniyor ya da kapalı olduğu görünür. "
        "Alarmı tetikleyen sensör vurgulanır.",
    ),
    (
        "Sade güncelleme bildirimi",
        "Yeni sürüm hazır olduğunda kenar menünün altında küçük bir kart çıkar.",
    ),
    (
        "Son alarm",
        "Ana sayfanın altında son alarmın zamanı görünür.",
    ),
)

MOTION_LIGHT_WARNING = (
    "Dikkat: Ortam ışıkları tamamen kapanır ya da kameranın önü örtülürse "
    "görüntü kararır ve siren çalar. SentinelGuard kütüphane ve kafe gibi "
    "iyi aydınlatılmış yerler için tasarlandı."
)

EVENT_BG = LAYER_3

SENSOR_TRIGGERS = {
    "POWER_DISCONNECTED": "power",
    "USB_CONNECTED": "usb",
    "USB_DISCONNECTED": "usb",
    "INPUT_DETECTED": "input",
    "MOTION_DETECTED": "lift",
    "CAMERA_OBSTRUCTED": "cover",
    "PERSON_DETECTED": "cover",
}

SENSOR_OFF = {
    "off_disabled": "kapalı",
    "off_no_battery": "batarya yok",
    "off_no_adapter": "adaptör yok",
    "failed": "sensör hatası",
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
        on_get_arm_summary=None,
        on_set_arm_summary=None,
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
        self.on_get_camera_enabled = on_get_camera_enabled
        self.on_set_camera_enabled = on_set_camera_enabled
        self.on_get_motion_settings = on_get_motion_settings
        self.on_set_motion_settings = on_set_motion_settings
        # PhotoImage referanslari tutulmazsa Tk resmi siler.
        self._photo_refs = []
        self.on_check_update = on_check_update
        self.on_install_update = on_install_update
        self.update_status_var = ctk.StringVar(value="Henüz kontrol edilmedi.")

        # app.py bu iki alani kullanir.
        self.status_var = ctk.StringVar(value="Koruma kapalı.")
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
            brand, text="SentinelGuard", font=font(15, "semibold"), text_color=TEXT
        ).pack(side="left", padx=(10, 0))

        for key, name in (
            ("whatsnew", "Yenilikler"),
            ("home", "Ana Sayfa"),
            ("events", "Olay Geçmişi"),
            ("photos", "Fotoğraflar"),
            ("settings", "Ayarlar"),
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
        ctk.CTkButton(
            self.update_card, text="Güncelle", height=30,
            **button_style(), command=lambda: self.show_page("settings"),
        ).pack(fill="x", padx=10, pady=(0, 10))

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
            ("power", "Güç"),
            ("usb", "USB"),
            ("input", "Giriş"),
            ("lift", "Kaldırma"),
            ("cover", "Kamera"),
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
        if text in ("Koruma kapalı.", "Koruma kapatıldı.") or text.startswith("Koruma aktif."):
            self.home_feedback.pack_forget()
        else:
            self.home_feedback.pack(side="bottom", anchor="w")

    def set_protection_state(self, armed, alarm_active, sensor_health, trigger=None):
        state = (armed, alarm_active, dict(sensor_health), trigger)
        if state == self._protection:
            return
        previous = self._protection
        self._protection = state
        for button, callback in self._sound_buttons:
            button.configure(state="normal" if callback and not (armed or alarm_active) else "disabled")
        if alarm_active:
            status, title = "Alarm çalıyor", "SİREN AKTİF"
            description, action = "Güvenlik doğrulaması gerekiyor", "Kilidi Aç"
        elif armed:
            status, title = "Koruma devrede", "Koruma açık"
            description = (
                "Fare, klavye ya da hareket algılanır ve PIN girilmezse siren çalar, "
                "kamera fotoğraf çeker."
            )
            action = "Korumayı kapat"
        else:
            status, title = "Koruma devre dışı", "Koruma kapalı"
            description = (
                "Bilgisayarın başından kalkarken korumayı aç. PIN girilmezse siren çalar, "
                "kamera fotoğraf çeker."
            )
            action = "Korumayı aç"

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
        self.last_alarm_label.configure(text=f"Son alarm · {timestamp} · {message}")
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
            toolbar, text="Son 10 olay",
            font=font(14, "semibold"), text_color=TEXT,
        ).pack(side="left", padx=14, pady=10)

        ctk.CTkButton(
            toolbar, text="Yenile", width=90, height=34,
            **button_style("primary"),
            command=self.refresh_events,
        ).pack(side="right", padx=10, pady=8)

        self.events_list, self._events_notice = self._build_list(page)

        ctk.CTkLabel(
            page,
            text="Kayıtlar bu bilgisayarda saklanır. PIN değerleri kaydedilmez.",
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
            self._show_list_notice(self._events_notice, f"Olay geçmişi okunamadı: {error}", DANGER)
            return

        if not records:
            self._show_list_notice(self._events_notice, "Henüz kaydedilmiş güvenlik olayı yok.")
            return

        event_labels = {"PROTECTION_RESTORED": "Koruma geri yüklendi"}
        category_names = {
            "security": "GÜVENLİK",
            "alarm": "ALARM",
            "auth": "PIN",
            "system": "SİSTEM",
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
                text=event_labels.get(event.code, category_names.get(event.category, "OLAY")),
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
                item, text=event.message,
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
                item, text="Fotoğraf silinmiş veya açılamıyor.",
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
        window.title("Alarm Fotoğrafı")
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
            toolbar, text="Alarm fotoğrafları (en fazla 5)",
            font=font(14, "semibold"), text_color=TEXT,
        ).pack(side="left", padx=14, pady=10)

        ctk.CTkButton(
            toolbar, text="Yenile", width=90, height=34,
            **button_style("primary"),
            command=self.refresh_photos,
        ).pack(side="right", padx=10, pady=8)

        self.photos_list, self._photos_notice = self._build_list(page)

        ctk.CTkLabel(
            page,
            text="Fotoğraflar yalnızca bu bilgisayarda saklanır.",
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
            self._show_list_notice(self._photos_notice, f"Fotoğraflar okunamadı: {error}", DANGER)
            return

        if not photos:
            self._show_list_notice(self._photos_notice, "Henüz alarm fotoğrafı yok.")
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
                item, text="Önizleme yok", text_color=MUTED, width=150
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
            buttons, text="Büyüt", width=90, height=32,
            **button_style("primary"),
            command=lambda p=photo: self.open_photo(p),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            buttons, text="Sil", width=90, height=32,
            **button_style("danger"),
            command=lambda p=photo: self.delete_photo(p),
        ).pack(side="left")

    def _confirm_delete(self):
        return messagebox.askyesno(
            "Fotoğrafı sil",
            "Bu fotoğraf kalıcı olarak silinsin mi?",
            parent=self,
        )

    def delete_photo(self, photo):
        if self.on_delete_photo is None or not self._confirm_delete():
            return
        try:
            self.on_delete_photo(photo)
        except Exception as error:
            messagebox.showerror(
                "Silinemedi", f"Fotoğraf silinemedi: {error}", parent=self
            )
        self.refresh_photos()

    def _build_whatsnew_page(self):
        page = ctk.CTkScrollableFrame(
            self.page_container, fg_color="transparent", corner_radius=0, border_width=0,
        )
        self.pages["whatsnew"] = page

        for title, description in WHATS_NEW:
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
        ctk.CTkLabel(card, text="Alarm Sesleri", font=font(15, "semibold"), text_color=TEXT).pack(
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
                ("Seç...", "select", self.on_set_sound), ("Dinle", "preview", self.on_preview_sound),
                ("Varsayılana dön", "reset", self.on_set_sound),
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
        self._sound_labels[group].configure(text=path.name if path else "Varsayılan siren")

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
            messagebox.showerror("Alarm Sesleri", str(error), parent=self)
        except Exception:
            messagebox.showerror("Alarm Sesleri", "Ses dosyasına erişilemedi veya işlem tamamlanamadı.", parent=self)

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
            speaker_card, text="Alarm Hoparlörü",
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(23, 7))
        ctk.CTkLabel(
            speaker_card,
            text="Siren için bilgisayarınızın dahili hoparlörünü seçin.",
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 17))

        self.audio_button = ctk.CTkButton(
            speaker_card, text="Ses Çıkışını Ayarla",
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
            pin_card, text="PIN Güvenliği",
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            pin_card,
            text="Mevcut PIN’inizi doğrulayarak yeni bir PIN belirleyin.",
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 24))

        self.pin_change_button = ctk.CTkButton(
            pin_card, text="PIN Değiştir", width=215, height=43,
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
            camera_card, text="Alarm Fotoğrafı",
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            camera_card,
            text=(
                "Varsayılan olarak kapalıdır. Açarsanız alarm çaldığında kamerayla tek fotoğraf çekilir. "
                "En fazla 5 fotoğraf saklanır; fotoğraflar yalnızca bu "
                "bilgisayarda kalır."
            ),
            font=font(13), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 17))

        self.camera_switch = ctk.CTkSwitch(
            camera_card, text="Alarmda kamera fotoğrafı çek",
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
            camera_card, text="Koruma açılırken sensör özetini göster",
            text_color=TEXT, command=self._on_summary_switch,
            state="normal" if self.on_set_arm_summary else "disabled",
        )
        self.summary_switch.pack(anchor="w", padx=24, pady=(0, 24))
        if self.on_get_arm_summary is None or self.on_get_arm_summary():
            self.summary_switch.select()

        motion_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        motion_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            motion_card, text="Kaldırma Alarmı",
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            motion_card,
            text=(
                "Varsayılan olarak kapalıdır. Açarsanız kamera yalnızca koruma açıkken çalışır. Görüntü kaydedilmez "
                "ve hiçbir yere gönderilmez."
            ),
            font=font(13), text_color=MUTED,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 10))
        ctk.CTkLabel(
            motion_card, text=MOTION_LIGHT_WARNING,
            font=font(12, "semibold"), text_color=PRIMARY,
            wraplength=430, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 17))

        motion_ready = (
            self.on_get_motion_settings is not None
            and self.on_set_motion_settings is not None
        )
        self.motion_switch = ctk.CTkSwitch(
            motion_card, text="Cihaz kaldırılınca siren çal",
            text_color=TEXT, command=self._on_motion_switch,
            state="normal" if motion_ready else "disabled",
        )
        self.motion_switch.pack(anchor="w", padx=24, pady=(0, 14))
        self.motion_sensitivity = ctk.CTkSegmentedButton(
            motion_card, values=list(self._SENSITIVITY_LABELS.values()),
            command=self._on_motion_sensitivity,
            state="normal" if motion_ready else "disabled",
        )
        self.motion_sensitivity.pack(anchor="w", padx=24, pady=(0, 24))
        self._motion_enabled = False
        self._motion_level = "medium"
        if self.on_get_motion_settings is not None:
            try:
                enabled, level = self.on_get_motion_settings()
                if level in self._SENSITIVITY_LABELS:
                    self._motion_enabled, self._motion_level = bool(enabled), level
            except Exception as error:
                print(f"Kaldırma alarmı ayarı okunamadı: {error}")
        self._show_motion_state()

        update_card = ctk.CTkFrame(
            page, fg_color=CARD, corner_radius=10,
            border_width=1, border_color=BORDER,
        )
        update_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            update_card, text="Güncellemeler",
            font=font(15, "semibold"), text_color=TEXT,
        ).pack(anchor="w", padx=24, pady=(24, 7))
        ctk.CTkLabel(
            update_card, textvariable=self.update_status_var,
            font=font(13), text_color=MUTED,
        ).pack(anchor="w", padx=24, pady=(0, 17))

        buttons = ctk.CTkFrame(update_card, fg_color="transparent")
        buttons.pack(anchor="w", padx=24, pady=(0, 20))

        self.check_update_button = ctk.CTkButton(
            buttons, text="Kontrol Et", width=150, height=43,
            **button_style("outline"),
            command=self.on_check_update,
            state="normal" if self.on_check_update is not None else "disabled",
        )
        self.check_update_button.pack(side="left", padx=(0, 10))

        self.install_update_button = ctk.CTkButton(
            buttons, text="Güncelle", width=150, height=43,
            **button_style("primary_disabled"),
            command=self.on_install_update,
            state="disabled",
        )
        self.install_update_button.pack(side="left")

    def _on_summary_switch(self):
        try:
            self.on_set_arm_summary(bool(self.summary_switch.get()))
        except Exception as error:
            print(f"Özet ayarı kaydedilemedi: {error}")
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
            print(f"Kamera ayarı kaydedilemedi: {error}")
            # Kayit basarisizsa anahtar gercek durumu gostersin.
            if self.on_get_camera_enabled is not None:
                if self.on_get_camera_enabled():
                    self.camera_switch.select()
                else:
                    self.camera_switch.deselect()

    _SENSITIVITY_LABELS = {"low": "Düşük", "medium": "Orta", "high": "Yüksek"}

    def _show_motion_state(self):
        # Arayuzu son kaydedilen degerlere esitle.
        if self._motion_enabled:
            self.motion_switch.select()
        else:
            self.motion_switch.deselect()
        self.motion_sensitivity.set(self._SENSITIVITY_LABELS[self._motion_level])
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
            unavailable = SENSOR_OFF.get(state)
            highlighted = triggered or state == "failed"
            dimmed = bool(unavailable) and not highlighted
            status = unavailable or ("izleniyor" if armed else "hazır")
            value.configure(
                text="algılandı" if triggered else status,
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
            print(f"Kaldırma alarmı ayarı kaydedilemedi: {error}")
        # Basarisizsa onceki degerlere don.
        self._show_motion_state()

    def _on_motion_switch(self):
        self._save_motion(bool(self.motion_switch.get()), self._motion_level)

    def _on_motion_sensitivity(self, label):
        for key, text in self._SENSITIVITY_LABELS.items():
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
            self.update_version.configure(text=f"v{tag} hazır")
            self.update_card.pack(
                before=self.sidebar_version, side="bottom", fill="x", padx=10, pady=(0, 10)
            )
        else:
            self.update_card.pack_forget()

    def show_page(self, page_name):
        if page_name not in self.pages:
            raise ValueError(f"Bilinmeyen sayfa: {page_name}")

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
            "home": ("Ana Sayfa", ""),
            "events": ("Olay Geçmişi", "Kaydedilen güvenlik ve alarm olayları"),
            "photos": ("Fotoğraflar", "Alarm anında çekilen kamera fotoğrafları"),
            "whatsnew": ("Yenilikler", f"SentinelGuard v{APP_VERSION} ile gelenler"),
            "settings": ("Ayarlar", "SentinelGuard yapılandırması"),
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
