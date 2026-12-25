import pytest

from app import orders
from app.config import settings
from app.groups import MAX_MEMBERS, guest_limiter
from app.search import DISHES, MENUS, RESTAURANTS

VEG = {"diet": "veg", "allergens": [], "city": "Bengaluru"}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    class Clock:
        time = 1_000_000.0

    guest_limiter.calls.clear()
    monkeypatch.setattr(orders, "now", lambda: Clock.time)
    monkeypatch.setattr(settings, "order_speed", 1)
    return Clock


@pytest.fixture
def person(client):
    """Returns a function that gives a caller for a new user, or for a token."""

    def make(token=None, **profile):
        profile = {**VEG, **profile}
        token = token or client.post("/api/eval/token", json=profile).json()["token"]

        def call(method, path, **json):
            headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, "/api" + path, headers=headers, json=json or None)

        call.profile = profile
        return call

    return make


def pick(allergen=None, veg="veg", city="Bengaluru", without=()):
    """A dish from an open restaurant that also has a safe dish."""
    for dish in DISHES.values():
        place = RESTAURANTS[dish.restaurant_id]
        if (place.city == city and place.is_open and dish.veg_type == veg
                and (allergen is None or allergen in dish.allergens)
                and not dish.allergens & set(without)):
            return dish
    raise AssertionError("no such dish")


def start(host, dish, name="Asha"):
    reply = host("POST", "/groups", restaurant_id=dish.restaurant_id, name=name)
    assert reply.status_code == 201
    return "/groups/" + reply.json()["code"]


def add(who, group, dish, quantity=1):
    return who("PUT", f"{group}/items/{dish.id}", quantity=quantity)


def order(host, group):
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    return host("POST", f"{group}/order", confirmation_id=confirmation)


def test_friends_order_together(person):
    host, friend = person(), person()
    dish = pick()
    group = start(host, dish)
    assert friend("POST", f"{group}/join", name="Ravi").status_code == 200
    add(host, group, dish)
    shown = add(friend, group, dish, 2).json()
    assert [(m["name"], m["total"]) for m in shown["members"]] == [
        ("Asha", dish.price), ("Ravi", dish.price * 2)]
    assert order(host, group).json()["result"] == "PLACED"
    placed = host("GET", "/orders").json()
    assert [(i["dish_id"], i["quantity"]) for i in placed[0]["items"]] == [(dish.id, 3)]
    assert placed[0]["total"] == dish.price * 3
    assert friend("GET", "/orders").json() == []
    seen = friend("GET", group)
    assert seen.json()["order"]["status"] == "PLACED"
    assert "Test address" not in seen.text  # friends never see where the host lives


def test_everyones_allergies_apply_without_naming_anyone(person):
    host, friend = person(), person(allergens=["dairy"])
    dish = pick("dairy")
    group = start(host, dish)
    add(host, group, dish)
    friend("POST", f"{group}/join", name="Ravi")
    shown = host("GET", group).json()
    assert not shown["can_order"]
    problem = shown["members"][0]["items"][0]["problem"]
    assert "someone in this group avoids" in problem and "Ravi" not in problem
    assert host("POST", f"{group}/preview").json()["code"] == "GROUP_HAS_PROBLEMS"
    refused = add(host, group, dish, 2)
    assert refused.status_code == 409 and refused.json()["code"] == "ALLERGEN_CONFLICT"
    assert add(host, group, dish, 0).status_code == 200  # removing always works
    menu = host("GET", f"{group}/menu").json()
    assert all("dairy" not in d["allergens"] for d in menu["dishes"])
    assert menu["hidden"] + len(menu["dishes"]) == len(MENUS[dish.restaurant_id])


def test_diet_is_personal(person):
    host, friend = person(), person(diet="nonveg")
    dish = pick(veg="nonveg")
    group = start(host, dish)
    friend("POST", f"{group}/join", name="Ravi")
    assert add(host, group, dish).json()["code"] == "DIET_CONFLICT"
    assert add(friend, group, dish).status_code == 200
    assert order(host, group).json()["result"] == "PLACED"


def test_new_allergy_after_the_preview_stops_the_order(person):
    host, friend = person(), person()
    dish = pick("dairy")
    group = start(host, dish)
    friend("POST", f"{group}/join", name="Ravi")
    add(host, group, dish)
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    friend("PUT", "/profile", **{**VEG, "allergens": ["dairy"], "address": "9 Park Street"})
    reply = host("POST", f"{group}/order", confirmation_id=confirmation)
    assert reply.json()["code"] == "GROUP_HAS_PROBLEMS"
    assert host("GET", "/orders").json() == []


def test_any_change_after_the_preview_stops_the_order(person):
    host, friend = person(), person()
    dish = pick()
    group = start(host, dish)
    friend("POST", f"{group}/join", name="Ravi")
    add(host, group, dish)
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    add(friend, group, dish)
    add(friend, group, dish, 0)  # back to the same dishes, but it did change
    reply = host("POST", f"{group}/order", confirmation_id=confirmation)
    assert reply.json()["code"] == "ORDER_CHANGED"


def test_only_the_host_can_order_or_close(person):
    host, friend = person(), person()
    dish = pick()
    group = start(host, dish)
    friend("POST", f"{group}/join", name="Ravi")
    add(friend, group, dish)
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    for reply in (
        friend("POST", f"{group}/preview"),
        friend("POST", f"{group}/order", confirmation_id=confirmation),
        friend("DELETE", group),
        friend("DELETE", f"{group}/members/1"),
    ):
        assert reply.json()["code"] == "HOST_ONLY"


def test_two_yeses_make_one_order(person):
    host = person()
    dish = pick()
    group = start(host, dish)
    add(host, group, dish)
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    results = [host("POST", f"{group}/order", confirmation_id=confirmation).json()["result"]
               for _ in range(2)]
    assert results == ["PLACED", "ALREADY_PLACED"]
    assert len(host("GET", "/orders").json()) == 1
    assert add(host, group, dish).json()["code"] == "GROUP_CLOSED"


def test_big_group_order_needs_a_second_yes(person):
    host = person(budget=50)
    dish = pick()
    group = start(host, dish)
    add(host, group, dish)
    first = order(host, group).json()
    assert first["result"] == "SECOND_CONFIRMATION_REQUIRED"
    assert host("GET", "/orders").json() == []
    second = first["second_preview"]["confirmation_id"]
    assert host("POST", f"{group}/order", confirmation_id=second).json()["result"] == "PLACED"


def test_cart_and_group_confirmations_do_not_mix(person):
    host = person()
    dish = pick()
    group = start(host, dish)
    add(host, group, dish)
    host("POST", "/cart/items", dish_id=dish.id)
    of_cart = host("POST", "/orders/preview").json()["confirmation_id"]
    of_group = host("POST", f"{group}/preview").json()["confirmation_id"]
    assert host("POST", f"{group}/order", confirmation_id=of_cart).json()["code"] == "ORDER_CHANGED"
    assert host("POST", "/orders", confirmation_id=of_group).json()["code"] == "ORDER_CHANGED"
    assert host("GET", "/orders").json() == []


def test_old_confirmation_and_old_group(person, clock):
    host = person()
    dish = pick()
    group = start(host, dish)
    add(host, group, dish)
    confirmation = host("POST", f"{group}/preview").json()["confirmation_id"]
    clock.time += 301
    reply = host("POST", f"{group}/order", confirmation_id=confirmation)
    assert reply.json()["code"] == "CONFIRMATION_EXPIRED"
    clock.time += 3 * 60 * 60
    assert host("POST", f"{group}/preview").json()["code"] == "GROUP_CLOSED"


def test_guest_joins_without_an_account(client, person):
    host = person(allergens=["peanut"])
    dish = pick(without=["peanut"])
    group = start(host, dish)
    before = client.get(f"/api{group}/invite").json()
    assert (before["host"], before["is_open"], before["joined"]) == ("Asha", True, False)
    assert "peanut" not in str(before)
    body = {"name": " Meera  K ", "diet": "jain", "allergens": ["milk"]}
    guest = person(client.post(f"/api{group}/guests", json=body).json()["token"])
    shown = guest("GET", group).json()
    assert shown["avoid"] == ["dairy", "peanut"]
    assert [m["name"] for m in shown["members"] if m["is_you"]] == ["Meera K"]
    assert guest("GET", f"{group}/invite").json()["joined"]


def test_strangers_see_nothing(client, person):
    host, stranger = person(), person()
    dish = pick()
    group = start(host, dish)
    assert client.get("/api" + group).status_code == 401
    for reply in (stranger("GET", group), stranger("GET", f"{group}/menu"),
                  add(stranger, group, dish)):
        assert reply.json()["code"] == "NOT_IN_GROUP"
    assert stranger("GET", "/groups/wrong/invite").status_code == 404


def test_leaving_removing_and_closing(person):
    host, one, two = person(), person(), person(allergens=["dairy"])
    dish = pick("dairy")
    group = start(host, dish)
    one("POST", f"{group}/join", name="Ravi")
    two("POST", f"{group}/join", name="Meera")
    assert add(one, group, dish).status_code == 409
    assert host("DELETE", f"{group}/members/3").status_code == 204
    assert add(one, group, dish).status_code == 200  # Meera's allergy left with Meera
    assert one("DELETE", f"{group}/members/2").status_code == 204
    assert host("GET", group).json()["total"] == 0
    assert host("DELETE", f"{group}/members/1").json()["code"] == "HOST_CANNOT_LEAVE"
    assert host("DELETE", group).status_code == 204
    assert one("POST", f"{group}/join", name="Ravi").json()["code"] == "GROUP_CLOSED"


def test_names_and_size(person):
    host = person()
    group = start(host, pick())
    assert person()("POST", f"{group}/join", name="asha").json()["code"] == "NAME_TAKEN"
    assert person()("POST", f"{group}/join", name="  ").status_code == 422
    for n in range(MAX_MEMBERS - 1):
        assert person()("POST", f"{group}/join", name=f"P{n}").status_code == 200
    assert person()("POST", f"{group}/join", name="Late").json()["code"] == "GROUP_FULL"


def test_dish_from_another_restaurant_is_refused(person):
    host = person()
    dish = pick()
    other = next(d for d in DISHES.values() if d.restaurant_id != dish.restaurant_id)
    group = start(host, dish)
    assert add(host, group, other).json()["code"] == "DISH_NOT_FOUND"


def test_group_dishes_are_not_your_usual(person):
    host = person()
    dish = pick()
    group = start(host, dish)
    add(host, group, dish)
    order(host, group)
    assert host("GET", "/ideas").json()["usual"] is None
