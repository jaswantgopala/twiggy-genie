"""Tests time-of-day ideas, "your usual" and live order updates."""
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from app import db, ideas, orders
from app.config import settings
from app.ideas import DISH_IDEAS, MEALS, meal_at
from app.schemas import CITY_CENTRES
from app.search import DISHES
from tests.test_genie import model, new_chat  # noqa: F401
from tests.test_genie import sessions as file_sessions  # noqa: F401
from tests.test_orders import add, clock, place, preview, shopper  # noqa: F401


@pytest.mark.parametrize(
    "hour, meal",
    [(4, "a late snack"), (5, "breakfast"), (11, "lunch"), (16, "a snack"), (22, "dinner"),
     (23, "a late snack"), (0, "a late snack")],
)
def test_meal_for_the_hour(hour, meal):
    assert meal_at(hour) == meal


def test_every_city_and_diet_gets_ideas_at_every_meal(client, sessions, monkeypatch):
    for starts, meal in MEALS:
        monkeypatch.setattr(ideas, "india_time", lambda: datetime(2026, 12, 24, starts))
        for city, (lat, lng) in CITY_CENTRES.items():
            for diet in ("veg", "jain", "eggetarian", "nonveg"):
                user = SimpleNamespace(
                    id="x", diet=diet, allergens=[], city=city, lat=lat, lng=lng
                )
                with sessions() as session:
                    found = ideas.get_ideas(session, user)
                assert found.meal == meal and found.usual is None
                assert 2 <= len(found.dishes) <= 3, (meal, city, diet, found.dishes)


def test_ideas_leave_out_unsafe_dishes(client, monkeypatch):
    monkeypatch.setattr(ideas, "india_time", lambda: datetime(2026, 12, 24, 8))
    body = {"diet": "veg", "allergens": ["gluten"], "city": "Bengaluru"}
    token = client.post("/api/eval/token", json=body).json()["token"]
    found = client.get("/api/ideas", headers={"Authorization": f"Bearer {token}"}).json()["dishes"]
    assert found
    for name in found:
        assert any(d.name == name and "gluten" not in d.allergens for d in DISHES.values())
    assert client.get("/api/ideas").status_code == 401


def usual(user):
    return user("GET", "/ideas").json()["usual"]


def order(user, dish_id):
    add(user, dish_id=dish_id)
    return place(user, preview(user)).json()["order"]["id"]


@pytest.fixture
def other_dish():
    """Another safe dish from the restaurant that sells D0017."""
    home = DISHES["D0017"].restaurant_id
    return next(
        d.id for d in DISHES.values()
        if d.restaurant_id == home and d.veg_type == "veg" and d.id != "D0017"
    )


def test_usual_is_the_dish_ordered_most(shopper, clock, other_dish):
    user = shopper()
    assert usual(user) is None  # nothing ordered yet
    place(user, preview(user))
    clock.skip(1)
    order(user, other_dish)
    assert usual(user)["dish_id"] == other_dish  # one each, so the newer one
    clock.skip(1)
    order(user, "D0017")
    assert usual(user)["dish_id"] == "D0017"
    assert usual(user)["times"] == 2
    assert usual(shopper()) is None  # private to each user


def test_usual_ignores_cancelled_orders(shopper):
    user = shopper()
    order_id = place(user, preview(user)).json()["order"]["id"]
    user("POST", f"/orders/{order_id}/cancel")
    assert usual(user) is None


@pytest.mark.parametrize("change", [{"city": "Delhi"}, {"allergens": ["dairy", "gluten", "soy"]}])
def test_usual_follows_the_profile(shopper, change):
    unsafe = next(
        d.id for d in DISHES.values()
        if d.allergens & {"dairy", "gluten"} and d.veg_type == "veg"
        and not ideas.check_restaurant(ideas.RESTAURANTS[d.restaurant_id], "Bengaluru")
    )
    user = shopper()
    user("DELETE", "/cart")
    order(user, unsafe)
    assert usual(user)["dish_id"] == unsafe
    user("PUT", "/profile", json={**user.profile, **change})
    assert usual(user) is None


# --- Live updates ---


@pytest.fixture
def live(client, sessions, clock, monkeypatch):
    """Reads the live updates. Waiting moves the test clock instead of really waiting."""
    monkeypatch.setattr(db, "SessionLocal", sessions)

    async def skip(seconds):
        clock.skip(seconds / 2)

    monkeypatch.setattr(orders.anyio, "sleep", skip)

    def read(user):
        reply = user("GET", "/orders/live")
        assert reply.headers["content-type"].startswith("text/event-stream")
        return [json.loads(line[6:]) for line in reply.text.split("\n") if line.startswith("data: ")]

    return read


def test_live_sends_every_status_then_ends(shopper, live):
    user = shopper()
    order_id = place(user, preview(user)).json()["order"]["id"]
    events = live(user)
    assert {e["id"] for e in events} == {order_id}
    assert list(dict.fromkeys(e["status"] for e in events)) == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED",
    ]
    assert all(a != b for a, b in zip(events, events[1:]))  # only real changes are sent
    assert events[-1] == user("GET", f"/orders/{order_id}").json()


def test_live_is_private(shopper, live, client):
    a, b = shopper(), shopper()
    place(a, preview(a))
    assert live(b) == []
    assert client.get("/api/orders/live").status_code == 401


def test_live_shows_a_cancelled_order(shopper, live):
    user = shopper()
    order_id = place(user, preview(user)).json()["order"]["id"]
    user("POST", f"/orders/{order_id}/cancel")
    assert [e["status"] for e in live(user)] == ["CANCELLED"]


def test_live_ends_after_a_while(shopper, live, monkeypatch):
    monkeypatch.setattr(orders, "LIVE_MAX_SECONDS", 6)
    user = shopper()
    place(user, preview(user))
    assert live(user)[-1]["status"] == "PLACED"
    assert settings.order_speed == 1


class TestGenieKnowsTheUsual:
    @pytest.fixture
    def sessions(self, file_sessions):  # noqa: F811
        return file_sessions

    def test_prompt(self, new_chat, model):  # noqa: F811
        say = new_chat()
        steps = [("add_to_cart", {"dish_id": "D0017"}), ("preview_order", {})]
        model.script = list(steps)
        say("I want medu vada")
        assert "usual dish" not in model.seen[-1][0]["content"]  # a new user has none
        say("yes")

        model.script = list(steps)
        shown = say("my usual please")
        prompt = model.seen[-1][0]["content"]
        assert "D0017 Medu Vada" in prompt and "in 1 of" in prompt
        assert shown["needs_yes"]
        assert len(say.orders()) == 1  # still waits for a yes
