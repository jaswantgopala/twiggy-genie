"""Passwords, access tokens and request limits."""
import hashlib
import secrets
import time
from collections import defaultdict, deque
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Db
from app.models import AccessToken, User

_hasher = PasswordHasher()
# Checked when an email is unknown, so both failures take about the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(user: User | None, password: str) -> bool:
    stored = user.password_hash if user else None
    try:
        _hasher.verify(stored or _DUMMY_HASH, password)
    except VerificationError:
        return False
    return stored is not None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(db: Session, user: User) -> str:
    """Return a new token. This is the only time its real value is visible."""
    token = "twg_" + secrets.token_urlsafe(32)
    expires_at = int(time.time()) + settings.token_days * 86_400
    db.add(AccessToken(token_hash=_hash_token(token), user=user, expires_at=expires_at))
    return token


def user_for_token(db: Session, token: str) -> User | None:
    row = db.get(AccessToken, _hash_token(token))
    if row is None or row.expires_at <= time.time():
        return None
    return row.user


_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    user = user_for_token(db, credentials.credentials) if credentials else None
    if user is None:
        raise HTTPException(401, "Missing, invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class RateLimiter:
    """Allows a number of calls per minute for each key. Kept in memory."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.calls: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        calls = self.calls[key]
        while calls and calls[0] <= now - 60:
            calls.popleft()
        if len(calls) >= self.per_minute:
            raise HTTPException(429, "Too many requests. Try again in a minute.")
        calls.append(now)


login_limiter = RateLimiter(per_minute=10)
eval_limiter = RateLimiter(per_minute=120)