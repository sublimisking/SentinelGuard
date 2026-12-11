"""Eksik sensörlerle başlayan koruma oturumunun özeti."""

import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    BORDER, CARD, LAYER_1, MUTED, TEXT, button_style, font,
)


# Pencere en fazla bu kadar acik kalir; sonra Tamam gibi kapanir.
SUMMARY_TIMEOUT_SECONDS = 10


class ArmSummaryWindow(ctk.CTkToplevel):
    def __init__(self, parent, rows, on_done):
        super().__init__(parent)
        apply_window_icon(self)
        self.title(t("arm_summary.title"))
        self.configure(fg_color=LAYER_1)
        self.transient(parent)
        self.resizable(False, False)
        panel = ctk.CTkFrame(
            self, fg_color=CARD, corner_radius=10, border_width=1, border_color=BORDER,
        )
        panel.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(
            panel, text=t("status.active"), text_color=TEXT,
            font=font(23, "semibold"),
        ).pack(anchor="w", padx=24, pady=(20, 8))
        for row in rows:
            ctk.CTkLabel(
                panel, text=row.replace(" ⏳ ", " "), text_color=MUTED, font=font(13),
            ).pack(anchor="w", padx=24)
        suppress = ctk.CTkCheckBox(panel, text=t("arm_summary.suppress"))
        suppress.pack(anchor="w", padx=24, pady=14)

        countdown = ctk.CTkLabel(panel, text="", text_color=MUTED)
        countdown.pack(anchor="w", padx=24)
        state = {"done": False, "left": SUMMARY_TIMEOUT_SECONDS}

        def finish(timed_out=False):
            if state["done"]:
                return
            state["done"] = True
            on_done(False if timed_out else bool(suppress.get()))

        def tick_countdown():
            if state["done"]:
                return
            countdown.configure(text=t("arm_summary.countdown", seconds=state["left"]))
            state["left"] -= 1
            self.after(1000, tick_countdown)

        tick_countdown()
        self.after(SUMMARY_TIMEOUT_SECONDS * 1000, lambda: finish(True))

        ctk.CTkButton(
            panel, text=t("common.ok"), height=36, command=finish, **button_style("primary"),
        ).pack(fill="x", padx=24, pady=(8, 20))
        self.protocol("WM_DELETE_WINDOW", finish)
        self.grab_set()
