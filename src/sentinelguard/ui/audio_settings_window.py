
import customtkinter as ctk

from sentinelguard.core.i18n import t
from sentinelguard.ui.theme import apply_window_icon
from sentinelguard.ui.theme import (
    CARD, BORDER, TEXT, MUTED, DANGER, center_window, LAYER_1, font, button_style,
)


class AudioSettingsWindow(ctk.CTkToplevel):

    def __init__(
        self,
        parent,
        audio_manager,
        required=False
    ):
        super().__init__(parent)
        apply_window_icon(self)

        self.withdraw()

        self.audio_manager = audio_manager
        self.required = required
        self.saved = False

        self.output_ids = {}

        self.title(t("audio.title"))
        self.configure(fg_color=LAYER_1)
        self.resizable(False, False)
        self.transient(parent)

        center_window(self, 540, 390, parent)

        panel = ctk.CTkFrame(
            self,
            fg_color=CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER
        )
        panel.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=20
        )

        ctk.CTkLabel(
            panel,
            text=t("audio.heading"),
            font=font(24, "semibold"),
            text_color=TEXT
        ).pack(pady=(25, 8))

        ctk.CTkLabel(
            panel,
            text=t("audio.subtitle"),
            text_color=MUTED
        ).pack(pady=(0, 24))

        ctk.CTkLabel(
            panel,
            text=t("audio.device_label"),
            font=font(15, "semibold"),
            text_color=TEXT
        ).pack(anchor="w", padx=35)

        self.output_menu = ctk.CTkOptionMenu(
            panel,
            values=[t("audio.loading")],
            width=430,
            height=42,
            dynamic_resizing=False,
            font=font(13), dropdown_font=font(13)
        )
        self.output_menu.pack(pady=(10, 8))

        ctk.CTkLabel(
            panel,
            text=t("audio.device_hint"),
            text_color=MUTED,
            font=font(12)
        ).pack(pady=(0, 12))

        self.feedback = ctk.CTkLabel(
            panel,
            text="",
            text_color=DANGER,
            wraplength=430
        )
        self.feedback.pack(pady=4)

        buttons = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )
        buttons.pack(pady=(8, 15))

        ctk.CTkButton(
            buttons,
            text=t("common.refresh"),
            width=125, height=36,
            **button_style(),
            command=self.refresh_devices
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            buttons,
            text=t("audio.cancel"),
            width=125, height=36,
            **button_style(),
            command=self.destroy
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            buttons,
            text=t("common.save"),
            width=125, height=36,
            **button_style("primary"),
            command=self.save
        ).pack(side="left", padx=5)

        self.refresh_devices()

        self.deiconify()
        self.after(100, self._activate)

    def _activate(self):

        if self.winfo_exists():
            self.lift()
            self.grab_set()
            self.focus_set()

    def refresh_devices(self):

        self.feedback.configure(text="")

        previous_selection = self.output_ids.get(
            self.output_menu.get()
        )

        try:
            outputs = self.audio_manager.get_audio_outputs()

            saved_speaker = (
                self.audio_manager.load_speaker_selection()
            )

        except Exception as error:
            self.feedback.configure(
                text=t("audio.read_error", error=error)
            )
            outputs = []
            saved_speaker = None

        self.output_ids = {
            f"{index}. {device.FriendlyName}": device.id
            for index, device in enumerate(outputs, 1)
        }

        labels = list(self.output_ids)

        self.output_menu.configure(
            values=labels or [t("audio.none")]
        )

        selected_id = previous_selection or saved_speaker

        selected_label = next(
            (
                label
                for label, device_id in self.output_ids.items()
                if device_id == selected_id
            ),
            None
        )

        self.output_menu.set(
            selected_label
            or (
                labels[0]
                if labels
                else t("audio.none")
            )
        )

    def save(self):

        speaker_id = self.output_ids.get(
            self.output_menu.get()
        )

        if speaker_id is None:
            self.feedback.configure(
                text=t("audio.select_prompt")
            )
            return

        try:
            self.audio_manager.save_speaker_selection(
                speaker_id
            )

        except (OSError, ValueError, RuntimeError) as error:
            self.feedback.configure(
                text=t("audio.save_error", error=error)
            )
            return

        self.saved = True
        self.destroy()
