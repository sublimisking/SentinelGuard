import ast
import logging
import sys
import threading
from pathlib import Path

import pytest

from sentinelguard.core import app_log


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(logging, "raiseExceptions", logging.raiseExceptions)
    level = app_log.logger.level
    path = tmp_path / "logs" / "app.log"
    yield path
    for handler in list(app_log.logger.handlers):
        app_log.logger.removeHandler(handler)
        handler.close()
    app_log.logger.setLevel(level)


def test_module_loggers_reach_the_file(log):
    assert app_log.setup(log) is True
    logging.getLogger("sentinelguard.core.alarm_manager").warning("siren gecikti ğüş")

    assert "WARNING sentinelguard.core.alarm_manager: siren gecikti ğüş" in log.read_text("utf-8")


def test_setup_twice_writes_each_line_once(log):
    app_log.setup(log)
    app_log.setup(log)
    app_log.logger.info("tek")

    assert log.read_text("utf-8").count("tek") == 1


def test_file_rotates_and_keeps_a_fixed_number(log, monkeypatch):
    monkeypatch.setattr(app_log, "MAX_BYTES", 500)
    app_log.setup(log)
    for number in range(200):
        app_log.logger.info("satir %s", number)

    assert len(list(log.parent.iterdir())) == app_log.BACKUPS + 1
    assert "satir 199" in log.read_text("utf-8")


def test_unwritable_location_does_not_stop_the_app(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")

    assert app_log.setup(blocker / "logs" / "app.log") is False


def test_uncaught_errors_are_logged(log):
    app_log.setup(log)
    sys.excepthook(ValueError, ValueError("ana"), None)

    def broken():
        raise RuntimeError("parcacik")

    thread = threading.Thread(target=broken)
    thread.start()
    thread.join()
    app_log.tk_exception(KeyError, KeyError("arayuz"), None)

    text = log.read_text("utf-8")
    assert "ana" in text and "parcacik" in text and "arayuz" in text


def test_no_print_is_left_in_the_app():
    source = Path(app_log.__file__).parents[1]
    # list_audio_outputs elle calistirilan konsol yardimcisidir.
    found = [
        f"{path.name}:{node.lineno}"
        for path in source.rglob("*.py") if path.name != "audio_manager.py"
        for node in ast.walk(ast.parse(path.read_text("utf-8-sig")))
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print"
    ]
    assert found == []
