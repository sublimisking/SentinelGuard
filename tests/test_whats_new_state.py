import json

from sentinelguard.core.whats_new_state import (
    load_last_seen_version,
    save_last_seen_version,
    should_show_whats_new,
)


def test_decision():
    assert should_show_whats_new(None, "0.1.4") is True
    assert should_show_whats_new("", "0.1.4") is True
    assert should_show_whats_new(5, "0.1.4") is True
    assert should_show_whats_new("0.1.3", "0.1.4") is True
    assert should_show_whats_new("0.1.4", "0.1.4") is False


def test_missing_file(tmp_path):
    assert load_last_seen_version(tmp_path / "settings.json") is None


def test_corrupt_json_left_untouched(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{bozuk", encoding="utf-8")
    assert load_last_seen_version(path) is None
    assert save_last_seen_version("0.1.4", path) is False
    assert path.read_text(encoding="utf-8") == "{bozuk"
    assert list(tmp_path.iterdir()) == [path]


def test_non_dict_root_untouched(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("[1, 2]", encoding="utf-8")
    assert save_last_seen_version("0.1.4", path) is False
    assert path.read_text(encoding="utf-8") == "[1, 2]"


def test_read_oserror_never_writes(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_text('{"motion": {"enabled": false}}', encoding="utf-8")
    real_open = open

    def locked(file, mode="r", *args, **kwargs):
        if str(file) == str(path) and "r" in mode:
            raise PermissionError("kilitli")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", locked)
    assert save_last_seen_version("0.1.4", path) is False
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == '{"motion": {"enabled": false}}'
    assert list(tmp_path.iterdir()) == [path]


def test_preserves_other_keys(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"motion": {"enabled": False}, "ui": {"show_arm_summary": False}}),
        encoding="utf-8",
    )
    save_last_seen_version("0.1.4", path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["motion"] == {"enabled": False}
    assert data["ui"] == {"show_arm_summary": False, "last_seen_version": "0.1.4"}


def test_write_failure_is_silent(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert save_last_seen_version("0.1.4", blocker / "settings.json") is False


def test_exists_false_but_open_works_does_not_overwrite(tmp_path, monkeypatch):
    from pathlib import Path

    path = tmp_path / "settings.json"
    path.write_text('{"motion": {"enabled": false}}', encoding="utf-8")
    monkeypatch.setattr(Path, "exists", lambda self: False)
    assert save_last_seen_version("0.1.4", path) is True
    monkeypatch.undo()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["motion"] == {"enabled": False}
    assert data["ui"]["last_seen_version"] == "0.1.4"
