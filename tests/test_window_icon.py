import inspect
import logging
from unittest.mock import Mock

import pytest

from sentinelguard.ui import theme
from sentinelguard.ui.arm_summary_window import ArmSummaryWindow
from sentinelguard.ui.audio_settings_window import AudioSettingsWindow
from sentinelguard.ui.pin_change_window import PinChangeWindow
from sentinelguard.ui.pin_setup_window import PinSetupWindow
from sentinelguard.ui.whats_new_window import WhatsNewWindow
from sentinelguard.ui.pin_window import PinWindow
from sentinelguard.ui.main_window import MainWindow


def test_helper_swallows_errors(monkeypatch, caplog):
    monkeypatch.setattr(theme.sys, "platform", "win32")
    window = Mock()
    window.winfo_exists.return_value = True
    window.iconbitmap.side_effect = RuntimeError("boom")
    with caplog.at_level(logging.WARNING):
        theme.apply_window_icon(window)
    assert window.after.call_count == len(theme.WINDOW_ICON_DELAYS_MS)
    assert "ikonu" in caplog.text


def test_helper_swallows_after_failure(monkeypatch):
    monkeypatch.setattr(theme.sys, "platform", "win32")
    window = Mock()
    window.after.side_effect = RuntimeError("boom")
    theme.apply_window_icon(window)


def test_icon_assets_exist():
    assert theme.asset_path("icon.ico").is_file()
    assert theme.asset_path("icon_256.png").is_file()


@pytest.mark.parametrize("cls", [
    ArmSummaryWindow, AudioSettingsWindow, PinChangeWindow,
    PinSetupWindow, WhatsNewWindow, PinWindow,
])
def test_secondary_windows_apply_icon(cls):
    assert "apply_window_icon(" in inspect.getsource(cls.__init__)


def test_photo_window_applies_icon():
    assert "apply_window_icon(" in inspect.getsource(MainWindow.open_photo)
