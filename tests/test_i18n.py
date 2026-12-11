import ast
import json
from pathlib import Path
import re

import pytest

from sentinelguard.core import event_text, i18n

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "assets" / "locales"
SRC = ROOT / "src" / "sentinelguard"
CODES = ("tr", "en", "de")
PLACEHOLDER = re.compile(r"\{(\w*)\}")


def load(code):
    return json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))


@pytest.fixture
def catalogs():
    return {code: load(code) for code in CODES}


@pytest.fixture
def fake_locales(tmp_path, monkeypatch):
    """Kucuk, kontrollu dil dosyalari; onbellek testten sonra temizlenir."""

    def write(**files):
        for code, data in files.items():
            (tmp_path / f"{code}.json").write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf-8"
            )
        i18n._catalogs.clear()

    monkeypatch.setattr(i18n, "locales_dir", lambda: tmp_path)
    yield write
    i18n._catalogs.clear()


# --- Dosyalar ---

def test_three_languages_are_available():
    assert i18n.available_languages() == ["tr", "en", "de"]


def test_key_sets_are_identical(catalogs):
    reference = set(catalogs["tr"])
    for code in ("en", "de"):
        keys = set(catalogs[code])
        assert not reference - keys, f"{code}.json eksik anahtar: {sorted(reference - keys)}"
        assert not keys - reference, f"{code}.json fazla anahtar: {sorted(keys - reference)}"


def test_values_are_non_empty_strings(catalogs):
    for code, data in catalogs.items():
        for key, value in data.items():
            assert isinstance(value, str) and value.strip(), f"{code}:{key}"


def test_placeholders_match_in_all_languages(catalogs):
    for key, text in catalogs["tr"].items():
        expected = sorted(PLACEHOLDER.findall(text))
        assert all(expected), f"tr:{key} numarasiz/bos yer tutucu"
        for code in ("en", "de"):
            assert sorted(PLACEHOLDER.findall(catalogs[code][key])) == expected, (code, key)


def test_every_value_formats_with_its_placeholders(catalogs):
    for code, data in catalogs.items():
        for key, text in data.items():
            names = PLACEHOLDER.findall(text)
            text.format(**{name: "x" for name in names})


def test_language_names_are_in_their_own_language(catalogs):
    for code in CODES:
        assert catalogs[code]["language.name.en"] == "English"
        assert catalogs[code]["language.name.de"] == "Deutsch"
        assert catalogs[code]["language.name.tr"] == "Türkçe"


def test_german_uses_formal_address(catalogs):
    informal = re.compile(r"\b(du|dein\w*|dir|dich)\b", re.IGNORECASE)
    for key, text in catalogs["de"].items():
        assert not informal.search(text), key


# --- t() ve geri dusus ---

def test_t_formats_and_switches_language():
    i18n.set_language("tr")
    assert i18n.t("pin_window.lockout", seconds=5).startswith("Çok fazla yanlış deneme.")
    i18n.set_language("de")
    assert i18n.t("pin_window.wrong") == "Falsche PIN."
    i18n.set_language("en")
    assert i18n.t("pin_window.lockout", seconds=5) == "Too many wrong attempts. Try again in 5 seconds."


def test_fallback_selected_then_en_then_tr_then_key(fake_locales):
    fake_locales(
        tr={"a": "tr-a", "b": "tr-b", "c": "tr-c"},
        en={"a": "en-a", "b": "en-b"},
        de={"a": "de-a"},
    )
    i18n.set_language("de")
    assert i18n.t("a") == "de-a"
    assert i18n.t("b") == "en-b"
    assert i18n.t("c") == "tr-c"
    assert i18n.t("nope.key") == "nope.key"


def test_fallback_never_raises(fake_locales, tmp_path):
    fake_locales(tr={"x": "{name}"}, en={})
    (tmp_path / "de.json").write_text("{bozuk json", encoding="utf-8")
    i18n._catalogs.clear()
    i18n.set_language("de")
    assert i18n.t("x") == "{name}"            # eksik argüman: metin oldugu gibi
    assert i18n.t("x", name="Ada") == "Ada"
    assert i18n.t("yok") == "yok"
    assert i18n.t("x", yanlis=1) == "{name}"
    i18n.set_language("zz")                     # bilinmeyen dil
    assert i18n.t("x", name="Ada") == "Ada"


def test_missing_locale_directory_returns_key(monkeypatch, tmp_path):
    monkeypatch.setattr(i18n, "locales_dir", lambda: tmp_path / "yok")
    i18n._catalogs.clear()
    i18n.set_language("en")
    assert i18n.t("pin.unlock") == "pin.unlock"
    assert i18n.available_languages() == []
    i18n._catalogs.clear()


def test_t_stored_is_always_turkish():
    i18n.set_language("de")
    assert i18n.t_stored("event.pin_rejected") == "Yanlış PIN denemesi"
    assert i18n.t("event.pin_rejected") == "Falscher PIN-Versuch"


def test_names_mapping_translates_lazily():
    names = i18n.Names({"usb": "sensor.usb", "power": "sensor.power"})
    i18n.set_language("de")
    assert names["power"] == "Strom"
    i18n.set_language("tr")
    assert names["power"] == "Güç"
    assert list(names) == ["usb", "power"]
    assert dict(names.items()) == {"usb": "USB", "power": "Güç"}


# --- Sistem dili ---

@pytest.mark.parametrize("name, expected", [
    ("tr-TR", "tr"), ("tr", "tr"), ("de-DE", "de"), ("de-AT", "de"),
    ("de_CH", "de"), ("en-US", "en"), ("fr-FR", "en"), ("ja-JP", "en"),
    ("", "en"), (None, "en"), ("???", "en"),
])
def test_locale_name_mapping(name, expected):
    assert i18n.map_locale(name) == expected


def test_system_language_uses_windows_ui_language(monkeypatch):
    for name, expected in (("tr-TR", "tr"), ("de-DE", "de"), ("es-ES", "en")):
        monkeypatch.setattr(i18n, "_windows_ui_locale", lambda name=name: name)
        assert i18n.system_language() == expected


def test_system_language_falls_back_to_en_on_errors(monkeypatch):
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: None)
    import locale
    monkeypatch.setattr(locale, "getlocale", lambda *a, **k: (None, None))
    assert i18n.system_language() == "en"

    def broken(*args, **kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(locale, "getlocale", broken)
    assert i18n.system_language() == "en"


def test_windows_locale_reader_handles_missing_api(monkeypatch):
    monkeypatch.setattr(i18n.sys, "platform", "linux")
    assert i18n._windows_ui_locale() is None


def test_explicit_locale_argument():
    assert i18n.system_language("de-DE") == "de"
    assert i18n.system_language("tr-TR") == "tr"
    assert i18n.system_language("pt-BR") == "en"


# --- Ayar kaydi ---

def test_language_setting_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    assert i18n.read_language_setting(path) == "system"
    for value in ("de", "en", "tr", "system"):
        i18n.save_language_setting(value, path)
        assert i18n.read_language_setting(path) == value
    assert json.loads(path.read_text(encoding="utf-8"))["ui"]["language"] == "system"


def test_language_setting_keeps_other_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"ui": {"show_arm_summary": False}, "camera": {"enabled": True}}), encoding="utf-8")
    i18n.save_language_setting("de", path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ui"] == {"show_arm_summary": False, "language": "de"}
    assert data["camera"] == {"enabled": True}


def test_invalid_stored_language_is_system(tmp_path):
    path = tmp_path / "settings.json"
    for bad in ({"ui": {"language": "klingon"}}, {"ui": {"language": 3}}, {"ui": "x"}, []):
        path.write_text(json.dumps(bad), encoding="utf-8")
        assert i18n.read_language_setting(path) == "system"
    path.write_text("{bozuk", encoding="utf-8")
    assert i18n.read_language_setting(path) == "system"


def test_saving_unknown_language_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        i18n.save_language_setting("klingon", tmp_path / "settings.json")
    assert not (tmp_path / "settings.json").exists()


def test_resolve_language_system_uses_windows_language(monkeypatch):
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: "de-DE")
    assert i18n.resolve_language("system") == "de"
    assert i18n.resolve_language("tr") == "tr"
    assert i18n.resolve_language("xx") == "de"


def test_first_launch_without_setting_uses_system_language(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: "tr-TR")
    i18n.set_language(None)
    assert i18n.current_language() == "tr"
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: "fr-FR")
    i18n.set_language(None)
    assert i18n.current_language() == "en"


def test_saved_language_wins_over_system(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: "tr-TR")
    i18n.save_language_setting("de")
    i18n.set_language(None)
    assert i18n.current_language() == "de"


def test_language_labels_are_in_own_language():
    i18n.set_language("de")
    assert [i18n.language_label(c) for c in ("en", "de", "tr")] == ["English", "Deutsch", "Türkçe"]
    assert i18n.language_label("system") == "System"
    i18n.set_language("tr")
    assert i18n.language_label("system") == "Sistem"


# --- Olay gecmisi ceviri ---

def stored_keys(catalogs):
    return [k for k in catalogs["tr"] if k.startswith(("event.", "sensor.", "health."))]


def test_stored_vocabulary_round_trips_in_every_language(catalogs):
    for code in ("en", "de"):
        i18n.set_language(code)
        for key in stored_keys(catalogs):
            text = catalogs["tr"][key]
            names = PLACEHOLDER.findall(text)
            args = {name: "7" for name in names}
            stored = i18n.t_stored(key, **args)
            assert event_text.localize_stored(stored) == i18n.t(key, **args), (code, key)


def test_event_text_examples():
    i18n.set_language("en")
    assert event_text.localize_stored("USB cihazı bağlandı") == "USB device connected"
    assert event_text.localize_stored("Yanlış PIN denemesi (×7)") == "Wrong PIN attempt (×7)"
    assert event_text.localize_stored(
        "Cihaz hareketi algılandı (değişim %12)"
    ) == "Device movement detected (change 12%)"
    assert event_text.localize_stored(
        "Cihaz hareketi algılandı (değişim %12) (alarm sirasinda)"
    ) == "Device movement detected (change 12%) (during alarm)"
    assert event_text.localize_stored(
        "Siren başlatıldı: Şarj adaptörü çıkarıldı"
    ) == "Siren started: Charger unplugged"
    assert event_text.localize_stored(
        "Koruma etkinleştirildi. Güç ✓ · USB ✓ · Giriş ✗ (hata) · Kamera ✗ (ayarlardan kapalı)"
    ) == "Protection enabled. Power ✓ · USB ✓ · Input ✗ (error) · Camera ✗ (disabled in settings)"
    assert event_text.localize_stored("v0.2.0 güncellemesi başlatıldı") == "v0.2.0 update started"
    assert event_text.localize_stored(
        "Fotoğraf çekilemedi: kamera görüntüsü hazır değil"
    ) == "Photo could not be taken: camera image not ready"
    i18n.set_language("de")
    assert event_text.localize_stored("PIN değiştirildi") == "PIN geändert"
    assert event_text.localize_stored(
        "Siren dosyası bulunamadı. Yedek bip çalınamadı"
    ) == "Sirenendatei nicht gefunden. Ersatz-Piepton konnte nicht abgespielt werden"


def test_unknown_or_free_text_is_left_unchanged():
    i18n.set_language("en")
    for text in ("Koruma açıldı", "Bilinmeyen bir şey", "", "Hello"):
        assert event_text.localize_stored(text) == text
    assert event_text.localize_stored(None) is None


def test_turkish_display_is_untouched():
    i18n.set_language("tr")
    assert event_text.localize_stored("USB cihazı bağlandı") == "USB cihazı bağlandı"


# --- Kodda sabit Turkce UI metni kalmasin ---

TURKISH_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
# Bilinen, bilerek sabit kalan metinler (log/konsol disinda bir sey yok).
WHITELIST: set[str] = set()


def _ui_files():
    files = sorted((SRC / "ui").glob("*.py"))
    return files + [SRC / "app.py", SRC / "main.py"]


def _literals(path):
    """Docstring, print() ve logger cagrilari disindaki metin sabitleri."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                skip.add(id(body[0].value))
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            owner = getattr(getattr(func, "value", None), "id", "")
            if name == "print" or owner in {"logger", "logging"}:
                for child in ast.walk(node):
                    skip.add(id(child))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            yield node.lineno, node.value


def test_no_hardcoded_turkish_ui_text():
    tr, en = load("tr"), load("en")
    # Turkce olup Ingilizceden farkli tam metinler (ASCII olanlar dahil: "Tamam").
    known = {tr[k] for k in tr if tr[k] != en[k] and len(tr[k]) >= 3}
    problems = []
    for path in _ui_files():
        for line, value in _literals(path):
            if value in WHITELIST:
                continue
            if TURKISH_CHARS.search(value) or value in known:
                problems.append(f"{path.name}:{line}: {value[:60]!r}")
    assert not problems, "Sabit Turkce UI metni:\n" + "\n".join(problems)


def test_all_translation_keys_used_in_code_exist():
    tr = load("tr")
    used = set()
    pattern = re.compile(r"""\bt(?:_stored|_in)?\(\s*(?:\w+,\s*)?["']([a-z_]+(?:\.[a-z_0-9]+)+)["']""")
    for path in SRC.rglob("*.py"):
        used.update(pattern.findall(path.read_text(encoding="utf-8-sig")))
    assert used, "hic anahtar bulunamadi"
    assert not sorted(used - set(tr)), sorted(used - set(tr))


def test_every_tr_key_is_used_somewhere():
    tr = load("tr")
    source = "\n".join(p.read_text(encoding="utf-8-sig") for p in SRC.rglob("*.py"))
    dynamic_prefixes = (
        "whats_new.", "alarm.reason.", "health.", "event.", "sensor.",
        "language.name.", "card.off.", "events.cat.", "settings.motion.",
    )
    unused = [
        key for key in tr
        if f'"{key}"' not in source and not key.startswith(dynamic_prefixes)
    ]
    assert not unused, unused


# --- Paketleme ---

def test_pyinstaller_spec_packages_locales():
    spec = (ROOT / "SentinelGuard.spec").read_text(encoding="utf-8")
    assert "Path('assets').iterdir()" in spec
    # Yalnizca fonts ozel islenir; locales klasoru genel kurala girer.
    assert re.findall(r"asset\.name != '(\w+)'", spec) == ["fonts"]
    assert {p.name for p in LOCALES.glob("*.json")} == {"tr.json", "en.json", "de.json"}


def test_installer_has_three_languages_and_translated_messages():
    iss = (ROOT / "installer" / "SentinelGuard.iss").read_text(encoding="utf-8-sig")
    assert 'MessagesFile: "compiler:Languages\\German.isl"' in iss
    assert 'MessagesFile: "compiler:Languages\\Turkish.isl"' in iss
    assert 'MessagesFile: "compiler:Default.isl"' in iss
    for name in ("english", "german", "turkish"):
        assert f"{name}.DesktopIcon=" in iss
        assert f"{name}.AdditionalShortcuts=" in iss
        assert f"{name}.LaunchApp=" in iss
    assert "{cm:DesktopIcon}" in iss


# --- Dil secimi arayuzu ---

ctk = pytest.importorskip("customtkinter")


@pytest.fixture
def root():
    try:
        root = ctk.CTk()
    except Exception as error:  # ekran yoksa
        pytest.skip(f"Tk kullanilamiyor: {error}")
    root.withdraw()
    yield root
    root.destroy()


def make_window(root, saved="system", fail=False):
    from sentinelguard.ui.main_window import MainWindow

    saves = []

    def save(code):
        if fail:
            raise OSError("disk dolu")
        saves.append(code)

    window = MainWindow(
        root, on_arm=lambda: None, on_audio_settings=lambda: None,
        on_get_language=lambda: saved, on_set_language=save,
    )
    window.update_idletasks()
    return window, saves


def test_language_menu_lists_system_and_native_names(root):
    window, _ = make_window(root, saved="de")
    assert window.language_menu.cget("values") == ["Sistem", "English", "Deutsch", "Türkçe"]
    assert window.language_menu.get() == "Deutsch"


def test_language_menu_saves_and_warns_in_selected_language(root, monkeypatch):
    from sentinelguard.ui import main_window

    shown = []
    monkeypatch.setattr(main_window.messagebox, "showinfo", lambda *a, **k: shown.append(a))
    window, saves = make_window(root, saved="tr")
    window._on_language_selected("Deutsch")
    window._on_language_selected("English")
    assert saves == ["de", "en"]
    assert shown[0] == ("Sprache", "Die Sprachänderung wird nach einem Neustart der App übernommen.")
    assert shown[1] == ("Language", "The language change will be applied when you restart the app.")
    assert i18n.current_language() == "tr"  # canli yeniden cizim yok


def test_language_menu_reverts_when_save_fails(root, monkeypatch):
    from sentinelguard.ui import main_window

    shown = []
    monkeypatch.setattr(main_window.messagebox, "showinfo", lambda *a, **k: shown.append(a))
    window, saves = make_window(root, saved="en", fail=True)
    window.language_menu.set("Deutsch")
    window._on_language_selected("Deutsch")
    assert window.language_menu.get() == "English"
    assert saves == [] and shown == []


def test_ui_renders_in_each_language(root):
    for code, nav in (("tr", "Ayarlar"), ("en", "Settings"), ("de", "Einstellungen")):
        i18n.set_language(code)
        window, _ = make_window(root)
        assert window.nav_buttons["settings"].cget("text") == nav
        window.show_page("settings")
        assert window.page_title.cget("text") == nav
        window.destroy()


# --- Kullaniciya gorunen hata metinleri ---

def test_user_visible_errors_follow_language():
    from sentinelguard.core.pin_manager import PinManager, PinStorageError, check_pin_strength

    expected = {
        "tr": "PIN 6-12 haneli ve yalnizca rakamlardan olusmali.",
        "en": "The PIN must be 6-12 digits long and contain digits only.",
        "de": "Die PIN muss 6 bis 12 Ziffern lang sein und darf nur aus Ziffern bestehen.",
    }
    for code, message in expected.items():
        i18n.set_language(code)
        with pytest.raises(ValueError) as short:
            PinManager._validate_pin("123")
        assert str(short.value) == message
        with pytest.raises(ValueError) as weak:
            check_pin_strength("123456")
        assert str(weak.value) == i18n.t("pin.weak")
    assert PinStorageError  # sinif hala disa acik


def test_unknown_text_keeps_trailing_newline_and_suffixes():
    i18n.set_language("en")
    for text in ("Bilinmeyen\n", "Bilinmeyen (×3)\n", "Bilinmeyen (x)\n", "a (×2)\nb", "Bilinmeyen (×3)"):
        assert event_text.localize_stored(text) == text
    assert event_text.localize_stored("PIN değiştirildi (×2)") == "PIN changed (×2)"
