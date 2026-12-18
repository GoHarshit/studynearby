from datetime import datetime, timedelta, timezone
from typing import Optional, Union

from jose import jwt, JWTError
from pwdlib import PasswordHash

from app.core.config import settings


# -----------------------------------------
# PASSWORD HASHING CONFIGURATION
# -----------------------------------------

password_hash = PasswordHash.recommended()


# -----------------------------------------
# HASH PASSWORD
# -----------------------------------------


def hash_password(password: str) -> str:
    """
    Converts a plain password into a secure Argon2 hash.
    Never store the original password in MongoDB.
    """

    if not password:
        raise ValueError("Password cannot be empty.")

    return password_hash.hash(password)


# -----------------------------------------
# VERIFY PASSWORD
# -----------------------------------------


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Compares user-entered password with stored password hash.
    """

    if not plain_password or not hashed_password:
        return False

    try:
        return password_hash.verify(plain_password, hashed_password)

    except Exception:
        return False


# -----------------------------------------
# CREATE JWT ACCESS TOKEN
# -----------------------------------------


def create_access_token(
    subject: Union[str, int], expires_delta: Optional[timedelta] = None
) -> str:
    """
    Creates a signed JWT access token.

    subject = MongoDB user ID as a string.
    """

    if subject is None or not str(subject).strip():
        raise ValueError("Token subject cannot be empty.")

    now = datetime.now(timezone.utc)

    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.access_token_expire_minutes)

    expire = now + expires_delta

    payload = {
        "sub": str(subject),
        "iat": now,
        "exp": expire,
    }

    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)

    return token


# -----------------------------------------
# DECODE JWT ACCESS TOKEN
# -----------------------------------------


def decode_access_token(token: str) -> Optional[str]:
    """
    Verifies JWT signature and expiration.

    Returns:
        User ID if token is valid.
        None if token is invalid or expired.
    """

    if not token:
        return None

    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.jwt_algorithm]
        )

        subject = payload.get("sub")

        if not isinstance(subject, str) or not subject.strip():
            return None

        return subject

    except JWTError:
        return None


# -----------------------------------------
# BACKWARD-COMPATIBLE FUNCTION NAMES
# -----------------------------------------


def get_password_hash(password: str) -> str:
    return hash_password(password)
