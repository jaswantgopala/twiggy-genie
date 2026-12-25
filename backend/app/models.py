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



class Cart(Base):
    __tablename__ = "carts"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    restaurant_id: Mapped[str | None] = mapped_column(String(10))
    # Goes up on every change, so an old order preview can be detected.
    version: Mapped[int] = mapped_column(default=0)

    # Rules from the user's request. They last until the cart is empty.
    max_total: Mapped[int | None]
    max_minutes: Mapped[int | None]
    exclude_allergens: Mapped[list[str]] = mapped_column(JSON, default=list)

    items: Mapped[list["CartItem"]] = relationship(
        cascade="all, delete-orphan", order_by="CartItem.dish_id"
    )


class CartItem(Base):
    __tablename__ = "cart_items"

    user_id: Mapped[str] = mapped_column(ForeignKey("carts.user_id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    quantity: Mapped[int]



class OrderPreview(Base):
    """What the user was shown before saying yes. Its id is the confirmation id."""
    __tablename__ = "order_previews"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    # A hash of everything shown. If the cart or profile changes, it won't match.
    fingerprint: Mapped[str] = mapped_column(String(64))
    is_second: Mapped[bool]
    expires_at: Mapped[float]
    order_id: Mapped[str | None] = mapped_column(String(40))  # set once used


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(10))
    # A copy, so old orders stay correct if the menu or address changes.
    items: Mapped[list[dict]] = mapped_column(JSON)
    total: Mapped[int]
    address: Mapped[str] = mapped_column(String(300))
    delivery_minutes: Mapped[int]
    placed_at: Mapped[float]
    cancelled_at: Mapped[float | None]



class Chat(Base):
    """One conversation with Genie for each user."""
    __tablename__ = "chats"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    messages: Mapped[list[dict]] = mapped_column(JSON, default=list)
    # Set only while the last thing the user saw was an order preview.
    confirmation_id: Mapped[str | None] = mapped_column(String(40))


class Group(Base):
    """One order that friends fill together, from a link. It is separate from the normal cart."""
    __tablename__ = "group_orders"

    # The secret part of the link. Whoever has it can join.
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    host_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(10))
    # Goes up on every change, so an old preview can be detected.
    version: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[float]
    closed: Mapped[bool] = mapped_column(default=False)
    order_id: Mapped[str | None] = mapped_column(String(40))  # set once ordered

    members: Mapped[list["GroupMember"]] = relationship(
        cascade="all, delete-orphan", order_by="GroupMember.number"
    )


class GroupMember(Base):
    __tablename__ = "group_members"

    code: Mapped[str] = mapped_column(ForeignKey("group_orders.code"), primary_key=True)
    # Friends see this number, never each other's user id.
    number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(30))
    # Dish id to quantity. Saved only by code that holds the lock on the group.
    dishes: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)

    user: Mapped[User] = relationship()
