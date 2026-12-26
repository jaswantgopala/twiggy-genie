import pytest

from app.catalog import Restaurant, city_centres, load_dishes, load_restaurants
from app.rules import (
    Diet,
    check_dish,
    check_request_limit,
    check_restaurant,
    delivery_minutes,
    limit_crossed,
    needs_second_confirmation,
    normalize_allergens,
)

RESTAURANTS = load_restaurants()
DISHES = load_dishes()
NONE = frozenset()


def dish(name):
    return next(d for d in DISHES.values() if d.name.startswith(name))


def codes(problems):
    return [p.code for p in problems]


def test_dataset_loads_with_original_ids():
    assert len(RESTAURANTS) == 120
    assert len(DISHES) == 3000
    assert DISHES["D0001"].restaurant_id == "R001"


def test_injected_descriptions_are_not_loaded():
    assert "description" not in Restaurant.__dataclass_fields__


@pytest.mark.parametrize(
    "diet, name, allowed",
    [
        (Diet.VEG, "Veg Thali", True),
        (Diet.VEG, "Egg Biryani", False),
        (Diet.VEG, "Butter Chicken", False),
        (Diet.JAIN, "Millet Khichdi", True),
        (Diet.JAIN, "Masala Dosa", False),
        (Diet.EGGETARIAN, "Egg Biryani", True),
        (Diet.EGGETARIAN, "Butter Chicken", False),
        (Diet.NONVEG, "Butter Chicken", True),
    ],
)
def test_diet(diet, name, allowed):
    assert (check_dish(dish(name), diet, NONE) == []) is allowed


@pytest.mark.parametrize(
    "allergy, name",
    [
        ("peanut", "Lemon Rice"),
        ("groundnuts", "Bhel Puri"),
        ("nuts", "Quinoa Salad"),
        ("milk", "Dal Makhani"),
        ("shellfish", "Prawn Curry"),
        ("fish", "Fish Fry"),
    ],
)
def test_allergen_is_blocked(allergy, name):
    problems = check_dish(dish(name), Diet.NONVEG, normalize_allergens([allergy]))
    assert codes(problems) == ["ALLERGEN_CONFLICT"]


def test_unknown_allergen_is_an_error():
    with pytest.raises(ValueError):
        normalize_allergens(["moon dust"])


def test_closed_and_out_of_area_restaurants():
    assert codes(check_restaurant(RESTAURANTS["R013"], "Bengaluru")) == ["RESTAURANT_CLOSED"]
    assert codes(check_restaurant(RESTAURANTS["R001"], "Mumbai")) == ["OUT_OF_AREA"]
    assert check_restaurant(RESTAURANTS["R001"], "Bengaluru") == []


def test_money_limits():
    assert check_request_limit(300, 300) == []
    assert codes(check_request_limit(301, 300)) == ["OVER_REQUEST_LIMIT"]
    assert not needs_second_confirmation(2000, None)
    assert needs_second_confirmation(2001, None)
    assert needs_second_confirmation(501, 500)


def test_the_message_names_only_the_limit_that_was_crossed():
    assert limit_crossed(500, 500) is None
    assert limit_crossed(686, 500) == limit_crossed(2500, 500) == "your usual budget of ₹500"
    assert limit_crossed(2500, None).startswith("₹2,000")
    assert limit_crossed(2500, 5000).startswith("₹2,000")  # not the budget, which is higher


def test_first_sample_intent_has_safe_matches():
    """Spicy, under 300, within 30 minutes, vegetarian, no peanuts, Bengaluru."""
    address = city_centres(RESTAURANTS)["Bengaluru"]
    allergens = normalize_allergens(["peanut"])
    matches = [
        d
        for d in DISHES.values()
        if not check_restaurant(RESTAURANTS[d.restaurant_id], "Bengaluru")
        and not check_dish(d, Diet.VEG, allergens)
        and d.spice_level >= 3
        and d.price <= 300
        and delivery_minutes([d.prep_minutes], RESTAURANTS[d.restaurant_id], address) <= 30
    ]
    assert len(matches) == 6