"""Guncellemeden sonra bir kez acilan Yenilikler penceresi."""

import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    BORDER, CARD, MUTED, TEXT, center_window, LAYER_1, font, button_style,
)


class WhatsNewWindow(ctk.CTkToplevel):
    def __init__(self, parent, version, items):
        super().__init__(parent)
        apply_window_icon(self)
        self.title(t("whats_new.title"))
        self.configure(fg_color=LAYER_1)
        self.resizable(False, False)
        self.transient(parent)

        panel = ctk.CTkFrame(
            self, fg_color=CARD, corner_radius=10, border_width=1, border_color=BORDER,
        )
        panel.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(
            panel, text=t("whats_new.heading", version=version), text_color=TEXT,
            font=font(23, "semibold"),
        ).pack(anchor="w", padx=24, pady=(22, 10))

        body = ctk.CTkScrollableFrame(panel, fg_color="transparent", height=300)
        body.pack(fill="both", expand=True, padx=14)
        for title, description in items:
            card = ctk.CTkFrame(
                body, fg_color=CARD, corner_radius=10,
                border_width=1, border_color=BORDER,
            )
            card.pack(fill="x", pady=(0, 10), padx=4)
            ctk.CTkLabel(
                card, text=title, text_color=TEXT,
                font=font(15, "semibold"),
            ).pack(anchor="w", padx=18, pady=(14, 4))
            ctk.CTkLabel(
                card, text=description, text_color=MUTED,
                font=font(13), wraplength=410, justify="left",
            ).pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkButton(
            panel, text=t("common.ok"), height=36, command=self.close, **button_style("primary"),
        ).pack(anchor="e", padx=24, pady=(10, 20))

        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, 540, 520, parent)
        self.lift()
        self.focus_force()

    def close(self):
        if self.winfo_exists():
            self.destroy()
