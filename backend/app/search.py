"""Search and menus. A user's diet and allergens are always applied."""
import re
from collections import Counter
from collections.abc import Iterator

from app.catalog import Dish, Restaurant, load_dishes, load_restaurants
from app.models import User
from app.rules import Diet, check_dish, check_restaurant, delivery_minutes
from app.shop_schemas import (
    DishOut,
    HiddenDish,
    MenuDishOut,
    MenuOut,
    ProblemOut,
    RestaurantOut,
    SearchFilters,
    SearchOut,
    SearchResult,
    Suggestion,
)

RESTAURANTS = load_restaurants()
DISHES = load_dishes()
MENUS: dict[str, list[Dish]] = {}
for _dish in DISHES.values():
    MENUS.setdefault(_dish.restaurant_id, []).append(_dish)

DISHES_PER_RESTAURANT = 3
SIZE = re.compile(r" \((Regular|Large|Special|Combo)\)$")  # "Dal Makhani (Large)"
# Words people use when asking for food that are never part of a dish name.
GENERAL_WORDS = {"breakfast", "lunch", "dinner", "meal", "snack", "food", "dish", "option"}


class ShopError(Exception):
    """A request we refuse, with a code that programs can rely on."""

    def __init__(self, code: str, message: str, alternatives: list[DishOut] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.alternatives = alternatives or []


def minutes_for(user: User, dishes: list[Dish]) -> int:
    restaurant = RESTAURANTS[dishes[0].restaurant_id]
    return delivery_minutes([d.prep_minutes for d in dishes], restaurant, (user.lat, user.lng))


def dish_out(dish: Dish, user: User) -> DishOut:
    return DishOut(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=sorted(dish.allergens),
        rating=dish.rating,
        delivery_minutes=minutes_for(user, [dish]),
    )


def restaurant_out(restaurant: Restaurant) -> RestaurantOut:
    return RestaurantOut.model_validate(restaurant, from_attributes=True)


def _words(text: str) -> list[str]:
    """Lower-case words without a final 's', so 'biryanis' finds 'biryani'."""
    return [word.removesuffix("s") for word in text.lower().split()]

def _dish_words(user: User, query: str) -> str:
    """Remove words that no dish is named after, so 'vegetarian dinner' does not find nothing.

    Diet and allergy words go only if this user's profile already enforces them."""
    words = _words(query.replace("-", " "))
    remove = set(GENERAL_WORDS)
    if user.diet in {Diet.VEG, Diet.JAIN}:
        remove.add("vegetarian")
    if user.diet == Diet.JAIN:
        remove.add("jain")
    if "free" in words and set(user.allergens) & set(words):
        remove |= {"free", *user.allergens}
    return " ".join(word for word in words if word not in remove)


def _matches_text(dish: Dish, restaurant: Restaurant, f: SearchFilters) -> bool:
    if f.cuisine and f.cuisine.strip().lower() != restaurant.cuisine.lower():
        return False
    if f.query.strip().lower() in restaurant.name.lower():
        return True
    text = f"{dish.name} {restaurant.cuisine}".lower()
    return all(word in text for word in _words(f.query))


def _matches_details(dish: Dish, f: SearchFilters) -> bool:
    return (
        (not f.veg_only or dish.veg_type == "veg")
        and (not f.nonveg_only or dish.veg_type == "nonveg")
        and (f.min_rating is None or dish.rating >= f.min_rating)
        and (f.min_spice is None or dish.spice_level >= f.min_spice)
        and (f.max_spice is None or dish.spice_level <= f.max_spice)
    )


def _suggest(options: list[tuple[Dish, int]], f: SearchFilters) -> list[Suggestion]:
    """The smallest price or time change that finds something. Never diet or allergens."""
    suggestions = []
    if f.max_price is not None:
        prices = [d.price for d, mins in options if f.max_minutes is None or mins <= f.max_minutes]
        if prices:
            best = min(prices)
            suggestions.append(
                Suggestion(change="max_price", value=best, matching_dishes=prices.count(best))
            )
    if f.max_minutes is not None:
        times = [mins for d, mins in options if f.max_price is None or d.price <= f.max_price]
        if times:
            best = min(times)
            suggestions.append(
                Suggestion(change="max_minutes", value=best, matching_dishes=times.count(best))
            )
    return suggestions


def _best(dishes: list[Dish], all_sizes: bool) -> list[Dish]:
    """The best dishes of one restaurant. The dataset stores each size as its own dish."""
    dishes = sorted(dishes, key=lambda d: (-d.rating, d.price, d.id))
    if not all_sizes:
        return dishes[:DISHES_PER_RESTAURANT]
    names = list(dict.fromkeys(SIZE.sub("", d.name) for d in dishes))[:DISHES_PER_RESTAURANT]
    return [d for d in dishes if SIZE.sub("", d.name) in names]


def _candidates(user: User, f: SearchFilters) -> Iterator[tuple[Dish, bool]]:
    """Every dish nearby that matches, and whether it is safe. Price and time come later."""
    diet = Diet(user.diet)
    allergens = frozenset(user.allergens) | frozenset(f.exclude_allergens)
    if not any(f.query.strip().lower() in r.name.lower() for r in RESTAURANTS.values()):
        f = f.model_copy(update={"query": _dish_words(user, f.query)})
    for restaurant in RESTAURANTS.values():
        if check_restaurant(restaurant, user.city):
            continue
        for dish in MENUS[restaurant.id]:
            if _matches_text(dish, restaurant, f) and _matches_details(dish, f):
                yield dish, not check_dish(dish, diet, allergens)


def _reasons(dish: Dish, user: User, allergens: frozenset[str]) -> tuple[str, ...]:
    reasons = []
    if any(p.code == "DIET_CONFLICT" for p in check_dish(dish, Diet(user.diet), frozenset())):
        reasons.append({"egg": "has egg", "nonveg": "not veg"}.get(dish.veg_type, "not Jain"))
    reasons += [f"has {name.replace('_', ' ')}" for name in sorted(dish.allergens & allergens)]
    return tuple(dict.fromkeys(reasons))


def hidden_dishes(user: User, f: SearchFilters) -> list[HiddenDish]:
    """What the same search left out for safety, and why. Sizes of a dish are counted together."""
    allergens = frozenset(user.allergens) | frozenset(f.exclude_allergens)
    hidden = Counter(
        (SIZE.sub("", dish.name), dish.veg_type, _reasons(dish, user, allergens))
        for dish, safe in _candidates(user, f)
        if not safe
    )
    return [
        HiddenDish(name=name, veg_type=kind, reasons=list(reasons), count=count)
        for (name, kind, reasons), count in sorted(hidden.items())
    ]


def search(user: User, f: SearchFilters) -> SearchOut:
    blocked = 0
    options: list[tuple[Dish, int]] = []  # safe dishes, before price and time limits
    for dish, safe in _candidates(user, f):
        if safe:
            options.append((dish, minutes_for(user, [dish])))
        else:
            blocked += 1

    found: dict[str, list[Dish]] = {}
    for dish, minutes in options:
        if (f.max_price is None or dish.price <= f.max_price) and (
            f.max_minutes is None or minutes <= f.max_minutes
        ):
            found.setdefault(dish.restaurant_id, []).append(dish)

    best_first = sorted(found, key=lambda rid: (-RESTAURANTS[rid].rating, rid))
    return SearchOut(
        results=[
            SearchResult(
                restaurant=restaurant_out(RESTAURANTS[rid]),
                dishes=[dish_out(d, user) for d in _best(found[rid], f.all_sizes)],
            )
            for rid in best_first[: f.limit]
        ],
        matching_dishes=sum(len(dishes) for dishes in found.values()),
        blocked_for_safety=blocked,
        suggestions=[] if found else _suggest(options, f),
    )


def get_menu(user: User, restaurant_id: str) -> MenuOut:
    restaurant = RESTAURANTS.get(restaurant_id)
    if restaurant is None:
        raise ShopError("RESTAURANT_NOT_FOUND", "No restaurant has this id.")
    dishes = []
    for dish in MENUS[restaurant_id]:
        problems = check_restaurant(restaurant, user.city) + check_dish(
            dish, Diet(user.diet), frozenset(user.allergens)
        )
        dishes.append(
            MenuDishOut(
                **dish_out(dish, user).model_dump(),
                allowed=not problems,
                problems=[ProblemOut(code=p.code, message=p.message) for p in problems],
            )
        )
    return MenuOut(restaurant=restaurant_out(restaurant), dishes=dishes)