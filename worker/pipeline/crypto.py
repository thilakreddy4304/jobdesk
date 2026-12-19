"""Decrypt portal passwords saved by the web app (web/src/lib/crypto.ts): base64(iv[12] || ciphertext || tag[16])."""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import db as _db  # noqa: F401  (loads worker/.env)


def decrypt_secret(enc: str) -> str:
    key = base64.b64decode(os.environ.get("CRED_ENCRYPTION_KEY", ""))
    if len(key) != 32:
        raise SystemExit("CRED_ENCRYPTION_KEY must be 32 bytes, base64-encoded (same value as web/.env)")
    raw = base64.b64decode(enc)
    return AESGCM(key).decrypt(raw[:12], raw[12:], None).decode("utf-8")
