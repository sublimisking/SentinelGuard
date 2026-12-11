"""Mevcut PIN dogrulanarak yeni PIN belirlenen ayarlar penceresi."""
import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.ui.theme import entry as pin_field
from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    CARD, BORDER, TEXT, MUTED, DANGER, center_window, LAYER_1, font, button_style,
)


class PinChangeWindow(ctk.CTkToplevel):
    def __init__(self, parent, on_change):
        super().__init__(parent)
        apply_window_icon(self)
        self.on_change = on_change
        self._busy = False
        self._activate_id = None
        self.withdraw()
        self.title(t("pin_change.title"))
        self.configure(fg_color=LAYER_1)
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        center_window(self, 500, 560, parent)

        panel = ctk.CTkFrame(self, fg_color=CARD, corner_radius=10,
                            border_width=1, border_color=BORDER)
        panel.pack(fill="both", expand=True, padx=24, pady=24)
        ctk.CTkLabel(panel, text=t("pin_change.heading"), text_color=TEXT,
                     font=font(23, "semibold")).pack(pady=(24, 8))
        ctk.CTkLabel(panel, text=t("pin_change.hint"),
                     text_color=MUTED, wraplength=380).pack(pady=(0, 14))
        self.old_entry = self._entry(panel, t("pin_change.old"))
        self.new_entry = self._entry(panel, t("pin.new"))
        self.confirm_entry = self._entry(panel, t("pin_change.confirm"))
        self.feedback = ctk.CTkLabel(panel, text="", text_color=DANGER,
                                     wraplength=370)
        self.feedback.pack(padx=20, pady=10)
        self.save_button = ctk.CTkButton(
            panel, text=t("pin_change.submit"), height=42, width=350,
            **button_style("primary"), command=self.submit)
        self.save_button.pack(pady=(0, 10))
        ctk.CTkButton(panel, text=t("common.cancel"), height=36, width=350,
                     **button_style(),
                     command=self.destroy).pack(pady=(0, 16))
        self.confirm_entry.bind("<Return>", lambda event: self.submit())
        self.bind("<Escape>", lambda event: self.destroy())
        self.deiconify()
        self._activate_id = self.after(100, self._activate)

    def _entry(self, panel, label):
        ctk.CTkLabel(panel, text=label, text_color=TEXT).pack(anchor="w", padx=40)
        row = ctk.CTkFrame(panel, fg_color="transparent")
        row.pack(pady=(0, 8))
        entry = pin_field(row, width=270, height=40, show="*")
        entry.pack(side="left", padx=(0, 8))
        show_button = ctk.CTkButton(
            row, text=t("common.show"), width=72, height=40,
            **button_style(),
            command=lambda: self._toggle_visibility(entry, show_button),
        )
        show_button.pack(side="left")
        return entry

    def _toggle_visibility(self, entry, button):
        visible = bool(entry.cget("show"))
        entry.configure(show="" if visible else "*")
        button.configure(text=t("common.hide") if visible else t("common.show"))

    def _activate(self):
        self._activate_id = None
        self.lift()
        self.grab_set()
        self.old_entry.focus_set()

    def submit(self):
        if self._busy:
            return
        old_pin = self.old_entry.get()
        new_pin = self.new_entry.get()
        if new_pin != self.confirm_entry.get():
            self.feedback.configure(text=t("pin_change.mismatch"))
            return
        self._busy = True
        self.save_button.configure(state="disabled")
        try:
            changed = self.on_change(old_pin, new_pin)
        except (ValueError, RuntimeError, OSError) as error:
            self.feedback.configure(text=str(error))
        else:
            if changed:
                self.destroy()
                return
            self.feedback.configure(text=t("pin_change.wrong_current"))
            self.old_entry.delete(0, "end")
            self.old_entry.focus_set()
        finally:
            self._busy = False
            if self.winfo_exists():
                self.save_button.configure(state="normal")

    def destroy(self):
        if self._activate_id is not None:
            self.after_cancel(self._activate_id)
            self._activate_id = None
        super().destroy()
