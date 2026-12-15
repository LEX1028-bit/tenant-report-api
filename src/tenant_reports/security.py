"""Password hashing and opaque tokens. Only token digests are stored."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

DEFAULT_ITERATIONS = 310_000
_SCHEME = "pbkdf2_sha256"


def hash_password(password: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"{_SCHEME}${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, dk_hex = stored.split("$")
        if scheme != _SCHEME:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
    except ValueError:
        return False
    return hmac.compare_digest(dk.hex(), dk_hex)


def digest(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    """Return (raw token for the client, digest for storage)."""
    raw = secrets.token_urlsafe(32)
    return raw, digest(raw)
