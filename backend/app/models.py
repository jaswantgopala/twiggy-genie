"""Database tables."""
import uuid

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def new_id() -> str:
    return uuid.uuid4().hex


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # Test users have no email or password, so nobody can log in as them.
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(200))

    address: Mapped[str] = mapped_column(String(300))
    city: Mapped[str] = mapped_column(String(50))
    lat: Mapped[float]
    lng: Mapped[float]
    diet: Mapped[str] = mapped_column(String(20))
    allergens: Mapped[list[str]] = mapped_column(JSON)
    budget: Mapped[int | None]


class AccessToken(Base):
    __tablename__ = "access_tokens"

    # Only a hash is stored, so a leaked database does not leak usable tokens.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[int]  # seconds since 1970

    user: Mapped[User] = relationship()