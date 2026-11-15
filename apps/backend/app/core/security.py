import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import settings


def generate_device_key() -> str:
    return "bc5g_" + secrets.token_urlsafe(32)

def hash_device_key(key: str) -> str:
    # Keys are long random strings, so a fast hash is appropriate (unlike passwords).
    return hashlib.sha256(key.encode()).hexdigest()

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _password_hash.verify(password, hashed)


def create_access_token(subject: str, token_version: int = 0) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": subject, "ver": token_version, "exp": expire},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> tuple[str, int] | None:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        return None

    subject = payload.get("sub")
    token_version = payload.get("ver", 0)

    if (
        not isinstance(subject, str)
        or not isinstance(token_version, int)
        or isinstance(token_version, bool)
        or token_version < 0
    ):
        return None

    return subject, token_version
