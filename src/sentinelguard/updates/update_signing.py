"""Guncelleme kurulum dosyasinin ed25519 imza dogrulamasi.

Imzalanan mesaj: b"SentinelGuard-update-v1\n" + surum etiketi + b"\n"
+ kurulum dosya adi + b"\n" + sha256 hex (kucuk harf).
Gizli anahtar repoda tutulmaz; bkz. tools/sign_release.py.
"""

import base64
import binascii
import hashlib
import re
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey
)


# Yayin imza anahtarinin genel kismi (ham 32 bayt, hex).
UPDATE_PUBLIC_KEY_HEX = "c6f82152a0d46d4074f75108beb2dff015b3114e76c02d52293d8f49c645fde5"

MESSAGE_PREFIX = b"SentinelGuard-update-v1\n"
MAX_SIG_BYTES = 1024
SIG_SUFFIX = ".sig"

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class SignatureError(RuntimeError):
    """Imza eksik veya gecersiz."""


def build_message(tag: str, filename: str, sha256_hex: str) -> bytes:
    return (
        MESSAGE_PREFIX
        + tag.encode("utf-8") + b"\n"
        + filename.encode("utf-8") + b"\n"
        + sha256_hex.lower().encode("ascii")
    )


def default_public_key() -> bytes:
    return bytes.fromhex(UPDATE_PUBLIC_KEY_HEX)


def verify_signature(
    sig_b64: bytes,
    tag: str,
    filename: str,
    sha256_hex: str,
    public_key: bytes | None = None
) -> None:
    """Gecersizse SignatureError firlatir."""

    if len(sig_b64) > MAX_SIG_BYTES:
        raise SignatureError("Imza dosyasi beklenenden buyuk.")

    if not _HEX64.match(sha256_hex.lower()):
        raise SignatureError("Gecersiz SHA256 degeri.")

    try:
        signature = base64.b64decode(sig_b64.strip(), validate=True)
        key = Ed25519PublicKey.from_public_bytes(
            public_key if public_key is not None else default_public_key()
        )
        key.verify(
            signature, build_message(tag, filename, sha256_hex)
        )
    except (binascii.Error, ValueError, InvalidSignature) as error:
        raise SignatureError("Imza gecersiz.") from error


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()

    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)

            if not chunk:
                break

            hasher.update(chunk)

    return hasher.hexdigest()


def verify_file(
    path: Path,
    sig_path: Path,
    tag: str,
    public_key: bytes | None = None
) -> None:
    """Dosyanin sha256'sini hesaplayip .sig ile dogrular."""

    try:
        with open(sig_path, "rb") as handle:
            sig = handle.read(MAX_SIG_BYTES + 1)

        digest = sha256_file(path)
    except OSError as error:
        raise SignatureError("Imza veya kurulum dosyasi okunamadi.") from error

    verify_signature(sig, tag, Path(path).name, digest, public_key)
