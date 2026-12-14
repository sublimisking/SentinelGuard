import math
import tkinter as tk
import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.core.pin_manager import PinStorageError
from sentinelguard.ui.theme import entry as pin_field
from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    CARD, BORDER, TEXT, MUTED, DANGER, LAYER_1, font, button_style,
)


def get_pin_status_text(security_manager):

    alarm = getattr(
        security_manager,
        "alarm_manager",
        None
    )

    if getattr(alarm, "alarm_active", False):
        return t("pin.siren_active")

    if security_manager.pin_deadline is None:
        return t("pin.siren_active")

    if security_manager.pin_timeout_triggered:
        return t("pin.siren_active")

    remaining = (
        security_manager.pin_deadline
        - security_manager.clock()
    )

    if remaining <= 0:
        return t("pin.siren_active")

    return f"00:{math.ceil(remaining):02d}"


class PinWindow:

    def __init__(
        self,
        root,
        security_manager,
        *,
        check_timeout,
        on_disarmed=None
    ):
        self.security_manager = security_manager
        self.on_disarmed = on_disarmed
        self.check_timeout = check_timeout

        self.is_visible = False
        self._after_id = None

        self.window = ctk.CTkToplevel(root)
        self.window.withdraw()
        apply_window_icon(self.window)

        self.window.title(t("pin_window.title"))
        self.window.configure(fg_color=LAYER_1)
        self.window.attributes("-fullscreen", True)
        self.window.attributes("-topmost", True)

        self.window.protocol(
            "WM_DELETE_WINDOW",
            lambda: None
        )

        self.status_var = ctk.StringVar(value="00:10")
        self.feedback_var = ctk.StringVar(value="")

        panel = ctk.CTkFrame(
            self.window,
            width=500,
            height=470,
            fg_color=CARD,
            border_width=1,
            border_color=BORDER,
            corner_radius=10
        )

        panel.place(
            relx=0.5,
            rely=0.5,
            anchor="center"
        )
        panel.pack_propagate(False)

        ctk.CTkLabel(
            panel,
            text="Sentinel Guard",
            font=font(24, "semibold"),
            text_color=TEXT
        ).pack(pady=(35, 12))

        ctk.CTkLabel(
            panel,
            text=t("pin.verification_required"),
            text_color=MUTED
        ).pack(pady=6)

        self.status_label = ctk.CTkLabel(
            panel,
            textvariable=self.status_var,
            font=font(48, "semibold"),
            text_color=TEXT
        )
        self.status_label.pack(pady=(20, 18))

        self.pin_entry = pin_field(
            panel,
            width=340,
            height=48,
            show="*",
            placeholder_text=t("pin_window.placeholder"),
            justify="center",
            font=font(20)
        )
        self.pin_entry.pack(pady=8)

        self.pin_entry.bind(
            "<Return>",
            self._submit_pin
        )

        ctk.CTkButton(
            panel,
            text=t("pin.unlock"),
            command=self._submit_pin,
            width=340,
            height=48,
            **button_style("primary"),
        ).pack(pady=14)

        ctk.CTkLabel(
            panel,
            textvariable=self.feedback_var,
            text_color=DANGER,
            wraplength=350
        ).pack(pady=8)

    def show(self):

        if not self.security_manager.is_armed:
            return

        self.is_visible = True

        self.feedback_var.set("")
        self.pin_entry.delete(0, tk.END)

        self.window.deiconify()
        self.window.lift()
        self.window.after(
            50,
            self.pin_entry.focus_force
        )

        if self._after_id is None:
            self._refresh()

    def _refresh(self):

        self._after_id = None

        if not self.is_visible:
            return

        if not self.security_manager.is_armed:
            self.hide()
            return

        self.check_timeout()

        status = get_pin_status_text(self.security_manager)
        if status != self.status_var.get():
            self.status_var.set(status)
            self.status_label.configure(text_color=DANGER if status == t("pin.siren_active") else TEXT)

        self._after_id = self.window.after(
            100,
            self._refresh
        )

    def _submit_pin(self, event=None):

        pin = self.pin_entry.get()
        self.pin_entry.delete(0, tk.END)

        try:
            accepted = self.security_manager.submit_pin(pin)

        except PinStorageError:
            self.feedback_var.set(t("pin_window.storage_error"))
            return

        if accepted:
            self.hide()

            if self.on_disarmed is not None:
                self.on_disarmed()

        else:
            wait = self._lockout_seconds()

            if wait > 0:
                self.feedback_var.set(
                    t("pin_window.lockout", seconds=wait)
                )
            else:
                self.feedback_var.set(t("pin_window.wrong"))

    def _lockout_seconds(self):
        remaining = getattr(
            self.security_manager, "lockout_remaining", None
        )

        if remaining is None:
            return 0

        value = remaining()

        if not isinstance(value, (int, float)) or value <= 0:
            return 0

        return math.ceil(value)

    def hide(self):

        self.is_visible = False

        if self._after_id is not None:
            self.window.after_cancel(self._after_id)
            self._after_id = None

        self.window.withdraw()

    def destroy(self):

        self.hide()
        self.window.destroy()
