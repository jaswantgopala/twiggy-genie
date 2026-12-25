from datetime import datetime

import pytest

from app import orders
from app.config import settings
from app.ideas import INDIA

DISH, PRICE, RESTAURANT = "D0017", 286, "Chaat Hub 1"  # Medu Vada


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        time = 0.0

        def at(self, *when):
            self.time = datetime(*when, tzinfo=INDIA).timestamp()

    clock = Clock()
    monkeypatch.setattr(orders, "now", lambda: clock.time)
    monkeypatch.setattr(settings, "order_speed", 1)
    return clock


@pytest.fixture
def person(client):
    def make():
        profile = {"diet": "veg", "allergens": [], "city": "Bengaluru"}
        token = client.post("/api/eval/token", json=profile).json()["token"]

        def call(method, path, **json):
            headers = {"Authorization": f"Bearer {token}"}
            return client.request(method, "/api" + path, headers=headers, json=json or None).json()

        return call

    return make


def buy(user, quantity=1):
    user("POST", "/cart/items", dish_id=DISH, quantity=quantity)
    confirmation = user("POST", "/orders/preview")["confirmation_id"]
    return user("POST", "/orders", confirmation_id=confirmation)["order"]


def test_no_orders(person, clock):
    clock.at(2026, 12, 25, 12)
    shown = person()("GET", "/spending")
    assert [d["day"][-2:] for d in shown["days"]] == ["19", "20", "21", "22", "23", "24", "25"]
    assert (shown["total"], shown["orders"], shown["week_before"]) == (0, 0, 0)


def test_each_day_in_india(person, clock):
    user = person()
    clock.at(2026, 12, 11, 23, 59)
    buy(user)  # too old to count at all
    clock.at(2026, 12, 18, 23, 59)
    buy(user, 3)  # the week before
    clock.at(2026, 12, 19, 0, 1)
    buy(user)  # the first minutes of the week
    clock.at(2026, 12, 25, 1)  # still 24 December in UTC
    buy(user, 2)
    clock.at(2026, 12, 25, 22)
    buy(user)
    shown = user("GET", "/spending")
    assert [(d["total"], d["orders"]) for d in shown["days"]] == [
        (PRICE, 1), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (PRICE * 3, 2)]
    assert (shown["total"], shown["orders"], shown["week_before"]) == (PRICE * 4, 3, PRICE * 3)


def test_cancelled_orders_and_other_people_do_not_count(person, clock):
    clock.at(2026, 12, 25, 12)
    user, other = person(), person()
    buy(other, 2)
    order = buy(user)
    assert user("GET", "/spending")["total"] == PRICE
    user("POST", f"/orders/{order['id']}/cancel")
    assert user("GET", "/spending")["total"] == 0


def test_group_orders_count_for_the_host_only(person, clock):
    clock.at(2026, 12, 25, 12)
    host, friend = person(), person()
    buy(host)
    place = host("GET", "/restaurants/search?query=Chaat Hub 1")["results"][0]["restaurant"]
    assert place["name"] == RESTAURANT
    group = "/groups/" + host("POST", "/groups", restaurant_id=place["id"], name="Asha")["code"]
    friend("POST", f"{group}/join", name="Ravi")
    friend("PUT", f"{group}/items/{DISH}", quantity=2)
    confirmation = host("POST", f"{group}/preview")["confirmation_id"]
    host("POST", f"{group}/order", confirmation_id=confirmation)
    shown = host("GET", "/spending")
    assert (shown["total"], shown["group_total"], shown["orders"]) == (PRICE * 3, PRICE * 2, 2)
    assert friend("GET", "/spending")["total"] == 0


def test_needs_a_token(client):
    assert client.get("/api/spending").status_code == 401
