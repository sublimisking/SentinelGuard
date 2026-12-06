"""Guncellemeden sonra bir kez acilan Yenilikler penceresi."""

import customtkinter as ctk

from sentinelguard.ui.theme import (
    BACKGROUND, BORDER, CARD, MUTED, PRIMARY, PRIMARY_HOVER, TEXT,
    center_window,
)


class WhatsNewWindow(ctk.CTkToplevel):
    def __init__(self, parent, version, items):
        super().__init__(parent)
        self.title("SentinelGuard | Yenilikler")
        self.configure(fg_color=BACKGROUND)
        self.resizable(False, False)
        self.transient(parent)

        ctk.CTkLabel(
            self, text=f"Yenilikler  ·  v{version}", text_color=TEXT,
            font=ctk.CTkFont(size=21, weight="bold"),
        ).pack(anchor="w", padx=24, pady=(22, 10))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent", height=300)
        body.pack(fill="both", expand=True, padx=14)
        for title, description in items:
            card = ctk.CTkFrame(
                body, fg_color=CARD, corner_radius=12,
                border_width=1, border_color=BORDER,
            )
            card.pack(fill="x", pady=(0, 10), padx=4)
            ctk.CTkLabel(
                card, text=title, text_color=TEXT,
                font=ctk.CTkFont(size=15, weight="bold"),
            ).pack(anchor="w", padx=18, pady=(14, 4))
            ctk.CTkLabel(
                card, text=description, text_color=MUTED,
                font=ctk.CTkFont(size=12), wraplength=440, justify="left",
            ).pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkButton(
            self, text="Tamam", command=self.close, fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
        ).pack(padx=24, pady=(10, 20))

        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, 540, 520, parent)
        self.lift()
        self.focus_force()

    def close(self):
        if self.winfo_exists():
            self.destroy()
