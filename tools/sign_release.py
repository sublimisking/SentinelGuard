"""Yayin imzalama araci (ed25519).

  python tools/sign_release.py keygen
  python tools/sign_release.py sign <exe> --version <tag>

Gizli anahtar repoya yazilmaz: %USERPROFILE%\\.sentinelguard-signing\\
"""

import argparse
import base64
import hashlib
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sentinelguard.updates.update_signing import (  # noqa: E402
    SignatureError,
    verify_signature
)

MESSAGE_PREFIX = b"SentinelGuard-update-v1\n"
KEY_PATH = (
    Path(os.path.expanduser("~"))
    / ".sentinelguard-signing" / "update_ed25519.key"
)


def _raw_public(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


def keygen() -> int:
    if KEY_PATH.exists():
        print(f"HATA: anahtar zaten var, uzerine yazilmaz: {KEY_PATH}")
        return 1

    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()
    )

    with open(KEY_PATH, "xb") as handle:
        handle.write(pem)

    print(f"Gizli anahtar yazildi: {KEY_PATH}")
    print("Genel anahtar (hex):", _raw_public(key).hex())
    return 0


def sign(exe: Path, version: str, public_key: bytes | None = None) -> int:
    if not KEY_PATH.is_file():
        print(
            f"HATA: gizli anahtar yok: {KEY_PATH}. "
            "Once 'keygen' calistirin veya yedekten geri yukleyin."
        )
        return 1

    if not exe.is_file():
        print(f"HATA: dosya yok: {exe}")
        return 1

    key = serialization.load_pem_private_key(KEY_PATH.read_bytes(), None)

    if not isinstance(key, Ed25519PrivateKey):
        print("HATA: anahtar ed25519 degil.")
        return 1

    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    message = (
        MESSAGE_PREFIX + version.encode() + b"\n"
        + exe.name.encode() + b"\n" + digest.encode()
    )
    sig_path = exe.with_name(exe.name + ".sig")
    sig_bytes = base64.b64encode(key.sign(message))

    try:
        verify_signature(
            sig_bytes, version, exe.name, digest, public_key
        )
    except SignatureError:
        sig_path.unlink(missing_ok=True)
        print(
            "HATA: imza kodda gomulu genel anahtarla dogrulanmadi. "
            "Gizli anahtar yanlis; .sig yazilmadi."
        )
        return 2

    sig_path.write_bytes(sig_bytes)
    print(f"Imza yazildi: {sig_path}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    sign_cmd = sub.add_parser("sign")
    sign_cmd.add_argument("exe", type=Path)
    sign_cmd.add_argument("--version", required=True)
    args = parser.parse_args(argv)

    if args.cmd == "keygen":
        return keygen()

    return sign(args.exe, args.version)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
