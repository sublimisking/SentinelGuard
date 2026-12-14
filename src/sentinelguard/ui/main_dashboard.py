import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.ui.theme import (
    CARD, BORDER, TEXT, MUTED, SUCCESS, LAYER_1, font, button_style,
)


class MainDashboard(ctk.CTkFrame):

    def __init__(
        self,
        parent,
        on_arm,
        on_audio_settings=None
    ):

        super().__init__(
            parent,
            fg_color=LAYER_1,
            corner_radius=0
        )

        self.pack(
            fill="both",
            expand=True
        )

        # ======================================
        # UST BASLIK
        # ======================================

        header = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        header.pack(
            fill="x",
            padx=36,
            pady=(24, 14)
        )

        ctk.CTkLabel(
            header,
            text="Sentinal Guard",
            font=font(25, "semibold"),
            text_color=TEXT
        ).pack(side="left")

        ctk.CTkLabel(
            header,
            text=t("dashboard.tagline"),
            font=font(11),
            text_color=MUTED
        ).pack(side="right")

        # ======================================
        # ANA PANEL
        # ======================================

        panel = ctk.CTkFrame(
            self,
            fg_color=CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER
        )

        panel.pack(
            fill="x",
            padx=36,
            pady=8
        )

        ctk.CTkLabel(
            panel,
            text=t("dashboard.heading"),
            font=font(24, "semibold"),
            text_color=TEXT
        ).pack(pady=(22, 8))

        # ======================================
        # KORUMA DURUMU
        # ======================================

        self.status_var = ctk.StringVar(
            value=t("status.disabled")
        )

        ctk.CTkLabel(
            panel,
            textvariable=self.status_var,
            text_color=MUTED,
            font=font(14)
        ).pack(pady=(0, 14))

        # ======================================
        # SENSOR KARTLARI
        # ======================================

        sensor_frame = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        sensor_frame.pack(
            padx=20,
            pady=8
        )

        sensors = (
            (t("sensor.power"), t("dashboard.monitor.power")),
            (t("sensor.usb"), t("dashboard.monitor.usb")),
            (t("sensor.input"), t("dashboard.monitor.input"))
        )

        for icon_text, name in sensors:

            card = ctk.CTkFrame(
                sensor_frame,
                width=185,
                height=105,
                fg_color=LAYER_1,
                corner_radius=12
            )

            card.pack(
                side="left",
                padx=7
            )

            card.pack_propagate(False)

            ctk.CTkLabel(
                card,
                text=icon_text,
                font=font(22, "semibold"),
                text_color=SUCCESS
            ).pack(pady=(13, 5))

            ctk.CTkLabel(
                card,
                text=name,
                text_color=TEXT,
                font=font(13)
            ).pack()

        # ======================================
        # KORUMAYI ETKINLESTIR BUTONU
        # ======================================

        self.arm_button = ctk.CTkButton(
            panel,
            text=t("dashboard.arm"),
            width=360,
            height=46,
                        **button_style("primary"),
            command=on_arm
        )

        self.arm_button.pack(
            pady=(18, 10)
        )

        # ======================================
        # SES AYARLARI BUTONU
        # ======================================

        self.audio_button = None

        if on_audio_settings is not None:

            self.audio_button = ctk.CTkButton(
                panel,
                text=t("dashboard.audio"),
                width=360,
                height=42,
                **button_style(),
                command=on_audio_settings
            )

            self.audio_button.pack(
                pady=(0, 20)
            )

        # ======================================
        # ALT BILGI
        # ======================================

        ctk.CTkLabel(
            self,
            text=t("dashboard.footer"),
            text_color=MUTED,
            font=font(12)
        ).pack(pady=(12, 10))
