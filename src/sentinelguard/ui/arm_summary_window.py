"""Eksik sensörlerle başlayan koruma oturumunun özeti."""

import customtkinter as ctk

from sentinelguard.ui.theme import BACKGROUND, PRIMARY, PRIMARY_HOVER, TEXT


# Pencere en fazla bu kadar acik kalir; sonra Tamam gibi kapanir.
SUMMARY_TIMEOUT_SECONDS = 10


class ArmSummaryWindow(ctk.CTkToplevel):
    def __init__(self, parent, rows, on_done):
        super().__init__(parent)
        self.title("SentinelGuard | Sensör özeti")
        self.configure(fg_color=BACKGROUND)
        self.transient(parent)
        self.resizable(False, False)
        ctk.CTkLabel(
            self, text="Koruma aktif", text_color=TEXT,
            font=ctk.CTkFont(size=19, weight="bold"),
        ).pack(anchor="w", padx=24, pady=(20, 8))
        for row in rows:
            ctk.CTkLabel(self, text=row, text_color=TEXT).pack(anchor="w", padx=24)
        suppress = ctk.CTkCheckBox(self, text="Bu uyarıyı bir daha gösterme")
        suppress.pack(anchor="w", padx=24, pady=14)

        countdown = ctk.CTkLabel(self, text="", text_color=TEXT)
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
            countdown.configure(text=f"{state['left']} sn sonra otomatik kapanır")
            state["left"] -= 1
            self.after(1000, tick_countdown)

        tick_countdown()
        self.after(SUMMARY_TIMEOUT_SECONDS * 1000, lambda: finish(True))

        ctk.CTkButton(
            self, text="Tamam", command=finish, fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
        ).pack(padx=24, pady=(0, 20))
        self.protocol("WM_DELETE_WINDOW", finish)
        self.grab_set()
