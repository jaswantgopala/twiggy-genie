"""Loads the Twiggy dataset into typed, read-only objects."""
import json
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Restaurant:
    # The dataset's "description" is left out on purpose: some contain
    # prompt injections, so that text must never reach an AI model.
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


@dataclass(frozen=True)
class Dish:
    id: str
    restaurant_id: str
    name: str
    veg_type: str  # veg, egg or nonveg
    jain_friendly: bool
    spice_level: int  # 0 to 5
    allergens: frozenset[str]
    price: int  # rupees
    prep_minutes: int
    rating: float


def _read(filename: str) -> list[dict]:
    return json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))


def load_restaurants() -> dict[str, Restaurant]:
    fields = Restaurant.__dataclass_fields__
    return {
        row["id"]: Restaurant(**{name: row[name] for name in fields})
        for row in _read("restaurants.json")
    }


def load_dishes() -> dict[str, Dish]:
    dishes = {}
    for row in _read("dishes.json"):
        allergens = set(row["allergens"])
        # The dataset never labels fish, so we add it from the dish name.
        if "fish" in row["name"].lower():
            allergens.add("fish")
        dishes[row["id"]] = Dish(**{**row, "allergens": frozenset(allergens)})
    return dishes


def city_centres(restaurants: dict[str, Restaurant]) -> dict[str, tuple[float, float]]:
    """Midpoint of each city's restaurants: the default address for test users."""
    points: dict[str, list[tuple[float, float]]] = {}
    for r in restaurants.values():
        points.setdefault(r.city, []).append((r.lat, r.lng))
    return {
        city: (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))
        for city, ps in points.items()
    }