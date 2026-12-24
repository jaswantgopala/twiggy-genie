"""Preview, place, track and cancel orders.

An order needs a confirmation id, and only preview_order creates one. This is
plain code, so an AI model cannot skip the preview or invent an id.
"""
import hashlib
import json
import math
import secrets
import time
from collections.abc import AsyncIterator
from enum import Enum

import anyio
from anyio.to_thread import run_sync
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import db as database
from app.cart import _empty, cart_out, lock_cart
from app.config import settings
from app.models import Cart, Order, OrderPreview, User
from app.search import RESTAURANTS, ShopError
from app.shop_schemas import CartItemOut, CartOut

PREVIEW_SECONDS = 5 * 60
LIVE_CHECK_SECONDS = 2
LIVE_MAX_SECONDS = 10 * 60  # then the page connects again, which checks its token again


class Status(str, Enum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


# When each status starts, as a share of the delivery time.
STAGES = [
    (Status.PLACED, 0.0),
    (Status.ACCEPTED, 0.1),
    (Status.PREPARING, 0.25),
    (Status.OUT_FOR_DELIVERY, 0.6),
    (Status.DELIVERED, 1.0),
]
CAN_CANCEL = {Status.PLACED, Status.ACCEPTED}


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    address: str
    cart: CartOut


class PlaceOrder(BaseModel):
    confirmation_id: str = Field(max_length=40)


class OrderOut(BaseModel):
    id: str
    status: Status
    restaurant_name: str
    items: list[CartItemOut]
    total: int
    address: str
    minutes_left: int
    can_cancel: bool


class PlaceResult(str, Enum):
    PLACED = "PLACED"
    ALREADY_PLACED = "ALREADY_PLACED"
    SECOND_CONFIRMATION_REQUIRED = "SECOND_CONFIRMATION_REQUIRED"


class PlaceOut(BaseModel):
    result: PlaceResult
    message: str
    order: OrderOut | None = None
    second_preview: PreviewOut | None = None


def now() -> float:
    return time.time()


def _lock(db: Session, user: User) -> Cart:
    """Reload and lock the user, so profile and cart changes must wait for us."""
    db.refresh(user, with_for_update=True)
    return lock_cart(db, user)


def _checked_cart(db: Session, user: User, cart: Cart) -> CartOut:
    """The cart as shown to the user. Refused if it is empty or breaks a rule."""
    shown = cart_out(user, cart)
    if not shown.items:
        db.rollback()
        raise ShopError("EMPTY_CART", "The cart is empty.")
    if shown.problems:
        db.rollback()
        raise ShopError(shown.problems[0].code, " ".join(p.message for p in shown.problems))
    return shown


def _fingerprint(user: User, cart: Cart, shown: CartOut) -> str:
    """Changes if anything the user agreed to changes."""
    seen = [
        cart.version, shown.model_dump(mode="json"),
        user.address, user.city, user.diet, user.allergens, user.budget,
    ]
    return hashlib.sha256(json.dumps(seen, sort_keys=True).encode()).hexdigest()


def _new_preview(
    db: Session, user: User, cart: Cart, shown: CartOut, is_second: bool
) -> PreviewOut:
    preview = OrderPreview(
        id="cnf_" + secrets.token_urlsafe(16),
        user_id=user.id,
        fingerprint=_fingerprint(user, cart, shown),
        is_second=is_second,
        expires_at=now() + PREVIEW_SECONDS,
    )
    db.add(preview)
    return PreviewOut(
        confirmation_id=preview.id,
        expires_in_seconds=PREVIEW_SECONDS,
        address=user.address,
        cart=shown,
    )


def preview_order(db: Session, user: User) -> PreviewOut:
    cart = _lock(db, user)
    shown = _checked_cart(db, user, cart)
    preview = _new_preview(db, user, cart, shown, is_second=False)
    db.commit()
    return preview


def place_order(db: Session, user: User, confirmation_id: str) -> PlaceOut:
    cart = _lock(db, user)
    preview = db.get(OrderPreview, confirmation_id)
    if preview is None or preview.user_id != user.id:
        db.rollback()
        raise ShopError("CONFIRMATION_NOT_FOUND", "Unknown confirmation id. Preview the order first.")
    if preview.order_id:
        # Sending the same id twice returns the first order, never a second one.
        order = track_order(db, user, preview.order_id)
        db.rollback()
        return PlaceOut(
            result=PlaceResult.ALREADY_PLACED,
            message="This confirmation was already used. No new order was placed.",
            order=order,
        )
    if preview.expires_at <= now():
        db.rollback()
        raise ShopError("CONFIRMATION_EXPIRED", "This confirmation has expired. Preview the order again.")

    shown = _checked_cart(db, user, cart)
    if preview.fingerprint != _fingerprint(user, cart, shown):
        db.rollback()
        raise ShopError("ORDER_CHANGED", "The cart or profile changed. Preview the order again.")

    if shown.needs_second_confirmation and not preview.is_second:
        preview.expires_at = 0  # the first id cannot be used again
        second = _new_preview(db, user, cart, shown, is_second=True)
        db.commit()
        return PlaceOut(
            result=PlaceResult.SECOND_CONFIRMATION_REQUIRED,
            message=f"No order was placed. ₹{shown.total} is above the user's budget or ₹2,000. "
            "Ask the user again, and use the new confirmation id only if they say yes.",
            second_preview=second,
        )

    order = Order(
        id="ord_" + secrets.token_hex(8),
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        items=[item.model_dump() for item in shown.items],
        total=shown.total,
        address=user.address,
        delivery_minutes=shown.delivery_minutes,
        placed_at=now(),
    )
    # Use up the id in one database step, so two yeses at the same moment make one order.
    used = db.execute(
        update(OrderPreview)
        .where(OrderPreview.id == preview.id, OrderPreview.order_id.is_(None))
        .values(order_id=order.id)
        .execution_options(synchronize_session=False)
    )
    if used.rowcount == 0:
        db.rollback()
        db.refresh(preview)
        return PlaceOut(
            result=PlaceResult.ALREADY_PLACED,
            message="This confirmation was already used. No new order was placed.",
            order=track_order(db, user, preview.order_id),
        )
    db.add(order)
    _empty(cart)
    cart.version += 1
    db.commit()
    return PlaceOut(result=PlaceResult.PLACED, message="Order placed.", order=order_out(order))


def order_out(order: Order) -> OrderOut:
    """Work out the status from the clock, so no background job is needed."""
    minutes_passed = (now() - order.placed_at) / 60 * settings.order_speed
    if order.cancelled_at is not None:
        status = Status.CANCELLED
    else:
        share = minutes_passed / order.delivery_minutes
        status = [stage for stage, starts in STAGES if share >= starts or starts == 0][-1]
    finished = status in {Status.CANCELLED, Status.DELIVERED}
    return OrderOut(
        id=order.id,
        status=status,
        restaurant_name=RESTAURANTS[order.restaurant_id].name,
        items=order.items,
        total=order.total,
        address=order.address,
        minutes_left=0 if finished else math.ceil(order.delivery_minutes - minutes_passed),
        can_cancel=status in CAN_CANCEL,
    )


def _find_order(db: Session, user: User, order_id: str, lock: bool = False) -> Order:
    query = select(Order).where(Order.id == order_id, Order.user_id == user.id)
    order = db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise ShopError("ORDER_NOT_FOUND", "You have no order with this id.")
    return order


def track_order(db: Session, user: User, order_id: str) -> OrderOut:
    return order_out(_find_order(db, user, order_id))


def list_orders(db: Session, user: User) -> list[OrderOut]:
    """The user's 10 newest orders."""
    query = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc())
    return [order_out(order) for order in db.scalars(query.limit(10))]


def _read_orders(user: User) -> list[OrderOut]:
    with database.SessionLocal() as session:  # held only for this one read
        return list_orders(session, user)


async def live_orders(user: User) -> AsyncIterator[str]:
    """Server-sent events: each order as it is now, then again every time it changes.

    Ends when nothing is on its way."""
    sent: dict[str, OrderOut] = {}
    for _ in range(LIVE_MAX_SECONDS // LIVE_CHECK_SECONDS):
        current = await run_sync(_read_orders, user)
        for order in current:
            if sent.get(order.id) != order:
                sent[order.id] = order
                yield f"data: {order.model_dump_json()}\n\n"
        if all(order.status in {Status.CANCELLED, Status.DELIVERED} for order in current):
            return
        yield ": still connected\n\n"
        await anyio.sleep(LIVE_CHECK_SECONDS)


def cancel_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = _find_order(db, user, order_id, lock=True)
    current = order_out(order)
    if current.status == Status.CANCELLED:
        return current
    if not current.can_cancel:
        raise ShopError(
            "TOO_LATE_TO_CANCEL", f"The order is {current.status.value} and can't be cancelled."
        )
    order.cancelled_at = now()
    db.commit()
    return order_out(order)