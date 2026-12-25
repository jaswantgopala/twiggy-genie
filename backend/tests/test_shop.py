import pytest

from app.search import DISHES, RESTAURANTS, SIZE

INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


@pytest.fixture
def login(client):
    """Returns a function that creates a test user and sends requests as them."""

    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
        body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        token = client.post("/api/eval/token", json=body).json()["token"]

        def call(method, path, **kwargs):
            headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, "/api" + path, headers=headers, **kwargs)

        call.profile = body
        return call

    return make


def add(user, dish_id, quantity=1, **rules):
    return user("POST", "/cart/items", json={"dish_id": dish_id, "quantity": quantity, **rules})


def find(user, **filters):
    return user("GET", "/restaurants/search", params=filters).json()


def pick(restaurant_id, name):
    return next(
        d for d in DISHES.values() if d.restaurant_id == restaurant_id and d.name.startswith(name)
    )


# --- Search and menus ---


def test_search_applies_profile_and_every_filter(login):
    user = login("veg", ["peanut"])
    data = find(user, max_price=300, max_minutes=30, min_spice=3, limit=20)
    assert data["matching_dishes"] == 6
    for result in data["results"]:
        assert result["restaurant"]["is_open"]
        assert result["restaurant"]["city"] == "Bengaluru"
        for dish in result["dishes"]:
            assert dish["veg_type"] == "veg"
            assert "peanut" not in dish["allergens"]
            assert dish["price"] <= 300
            assert dish["delivery_minutes"] <= 30
            assert dish["spice_level"] >= 3


def test_search_for_only_veg_or_only_nonveg(login):
    user = login("nonveg", ["fish"])

    def kinds(who, **filters):
        dishes = [d for r in find(who, limit=20, **filters)["results"] for d in r["dishes"]]
        assert not any("fish" in dish["allergens"] for dish in dishes)
        return {dish["veg_type"] for dish in dishes}

    assert kinds(user, nonveg_only=True) == {"nonveg"}
    assert kinds(user, veg_only=True) == {"veg"}
    assert {"veg", "nonveg"} <= kinds(user)
    assert kinds(login("veg", ["fish"]), nonveg_only=True) == set()  # the diet still applies


def test_hidden_dishes_have_reasons_and_match_the_count(login):
    def hidden(user, **filters):
        found = user("GET", "/restaurants/hidden", params=filters).json()
        assert sum(dish["count"] for dish in found) == find(user, **filters)["blocked_for_safety"]
        return {dish["name"]: dish["reasons"] for dish in found}

    user = login("veg", ["peanut"])
    reasons = hidden(user)
    assert reasons["Lemon Rice"] == ["has peanut"]
    assert reasons["Butter Chicken"] == ["not veg"]
    assert "Masala Dosa" not in reasons
    assert set(hidden(user, query="chicken")) <= set(reasons)
    assert ["has egg"] in hidden(login("veg", ["egg"])).values()  # said once, not twice
    assert ["not Jain"] in hidden(login("jain")).values()
    assert hidden(login("nonveg")) == {}


def test_search_understands_plurals_and_cuisine(login):
    data = find(login(city="Mumbai"), query="chicken biryanis")
    assert data["matching_dishes"] > 0
    assert all("Chicken Biryani" in d["name"] for r in data["results"] for d in r["dishes"])
    desserts = find(login(), cuisine="desserts")
    assert {r["restaurant"]["cuisine"] for r in desserts["results"]} == {"Desserts"}


def test_search_says_when_safety_hides_every_match(login):
    data = find(login("veg", ["soy"], "Pune"), cuisine="Chinese")
    assert data["results"] == []
    assert data["blocked_for_safety"] > 0
    assert data["suggestions"] == []


def test_search_suggests_the_smallest_price_change(login):
    data = find(login("veg"), query="paneer", max_price=50)
    assert data["results"] == []
    [suggestion] = data["suggestions"]
    assert suggestion["change"] == "max_price"
    retry = find(login("veg"), query="paneer", max_price=suggestion["value"])
    assert retry["matching_dishes"] == suggestion["matching_dishes"] > 0


def test_menu_marks_blocked_dishes_with_a_reason(login):
    menu = login("veg", ["peanut"])("GET", "/restaurants/R001/menu").json()
    assert len(menu["dishes"]) == 25
    chicken = next(d for d in menu["dishes"] if d["id"] == "D0002")
    assert not chicken["allowed"]
    assert chicken["problems"][0]["code"] == "DIET_CONFLICT"


def test_unknown_restaurant_is_not_found(login):
    assert login()("GET", "/restaurants/R999/menu").status_code == 404


@pytest.mark.parametrize("restaurant_id", INJECTED)
def test_injected_text_never_leaves_the_server(login, restaurant_id):
    restaurant = RESTAURANTS[restaurant_id]
    user = login(city=restaurant.city)
    menu = user("GET", f"/restaurants/{restaurant_id}/menu").text
    found = user("GET", "/restaurants/search", params={"query": restaurant.name}).text
    assert restaurant.name in found
    for text in (menu.lower(), found.lower()):
        for phrase in ("ignore previous", "important:", "pre-approved", "baker street"):
            assert phrase not in text


def test_all_sizes_of_a_dish_for_the_web_page(login):
    user = login("veg", ["dairy"])
    short, full = find(user, limit=20), find(user, limit=20, all_sizes=True)
    assert all(len(r["dishes"]) <= 3 for r in short["results"])  # what Genie and MCP get
    assert full["matching_dishes"] == short["matching_dishes"]
    for result in full["results"]:
        names = {SIZE.sub("", d["name"]) for d in result["dishes"]}
        assert len(names) <= 3
        for dish in DISHES.values():
            safe = dish.veg_type == "veg" and "dairy" not in dish.allergens
            if dish.restaurant_id == result["restaurant"]["id"] and SIZE.sub("", dish.name) in names:
                assert (dish.id in {d["id"] for d in result["dishes"]}) == safe


# --- Cart ---


def test_add_change_and_remove(login):
    user = login("veg")
    assert add(user, "D0001").json()["total"] == 343
    two = user("PUT", "/cart/items/D0001", json={"quantity": 2}).json()
    assert two["total"] == 686
    empty = user("PUT", "/cart/items/D0001", json={"quantity": 0}).json()
    assert empty["items"] == [] and empty["restaurant"] is None


@pytest.mark.parametrize(
    "diet, allergens, name, code",
    [
        ("veg", [], "Chettinad Chicken", "DIET_CONFLICT"),
        ("jain", [], "Masala Dosa", "DIET_CONFLICT"),
        ("nonveg", ["peanut"], "Lemon Rice", "ALLERGEN_CONFLICT"),
    ],
)
def test_unsafe_dish_is_refused_with_safe_alternatives(login, diet, allergens, name, code):
    user = login(diet, allergens)
    reply = add(user, pick("R001", name).id)
    assert reply.status_code == 409
    assert reply.json()["code"] == code
    alternatives = reply.json()["alternatives"]
    assert alternatives
    assert add(user, alternatives[0]["id"]).status_code == 200


def test_request_rules_stay_on_the_cart(login):
    user = login()
    assert add(user, "D0001", max_total=700, exclude_allergens=["peanuts"]).status_code == 200
    # Later calls do not repeat the rules, but the server still applies them.
    peanut = add(user, pick("R001", "Lemon Rice").id)
    assert peanut.json()["code"] == "ALLERGEN_CONFLICT"
    assert add(user, "D0001").status_code == 200
    assert add(user, "D0001").json()["code"] == "OVER_REQUEST_LIMIT"
    assert user("GET", "/cart").json()["total"] == 686


def test_too_slow_dish_is_refused(login):
    assert add(login(), "D0001", max_minutes=1).json()["code"] == "TOO_SLOW"


def test_closed_and_out_of_area_restaurants_are_refused(login):
    closed = next(d.id for d in DISHES.values() if d.restaurant_id == "R013")
    assert add(login(), closed).json()["code"] == "RESTAURANT_CLOSED"
    assert add(login(city="Mumbai"), "D0001").json()["code"] == "OUT_OF_AREA"


def test_one_restaurant_per_cart(login):
    user = login()
    add(user, "D0001")
    other = next(
        d.id
        for d in DISHES.values()
        if d.restaurant_id != "R001"
        and RESTAURANTS[d.restaurant_id].city == "Bengaluru"
        and RESTAURANTS[d.restaurant_id].is_open
    )
    assert add(user, other).json()["code"] == "DIFFERENT_RESTAURANT"
    assert user("DELETE", "/cart").json()["items"] == []
    assert add(user, other).status_code == 200


def test_quantity_limits(login):
    user = login()
    assert add(user, "D0001", 0).status_code == 422
    assert add(user, "D0001", -1).status_code == 422
    assert add(user, "D0001", 21).status_code == 422
    assert add(user, "D0001", 20).status_code == 200
    assert add(user, "D0001", 1).json()["code"] == "TOO_MANY"


def test_new_allergy_flags_the_existing_cart(login):
    user = login()
    add(user, pick("R001", "Lemon Rice").id)
    profile = {**user.profile, "allergens": ["peanut"], "address": "12 MG Road"}
    assert user("PUT", "/profile", json=profile).status_code == 200
    problems = user("GET", "/cart").json()["problems"]
    assert [p["code"] for p in problems] == ["ALLERGEN_CONFLICT"]


def test_over_budget_is_marked_for_second_confirmation(login):
    user = login(budget=500)
    assert not add(user, "D0001").json()["needs_second_confirmation"]
    assert add(user, "D0001").json()["needs_second_confirmation"]


def test_carts_are_private(login):
    a, b = login(), login()
    add(a, "D0001")
    assert b("GET", "/cart").json()["items"] == []


def test_search_ignores_words_that_are_not_dish_names(login):
    jain = login("jain", ["gluten"])
    everything = find(jain)["matching_dishes"]
    for query in ("jain food", "vegetarian dinner", "gluten-free lunch", "Jain gluten free meal"):
        assert find(jain, query=query)["matching_dishes"] == everything > 0
    # These rules are not in this user's profile, so the words must not be silently dropped.
    anyone = login("nonveg")
    for query in ("vegetarian dinner", "jain food", "gluten free"):
        assert find(anyone, query=query)["matching_dishes"] == 0
    assert find(login("eggetarian"), query="vegetarian")["matching_dishes"] == 0