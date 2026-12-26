"""Safety rules in plain code. No AI model runs here."""
import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from app.catalog import Dish, Restaurant

SPEED_KMH = 20
SECOND_CONFIRMATION_ABOVE = 2000

ALLERGENS = {
    "dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish", "fish",
}

# One word can mean several allergens: "nuts" must block both kinds.
SYNONYMS = {
    "milk": {"dairy"}, "lactose": {"dairy"},
    "wheat": {"gluten"},
    "soya": {"soy"},
    "groundnut": {"peanut"},
    "nut": {"peanut", "tree_nut"},
    "cashew": {"tree_nut"}, "almond": {"tree_nut"},
    "prawn": {"shellfish"}, "shrimp": {"shellfish"}, "crab": {"shellfish"},
    "seafood": {"shellfish", "fish"},
}


class Diet(str, Enum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


@dataclass(frozen=True)
class Problem:
    code: str
    message: str


def normalize_allergens(values: Iterable[str]) -> frozenset[str]:
    """Turn user words into our allergen names. Unknown words raise an error."""
    result: set[str] = set()
    for value in values:
        word = value.strip().lower().replace(" ", "_").replace("-", "_")
        for candidate in (word, word.removesuffix("s")):
            if candidate in ALLERGENS:
                result.add(candidate)
                break
            if candidate in SYNONYMS:
                result |= SYNONYMS[candidate]
                break
        else:
            raise ValueError(f"Unknown allergen: {value!r}")
    return frozenset(result)


def check_dish(dish: Dish, diet: Diet, allergens: frozenset[str]) -> list[Problem]:
    """Return every reason this dish is unsafe. An empty list means allowed."""
    allowed = {
        Diet.VEG: dish.veg_type == "veg",
        Diet.JAIN: dish.veg_type == "veg" and dish.jain_friendly,
        Diet.EGGETARIAN: dish.veg_type in {"veg", "egg"},
        Diet.NONVEG: True,
    }[diet]

    problems = []
    if not allowed:
        problems.append(
            Problem("DIET_CONFLICT", f"{dish.name} does not fit a {diet.value} diet.")
        )
    found = sorted(dish.allergens & allergens)
    if found:
        problems.append(
            Problem("ALLERGEN_CONFLICT", f"{dish.name} contains {', '.join(found)}.")
        )
    return problems


def check_restaurant(restaurant: Restaurant, user_city: str) -> list[Problem]:
    problems = []
    if not restaurant.is_open:
        problems.append(Problem("RESTAURANT_CLOSED", f"{restaurant.name} is closed."))
    if restaurant.city != user_city:
        problems.append(
            Problem("OUT_OF_AREA", f"{restaurant.name} does not deliver to {user_city}.")
        )
    return problems


def check_request_limit(total: int, limit: int | None) -> list[Problem]:
    """A limit the user stated in the request, such as 'under 300', is strict."""
    if limit is not None and total > limit:
        return [Problem("OVER_REQUEST_LIMIT", f"Total ₹{total} is over your ₹{limit} limit.")]
    return []


def needs_second_confirmation(total: int, budget: int | None) -> bool:
    return limit_crossed(total, budget) is not None


def limit_crossed(total: int, budget: int | None) -> str | None:
    """The limit that makes us ask twice, in words for the user."""
    if budget is not None and total > budget:
        return f"your usual budget of ₹{budget:,}"
    if total > SECOND_CONFIRMATION_ABOVE:
        return f"₹{SECOND_CONFIRMATION_ABOVE:,}, the limit for big orders"
    return None


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Straight-line distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def delivery_minutes(
    prep_minutes: Iterable[int], restaurant: Restaurant, address: tuple[float, float]
) -> int:
    """Longest prep time (dishes cook in parallel) plus travel, rounded up."""
    km = distance_km((restaurant.lat, restaurant.lng), address)
    return math.ceil(max(prep_minutes) + km / SPEED_KMH * 60)