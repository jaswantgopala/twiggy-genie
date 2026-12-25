"""What to suggest: dishes for the time of day, and the dish this user orders most."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Group, Order, User
from app.rules import Diet, check_dish, check_restaurant
from app.search import DISHES, RESTAURANTS, search
from app.shop_schemas import SearchFilters

INDIA = timezone(timedelta(hours=5, minutes=30))
IDEAS_SHOWN = 3

# The hour each meal starts. Before the first one it is still last night's "late snack".
MEALS = [(5, "breakfast"), (11, "lunch"), (16, "a snack"), (19, "dinner"), (23, "a late snack")]
# Best ideas first. Not every city sells every dish, so each list is longer than we need.
DISH_IDEAS = {
    "breakfast": ["Masala Dosa", "Idli Sambar", "Aloo Paratha", "Rava Upma", "Medu Vada",
                  "Chole Bhature", "Sprouts Chaat", "Millet Khichdi"],
    "lunch": ["Veg Thali", "Veg Dum Biryani", "Dal Makhani", "Millet Khichdi", "Lemon Rice",
              "Paneer Tikka Salad", "Paneer Butter Masala", "Sprouts Chaat", "Idli Sambar"],
    "a snack": ["Pani Puri", "Pav Bhaji", "Sprouts Chaat", "Bhel Puri", "Medu Vada",
                "Idli Sambar", "Rasmalai"],
    "dinner": ["Paneer Butter Masala", "Paneer Biryani", "Veg Hakka Noodles", "Masala Dosa",
               "Millet Khichdi", "Idli Sambar"],
    "a late snack": ["Rasmalai", "Gulab Jamun", "Schezwan Fried Rice", "Pav Bhaji",
                     "Masala Dosa", "Idli Sambar", "Fruit Custard", "Medu Vada"],
}


class Usual(BaseModel):
    dish_id: str
    name: str
    restaurant_name: str
    times: int = Field(description="How many past orders had this dish")


class IdeasOut(BaseModel):
    meal: str
    dishes: list[str]
    usual: Usual | None


def india_time() -> datetime:
    return datetime.now(INDIA)


def meal_at(hour: int) -> str:
    return next((meal for starts, meal in reversed(MEALS) if hour >= starts), MEALS[-1][1])


def find_usual(db: Session, user: User) -> Usual | None:
    """The dish in most of the user's last 30 orders, if they can still order it today."""
    orders = db.scalars(
        select(Order)
        .where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            # A group order holds friends' dishes, which say nothing about this user.
            ~select(Group.code).where(Group.order_id == Order.id).exists(),
        )
        .order_by(Order.placed_at.desc())
        .limit(30)
    )
    # Newest first, so when two dishes are equal the more recent one wins.
    times = Counter(item["dish_id"] for order in orders for item in order.items)
    for dish_id, count in times.most_common():
        dish = DISHES[dish_id]
        restaurant = RESTAURANTS[dish.restaurant_id]
        # The profile may have changed since then, and so may the restaurant.
        if not check_restaurant(restaurant, user.city) and not check_dish(
            dish, Diet(user.diet), frozenset(user.allergens)
        ):
            return Usual(
                dish_id=dish.id, name=dish.name, restaurant_name=restaurant.name, times=count
            )
    return None


def get_ideas(db: Session, user: User) -> IdeasOut:
    meal = meal_at(india_time().hour)
    # The normal search, so every idea is safe for this user and sold in their city.
    dishes = [
        name
        for name in DISH_IDEAS[meal]
        if search(user, SearchFilters(query=name, limit=1)).results
    ]
    return IdeasOut(meal=meal, dishes=dishes[:IDEAS_SHOWN], usual=find_usual(db, user))
