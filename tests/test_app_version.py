import re
from pathlib import Path

from sentinelguard.updates.version_manager import (
    APP_VERSION,
    Version,
    get_current_version,
)

ROOT = Path(__file__).resolve().parents[1]


def test_current_version_matches_app_version():
    assert get_current_version() == Version.parse(APP_VERSION)


def test_app_version_matches_pyproject():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match and match.group(1) == APP_VERSION


def test_same_release_tag_is_not_an_update():
    assert not Version.parse(f"v{APP_VERSION}") > get_current_version()
