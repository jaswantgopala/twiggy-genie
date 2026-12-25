"""How much a user spent on food in the last 7 days. It reads their saved orders and uses no AI."""
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import orders
from app.ideas import INDIA
from app.models import Group, Order, User

DAYS = 7


class DaySpending(BaseModel):
    day: date
    total: int
    orders: int


class SpendingOut(BaseModel):
    days: list[DaySpending] = Field(description="The last 7 days in India, ending today")
    total: int
    orders: int
    week_before: int = Field(description="Total of the 7 days before these")
    group_total: int = Field(description="The part of the total that came from group orders")


def get_spending(db: Session, user: User) -> SpendingOut:
    today = datetime.fromtimestamp(orders.now(), INDIA).date()
    first = today - timedelta(days=DAYS - 1)
    start = datetime.combine(first - timedelta(days=DAYS), datetime.min.time(), INDIA)
    rows = db.execute(
        select(Order.placed_at, Order.total, Group.code)
        .outerjoin(Group, Group.order_id == Order.id)
        .where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            Order.placed_at >= start.timestamp(),
        )
    ).all()

    days = {first + timedelta(days=n): [] for n in range(DAYS)}
    week_before = group_total = 0
    for placed_at, total, group in rows:
        day = datetime.fromtimestamp(placed_at, INDIA).date()
        if day not in days:
            week_before += total
            continue
        days[day].append(total)
        if group:
            group_total += total
    return SpendingOut(
        days=[DaySpending(day=d, total=sum(t), orders=len(t)) for d, t in days.items()],
        total=sum(sum(totals) for totals in days.values()),
        orders=sum(len(totals) for totals in days.values()),
        week_before=week_before,
        group_total=group_total,
    )
