import pytest

ctk = pytest.importorskip("customtkinter")

from sentinelguard.ui.main_window import MainWindow


@pytest.fixture
def root():
    try:
        root = ctk.CTk()
    except Exception as error:  # ekran yoksa
        pytest.skip(f"Tk kullanilamiyor: {error}")
    root.withdraw()
    yield root
    root.destroy()


def make(root, state=(True, "medium"), fail=False):
    calls = []

    def setter(enabled, level):
        if fail:
            raise ValueError("boom")
        calls.append((enabled, level))

    window = MainWindow(
        root, on_arm=lambda: None, on_audio_settings=lambda: None,
        on_get_motion_settings=lambda: state, on_set_motion_settings=setter,
    )
    window.update_idletasks()
    return window, calls


def test_initial_state_and_changes(root):
    window, calls = make(root)
    assert window.motion_switch.get() == 1
    assert window.motion_sensitivity.get() == "Orta"
    window.motion_sensitivity.set("Yüksek")
    window._on_motion_sensitivity("Yüksek")
    window.motion_switch.deselect()
    window._on_motion_switch()
    assert calls == [(True, "high"), (False, "high")]
    assert window.motion_sensitivity.cget("state") == "disabled"
    window.motion_switch.select()
    window._on_motion_switch()
    assert window.motion_sensitivity.cget("state") == "normal"


def test_error_reverts(root):
    window, _ = make(root, state=(True, "low"), fail=True)
    window.motion_switch.deselect()
    window._on_motion_switch()
    assert window.motion_switch.get() == 1
    window.motion_sensitivity.set("Yüksek")
    window._on_motion_sensitivity("Yüksek")
    assert window.motion_sensitivity.get() == "Düşük"


def test_missing_callbacks_disabled(root):
    window = MainWindow(root, on_arm=lambda: None, on_audio_settings=lambda: None)
    assert window.motion_switch.cget("state") == "disabled"
    assert window.motion_sensitivity.cget("state") == "disabled"


def test_home_page_shows_lift_and_camera_sensor_cards(root):
    window, _ = make(root)
    labels = window._motion_card_labels
    assert set(labels) == {"lift", "cover"}
    assert labels["lift"][1].cget("text") == "Cihazın yerinden kalkması"
    assert labels["cover"][1].cget("text") == "Lensin örtülmesi"


def test_sensor_cards_dim_when_lift_alarm_is_off(root):
    window, _ = make(root, state=(False, "medium"))
    for _, description_label, _ in window._motion_card_labels.values():
        assert description_label.cget("text") == "Kapalı (Ayarlar)"
    window.motion_switch.select()
    window._on_motion_switch()
    assert window._motion_card_labels["lift"][1].cget("text") == "Cihazın yerinden kalkması"
