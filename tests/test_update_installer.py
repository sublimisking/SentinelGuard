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
