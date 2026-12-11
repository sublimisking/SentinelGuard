import base64
import importlib.util
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

SPEC = importlib.util.spec_from_file_location(
    "sign_release",
    Path(__file__).resolve().parent.parent / "tools" / "sign_release.py"
)
sign_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sign_release)


def setup(monkeypatch, tmp_path):
    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "k.key"
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()
    ))
    monkeypatch.setattr(sign_release, "KEY_PATH", key_path)
    exe = tmp_path / "SentinelGuard-Setup.exe"
    exe.write_bytes(b"MZ data")
    pub = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return exe, pub


def test_sign_with_matching_key_writes_sig(monkeypatch, tmp_path):
    exe, pub = setup(monkeypatch, tmp_path)

    assert sign_release.sign(exe, "v1.0.0", pub) == 0
    sig = exe.with_name(exe.name + ".sig")
    assert base64.b64decode(sig.read_bytes())


def test_sign_with_mismatching_key_fails_and_removes_sig(
    monkeypatch, tmp_path
):
    exe, _ = setup(monkeypatch, tmp_path)
    # Gomulu (gercek) genel anahtar test anahtariyla eslesmez.
    assert sign_release.sign(exe, "v1.0.0") != 0
    assert not exe.with_name(exe.name + ".sig").exists()
