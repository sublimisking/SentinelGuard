import base64
import hashlib
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

import sentinelguard.updates.update_installer as inst_module

from sentinelguard.updates.update_signing import build_message
from sentinelguard.updates.update_installer import (
    UpdateInstaller as _Installer,
    UpdateInstallError
)


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr(inst_module.sys, "platform", "win32")


PRIV = Ed25519PrivateKey.generate()
PUB = PRIV.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw
)
TAG = "v0.2.0"


def make_exe(folder, name="SentinelGuard-Setup.exe", sign=True):
    path = folder / name
    data = b"MZ fake"
    path.write_bytes(data)

    if sign:
        digest = hashlib.sha256(data).hexdigest()
        sig = PRIV.sign(build_message(TAG, name, digest))
        (folder / (name + ".sig")).write_bytes(base64.b64encode(sig))

    return path


def UpdateInstaller(allowed, popen):
    real = _Installer(allowed, popen, public_key=PUB)
    launch = real.launch

    def patched(path, shutdown, tag=TAG):
        return launch(path, shutdown, tag=tag)

    real.launch = patched
    return real


class Recorder:

    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, args, **kwargs):
        if self.error:
            raise self.error
        self.calls.append((args, kwargs))


def test_launch_runs_silent_then_shutdown(tmp_path):
    exe = make_exe(tmp_path)
    popen = Recorder()
    closed = []

    UpdateInstaller(tmp_path, popen).launch(
        exe, lambda: closed.append(True)
    )

    args, kwargs = popen.calls[0]

    assert args[0] == str(exe.resolve())
    assert "/VERYSILENT" in args
    assert "/SUPPRESSMSGBOXES" in args
    assert closed == [True]


def test_outside_dir_refused(tmp_path):
    allowed = tmp_path / "updates"
    allowed.mkdir()
    exe = make_exe(tmp_path)
    popen = Recorder()

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(allowed, popen).launch(exe, lambda: None)

    assert popen.calls == []


def test_non_exe_refused(tmp_path):
    bad = make_exe(tmp_path, "setup.bat")

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, Recorder()).launch(bad, lambda: None)


def test_missing_file(tmp_path):
    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, Recorder()).launch(
            tmp_path / "nope.exe", lambda: None
        )


def test_popen_fail_does_not_shutdown(tmp_path):
    exe = make_exe(tmp_path)
    closed = []

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, Recorder(OSError("x"))).launch(
            exe, lambda: closed.append(True)
        )

    assert closed == []


def test_non_windows_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(inst_module.sys, "platform", "linux")
    exe = make_exe(tmp_path)

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, Recorder()).launch(exe, lambda: None)


def test_modified_file_before_popen_refused(tmp_path):
    exe = make_exe(tmp_path)
    exe.write_bytes(b"MZ tampered")
    popen = Recorder()
    closed = []

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, popen).launch(
            exe, lambda: closed.append(True)
        )

    assert popen.calls == [] and closed == []


def test_missing_sig_refused(tmp_path):
    exe = make_exe(tmp_path, sign=False)
    popen = Recorder()

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, popen).launch(exe, lambda: None)

    assert popen.calls == []


def test_wrong_version_refused(tmp_path):
    exe = make_exe(tmp_path)
    popen = Recorder()

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, popen).launch(
            exe, lambda: None, tag="v9.9.9"
        )

    assert popen.calls == []


def test_foreign_key_refused(tmp_path):
    exe = make_exe(tmp_path)
    other = Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    popen = Recorder()

    with pytest.raises(UpdateInstallError):
        _Installer(tmp_path, popen, public_key=other).launch(
            exe, lambda: None, tag=TAG
        )

    assert popen.calls == []


@pytest.mark.skipif(
    __import__("os").name != "nt", reason="Windows kilit testi"
)
def test_file_locked_against_write_and_delete_until_popen(tmp_path):
    exe = make_exe(tmp_path)
    seen = {}

    def popen(args, **kwargs):
        try:
            open(exe, "ab").close()
            seen["write"] = True
        except OSError:
            seen["write"] = False
        try:
            exe.unlink()
            seen["delete"] = True
        except OSError:
            seen["delete"] = False

    UpdateInstaller(tmp_path, popen).launch(exe, lambda: None)

    assert seen == {"write": False, "delete": False}
    # Tutamac Popen sonrasi kapanir.
    exe.unlink()


@pytest.mark.skipif(
    __import__("os").name != "nt", reason="Windows kilit testi"
)
def test_locked_real_exe_still_runs(tmp_path):
    import shutil
    import subprocess

    exe = tmp_path / "x.exe"
    shutil.copy(r"C:\Windows\System32\whoami.exe", exe)

    with _Installer._open_locked(exe)[0]:
        result = subprocess.run([str(exe)], capture_output=True)

    assert result.returncode == 0


def _no_pywin32(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name in ("win32file", "msvcrt"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


def test_windows_without_pywin32_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(inst_module, "_IS_WINDOWS", True)
    _no_pywin32(monkeypatch)
    exe = make_exe(tmp_path)
    popen = Recorder()
    closed = []

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, popen).launch(
            exe, lambda: closed.append(True)
        )

    assert popen.calls == [] and closed == []


def test_non_windows_fallback_unlocked(monkeypatch, tmp_path):
    monkeypatch.setattr(inst_module, "_IS_WINDOWS", False)
    exe = make_exe(tmp_path)
    popen = Recorder()

    UpdateInstaller(tmp_path, popen).launch(exe, lambda: None)

    assert len(popen.calls) == 1


def test_real_path_outside_allowed_refused(monkeypatch, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    exe = make_exe(allowed)
    evil = make_exe(other)
    popen = Recorder()

    monkeypatch.setattr(
        _Installer, "_open_locked",
        staticmethod(lambda path: (open(evil, "rb"), evil))
    )

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(allowed, popen).launch(exe, lambda: None)

    assert popen.calls == []


def test_popen_gets_real_path(tmp_path):
    exe = make_exe(tmp_path)
    popen = Recorder()

    UpdateInstaller(tmp_path, popen).launch(exe, lambda: None)

    assert popen.calls[0][0][0] == str(exe.resolve())


@pytest.mark.skipif(
    __import__("os").name != "nt", reason="Windows kilit testi"
)
def test_locked_handle_reports_final_path(tmp_path):
    exe = make_exe(tmp_path)
    handle, real = _Installer._open_locked(exe)
    handle.close()

    assert str(real).lower() == str(exe.resolve()).lower()


@pytest.mark.skipif(
    __import__("os").name != "nt", reason="Windows kilit testi"
)
@pytest.mark.parametrize("fn", ["GetFinalPathNameByHandle", "CreateFile"])
def test_win32_error_becomes_install_error(monkeypatch, tmp_path, fn):
    import pywintypes
    import win32file

    monkeypatch.setattr(inst_module, "_IS_WINDOWS", True)

    def boom(*args, **kwargs):
        raise pywintypes.error(5, fn, "Access is denied.")

    monkeypatch.setattr(win32file, fn, boom)
    exe = make_exe(tmp_path)
    popen = Recorder()
    closed = []

    with pytest.raises(UpdateInstallError):
        UpdateInstaller(tmp_path, popen).launch(
            exe, lambda: closed.append(True)
        )

    assert popen.calls == [] and closed == []
