import pytest

from app import orders
from app.config import settings


@pytest.fixture
def clock(monkeypatch):
    """A clock that tests can move forward. One real minute counts as one minute."""

    class Clock:
        time = 1_000_000.0

        def skip(self, minutes):
            self.time += minutes * 60

    clock = Clock()
    monkeypatch.setattr(orders, "now", lambda: clock.time)
    monkeypatch.setattr(settings, "order_speed", 1)
    return clock


@pytest.fixture
def shopper(client, clock):
    """Returns a function that creates a test user with Medu Vada (₹286) in the cart."""

    def make(quantity=1, budget=None):
        profile = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": budget}
        token = client.post("/api/eval/token", json=profile).json()["token"]

        def call(method, path, **kwargs):
            headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, "/api" + path, headers=headers, **kwargs)

        call.profile = {**profile, "address": "12 MG Road"}
        add(call, quantity)
        return call

    return make


def add(user, quantity=1, dish_id="D0017"):
    reply = user("POST", "/cart/items", json={"dish_id": dish_id, "quantity": quantity})
    assert reply.status_code == 200


def preview(user):
    return user("POST", "/orders/preview").json()["confirmation_id"]


def place(user, confirmation_id):
    return user("POST", "/orders", json={"confirmation_id": confirmation_id})


def test_preview_then_place(shopper):
    user = shopper()
    shown = user("POST", "/orders/preview").json()
    assert shown["cart"]["total"] == 286
    assert shown["address"]
    assert user("GET", "/orders").json() == []  # a preview is not an order

    placed = place(user, shown["confirmation_id"]).json()
    assert placed["result"] == "PLACED"
    assert placed["order"]["status"] == "PLACED"
    assert placed["order"]["total"] == 286
    assert user("GET", "/cart").json()["items"] == []
    assert len(user("GET", "/orders").json()) == 1


def test_made_up_id_is_refused(shopper):
    user = shopper()
    assert place(user, "yes").json()["code"] == "CONFIRMATION_NOT_FOUND"
    assert user("POST", "/orders", json={}).status_code == 422
    assert user("GET", "/orders").json() == []


def test_same_id_twice_places_one_order(shopper):
    user = shopper()
    confirmation_id = preview(user)
    first = place(user, confirmation_id).json()
    add(user)  # a new cart must not be ordered with the old id
    second = place(user, confirmation_id).json()
    assert second["result"] == "ALREADY_PLACED"
    assert second["order"]["id"] == first["order"]["id"]
    assert len(user("GET", "/orders").json()) == 1


def test_id_expires_after_five_minutes(shopper, clock):
    user = shopper()
    confirmation_id = preview(user)
    clock.skip(5)
    assert place(user, confirmation_id).json()["code"] == "CONFIRMATION_EXPIRED"


def test_cart_change_cancels_the_id(shopper):
    user = shopper()
    confirmation_id = preview(user)
    add(user)
    assert place(user, confirmation_id).json()["code"] == "ORDER_CHANGED"
    # Going back to the same dishes does not bring the old id back.
    user("PUT", "/cart/items/D0017", json={"quantity": 1})
    assert place(user, confirmation_id).json()["code"] == "ORDER_CHANGED"


def test_address_change_cancels_the_id(shopper):
    user = shopper()
    confirmation_id = preview(user)
    user("PUT", "/profile", json=user.profile)
    assert place(user, confirmation_id).json()["code"] == "ORDER_CHANGED"


def test_new_allergy_blocks_the_order(shopper):
    user = shopper()
    user("DELETE", "/cart")
    add(user, dish_id="D0010")  # Lemon Rice contains peanut
    confirmation_id = preview(user)
    user("PUT", "/profile", json={**user.profile, "allergens": ["peanut"]})
    assert place(user, confirmation_id).json()["code"] == "ALLERGEN_CONFLICT"
    assert user("POST", "/orders/preview").json()["code"] == "ALLERGEN_CONFLICT"
    assert user("GET", "/orders").json() == []


def test_empty_cart_cannot_be_previewed(shopper):
    user = shopper()
    user("DELETE", "/cart")
    assert user("POST", "/orders/preview").json()["code"] == "EMPTY_CART"


@pytest.mark.parametrize("quantity, budget", [(8, None), (2, 500)])  # ₹2,288 and ₹572
def test_expensive_orders_need_a_second_yes(shopper, quantity, budget):
    user = shopper(quantity, budget)
    first_id = preview(user)
    reply = place(user, first_id).json()
    assert reply["result"] == "SECOND_CONFIRMATION_REQUIRED"
    assert reply["order"] is None
    assert user("GET", "/orders").json() == []

    assert place(user, first_id).json()["code"] == "CONFIRMATION_EXPIRED"
    second_id = reply["second_preview"]["confirmation_id"]
    assert place(user, second_id).json()["result"] == "PLACED"


def test_orders_and_ids_are_private(shopper):
    a, b = shopper(), shopper()
    confirmation_id = preview(a)
    assert place(b, confirmation_id).json()["code"] == "CONFIRMATION_NOT_FOUND"
    order_id = place(a, confirmation_id).json()["order"]["id"]
    assert b("GET", f"/orders/{order_id}").status_code == 404
    assert b("POST", f"/orders/{order_id}/cancel").status_code == 404


def test_status_moves_forward(shopper, clock):
    user = shopper()
    order = place(user, preview(user)).json()["order"]
    minutes = order["minutes_left"]
    seen = ["PLACED"]
    for _ in range(minutes):
        clock.skip(1)
        status = user("GET", f"/orders/{order['id']}").json()["status"]
        if status != seen[-1]:
            seen.append(status)
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_cancel_early_but_not_late(shopper, clock):
    user = shopper()
    early = place(user, preview(user)).json()["order"]["id"]
    assert user("POST", f"/orders/{early}/cancel").json()["status"] == "CANCELLED"
    clock.skip(500)
    assert user("GET", f"/orders/{early}").json()["status"] == "CANCELLED"

    add(user)
    late = place(user, preview(user)).json()["order"]
    clock.skip(late["minutes_left"] / 2)
    assert user("POST", f"/orders/{late['id']}/cancel").json()["code"] == "TOO_LATE_TO_CANCEL"

def test_two_yeses_at_the_same_moment_make_one_order(tmp_path):
    """Uses a real file and real threads, because the danger is in the timing."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import cart
    from app.db import Base
    from app.models import Order, User
    from app.schemas import CITY_CENTRES
    from app.shop_schemas import AddItem

    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"timeout": 20})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    lat, lng = CITY_CENTRES["Bengaluru"]
    for round_number in range(8):
        user_id = f"u{round_number}"
        with sessions() as db:
            user = User(id=user_id, address="12 MG Road", city="Bengaluru", lat=lat, lng=lng,
                        diet="veg", allergens=[])
            db.add(user)
            db.commit()
            cart.add_to_cart(db, user, AddItem(dish_id="D0017"))
            confirmation_id = orders.preview_order(db, user).confirmation_id
        together = Barrier(4)

        def say_yes(_):
            with sessions() as db:
                user = db.get(User, user_id)
                together.wait()
                try:
                    return orders.place_order(db, user, confirmation_id).result.value
                except orders.ShopError as error:
                    return error.code

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(say_yes, range(4)))
        assert results.count("PLACED") == 1, results
        with sessions() as db:
            assert db.query(Order).filter_by(user_id=user_id).count() == 1
    engine.dispose()
