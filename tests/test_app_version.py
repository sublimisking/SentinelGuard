import re
import tomllib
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
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" in data["project"]["dynamic"]
    attr = data["tool"]["setuptools"]["dynamic"]["version"]["attr"]
    module, _, name = attr.rpartition(".")
    source = (ROOT / "src" / Path(*module.split(".")).with_suffix(".py")).read_text(
        encoding="utf-8"
    )
    match = re.search(rf'^{name}\s*=\s*"([^"]+)"', source, re.MULTILINE)
    assert match and match.group(1) == APP_VERSION


def test_same_release_tag_is_not_an_update():
    assert not Version.parse(f"v{APP_VERSION}") > get_current_version()


def test_installer_default_version_matches_app_version():
    text = (ROOT / "installer" / "SentinelGuard.iss").read_text(encoding="utf-8")
    match = re.search(
        r'#ifndef MyAppVersion\s+#define MyAppVersion "([^"]+)"', text
    )
    assert match and match.group(1) == APP_VERSION
