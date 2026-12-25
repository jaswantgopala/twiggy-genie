import pytest

from app.search import DISHES, MENUS, RESTAURANTS

VEG = {"diet": "veg", "allergens": [], "city": "Bengaluru"}
DISH = DISHES["D0017"]  # Medu Vada, ₹286
OTHER = next(d for d in MENUS[DISH.restaurant_id] if d.veg_type == "veg" and d.allergens - DISH.allergens)
ELSEWHERE = next(
    d for d in DISHES.values()
    if d.restaurant_id != DISH.restaurant_id and d.veg_type == "veg"
    and RESTAURANTS[d.restaurant_id].is_open and RESTAURANTS[d.restaurant_id].city == "Bengaluru"
)


@pytest.fixture
def person(client):
    def make():
        token = client.post("/api/eval/token", json=VEG).json()["token"]

        def call(method, path, **json):
            headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, "/api" + path, headers=headers, json=json or None)

        return call

    return make


def buy(user, *dishes):
    for dish, quantity in dishes:
        assert user("POST", "/cart/items", dish_id=dish.id, quantity=quantity).status_code == 200
    placed = user("POST", "/orders", confirmation_id=preview(user)).json()
    if placed["second_preview"]:
        again = placed["second_preview"]["confirmation_id"]
        placed = user("POST", "/orders", confirmation_id=again).json()
    return f"/orders/{placed['order']['id']}/again"


def preview(user):
    return user("POST", "/orders/preview").json()["confirmation_id"]


def cart(user):
    return {i["dish_id"]: i["quantity"] for i in user("GET", "/cart").json()["items"]}


def change_profile(user, **changes):
    assert user("PUT", "/profile", **{**VEG, "address": "12 MG Road", **changes}).status_code == 200


def test_fills_the_cart_but_orders_nothing(person):
    user = person()
    again = buy(user, (DISH, 2), (OTHER, 1))
    reply = user("POST", again, replace=False).json()
    assert reply["left_out"] == []
    assert cart(user) == {DISH.id: 2, OTHER.id: 1}
    assert len(user("GET", "/orders").json()) == 1
    assert user("POST", "/orders", confirmation_id=preview(user)).status_code == 200


def test_asks_before_replacing_a_cart(person):
    user = person()
    again = buy(user, (DISH, 2))
    user("POST", "/cart/items", dish_id=ELSEWHERE.id)
    assert user("POST", again, replace=False).json()["code"] == "CART_NOT_EMPTY"
    assert cart(user) == {ELSEWHERE.id: 1}
    assert user("POST", again, replace=True).status_code == 200
    assert cart(user) == {DISH.id: 2}
    assert user("POST", again, replace=True).status_code == 200  # the same dish comes back
    assert cart(user) == {DISH.id: 2}


def test_new_allergy_leaves_a_dish_out(person):
    user = person()
    again = buy(user, (DISH, 1), (OTHER, 1))
    change_profile(user, allergens=sorted(OTHER.allergens - DISH.allergens))
    assert user("POST", again, replace=False).json()["left_out"] == [OTHER.name]
    assert cart(user) == {DISH.id: 1}


def test_nothing_fits_keeps_the_cart(person):
    user = person()
    again = buy(user, (OTHER, 1))
    change_profile(user, allergens=sorted(OTHER.allergens - DISH.allergens))
    user("POST", "/cart/items", dish_id=DISH.id)
    assert user("POST", again, replace=True).json()["code"] == "NOTHING_FITS"
    assert cart(user) == {DISH.id: 1}


def test_after_moving_to_another_city(person):
    user = person()
    again = buy(user, (DISH, 1))
    change_profile(user, city="Delhi")
    assert user("POST", again, replace=False).json()["code"] == "OUT_OF_AREA"


def test_an_earlier_yes_does_not_count(person):
    user = person()
    again = buy(user, (DISH, 1))
    user("POST", "/cart/items", dish_id=DISH.id)
    old = preview(user)
    user("POST", again, replace=True)  # the same dish and price as in the preview
    assert user("POST", "/orders", confirmation_id=old).json()["code"] == "ORDER_CHANGED"


def test_group_orders_and_other_people(person):
    user = person()
    code = user("POST", "/groups", restaurant_id=DISH.restaurant_id, name="Asha").json()["code"]
    user("PUT", f"/groups/{code}/items/{DISH.id}", quantity=1)
    confirmation = user("POST", f"/groups/{code}/preview").json()["confirmation_id"]
    user("POST", f"/groups/{code}/order", confirmation_id=confirmation)
    buy(user, (DISH, 1))
    shown = {order["is_group"]: order["id"] for order in user("GET", "/orders").json()}
    assert set(shown) == {True, False}
    refused = user("POST", f"/orders/{shown[True]}/again", replace=False)
    assert refused.json()["code"] == "GROUP_ORDER"
    assert person()("POST", f"/orders/{shown[False]}/again", replace=False).status_code == 404
