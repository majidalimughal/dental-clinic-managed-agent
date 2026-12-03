"""Password hashing (bcrypt) and JWT helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import Settings

# bcrypt only uses the first 72 bytes of a password; reject longer inputs
# instead of silently truncating them.
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 12


class AuthConfigError(RuntimeError):
    """Raised when JWT_SECRET is missing or too weak."""


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("Password is too long (max 72 bytes)")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, password_hash.encode("utf-8"))
    except ValueError:
        return False


# A real bcrypt hash used to keep login timing constant when the user does not exist.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser-password", bcrypt.gensalt(rounds=12)).decode()


def verify_password_dummy() -> None:
    bcrypt.checkpw(b"not-the-password", _DUMMY_HASH.encode())


def _secret(settings: Settings) -> str:
    if settings.jwt_secret is None:
        raise AuthConfigError("JWT_SECRET is not configured")
    secret = settings.jwt_secret.get_secret_value()
    if len(secret) < 32:
        raise AuthConfigError("JWT_SECRET must be at least 32 characters")
    return secret


def create_access_token(subject: str, settings: Settings) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    payload = {"sub": subject, "iat": now, "exp": expires, "typ": "access"}
    token = jwt.encode(payload, _secret(settings), algorithm=settings.jwt_algorithm)
    return token, expires


def decode_access_token(token: str, settings: Settings) -> str | None:
    """Return the subject of a valid token, else ``None``."""
    try:
        payload = jwt.decode(
            token,
            _secret(settings),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "iat"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "access":
        return None
    sub = payload.get("sub")
    return sub if isinstance(sub, str) else None
