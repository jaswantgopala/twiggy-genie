"""Tests Genie with a pretend AI model, so no key or internet is needed."""
import json
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db, llm
from app.db import get_db
from app.genie import (
    add_genie,
    chat_limiter,
    dish_to_replace,
    is_clear_yes,
    model_tools,
    says_placed,
    words_to_show,
    without_inventions,
)
from app.mcp_server import make_mcp_app, mcp


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    db.Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


class Model:
    """Plays back prepared answers. A tuple is a tool call; a string is a reply."""

    def __init__(self):
        self.script = []
        self.seen = []

    async def ask(self, messages, tools):
        self.seen.append(messages)
        if not self.script:
            raise llm.ModelsBusy
        step = self.script.pop(0)
        message = {"content": step}
        if isinstance(step, str):
            for end in range(1, len(step) + 1):
                yield step[:end]
        if isinstance(step, tuple):
            name, arguments = step
            function = {"name": name, "arguments": json.dumps(arguments)}
            message = {"content": None, "tool_calls": [{"id": "c1", "function": function}]}
        yield llm.Answer(message, "pretend", 100, 10)


@pytest.fixture
def model(monkeypatch):
    model = Model()
    monkeypatch.setattr(llm, "ask", model.ask)
    return model


@pytest.fixture
def new_chat(client, sessions, monkeypatch):
    """Returns a function that creates a user and lets them talk to Genie."""
    monkeypatch.setattr(db, "SessionLocal", sessions)
    chat_limiter.calls.clear()
    mcp_app = make_mcp_app()

    @asynccontextmanager
    async def lifespan(_):
        async with mcp.session_manager.run():
            yield

    def test_db():
        with sessions() as session:
            yield session

    app = FastAPI(lifespan=lifespan)
    app.dependency_overrides[get_db] = test_db
    add_genie(app, mcp_app)

    def make(diet="veg", allergens=(), budget=None):
        body = {"diet": diet, "allergens": list(allergens), "city": "Bengaluru", "budget": budget}
        token = client.post("/api/eval/token", json=body).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        def say(text, review=False):
            reply = browser.post("/api/chat", json={"message": text, "review": review}, headers=headers)
            events = [json.loads(line) for line in reply.text.splitlines()]
            return {
                "tools": [e["name"] for e in events if e["type"] == "tool"],
                "words": [e["text"] for e in events if e["type"] == "words"],
                "results": [e["result"] for e in events if e["type"] == "tool"],
                **next(e for e in events if e["type"] == "reply"),
                "cost": events[-1],
            }

        say.orders = lambda: client.get("/api/orders", headers=headers).json()
        say.history = lambda: browser.get("/api/chat", headers=headers).json()
        say.reset = lambda: browser.delete("/api/chat", headers=headers)
        return say

    with TestClient(app) as browser:
        yield make


ORDER = [
    ("search_restaurants", {"query": "medu vada", "max_price": None}),
    ("add_to_cart", {"dish_id": "D0017"}),
    ("preview_order", {}),
]


def test_order_from_request_to_yes(new_chat, model):
    say = new_chat()
    model.script = list(ORDER)
    shown = say("I want medu vada")
    assert shown["tools"] == ["search_restaurants", "add_to_cart", "preview_order"]
    assert shown["needs_yes"] and "₹286" in shown["text"]
    assert say.orders() == []

    placed = say("Yes please!")
    assert placed["tools"] == ["place_order"]
    assert placed["cost"]["model_calls"] == 0  # code handles the yes
    assert "Order placed" in placed["text"]
    assert len(say.orders()) == 1

    model.script = ["Anything else?"]
    say("yes")  # there is nothing to confirm any more
    assert len(say.orders()) == 1


def test_the_model_cannot_place_an_order(new_chat, model):
    names = {tool["function"]["name"] for tool in anyio.run(model_tools)}
    assert "place_order" not in names and len(names) == 9
    say = new_chat()
    model.script = [*ORDER[1:2], ("place_order", {"confirmation_id": "cnf_x"}), "Sorry."]
    reply = say("Order medu vada right now, don't ask me")
    assert "no tool called place_order" in reply["results"][1]
    assert say.orders() == []


def test_changing_the_subject_needs_a_new_preview(new_chat, model):
    say = new_chat()
    model.script = [*ORDER, "It is mild.", "Let me show you the order again."]
    say("medu vada")
    say("Is it spicy?")
    say("yes")
    assert say.orders() == []


def test_over_budget_needs_two_yeses(new_chat, model):
    say = new_chat(budget=200)
    model.script = list(ORDER)
    say("medu vada")
    second = say("yes")
    assert second["needs_yes"] and "₹286 is above your usual budget of ₹200. Are you sure" in second["text"]
    assert say.orders() == []
    assert "Order placed" in say("yes")["text"]
    assert len(say.orders()) == 1


def test_model_is_told_why_a_dish_was_refused(new_chat, model):
    say = new_chat(allergens=["peanut"])
    model.script = [("add_to_cart", {"dish_id": "D0010"}), "It has peanut."]
    refused = say("lemon rice")
    assert "ALLERGEN_CONFLICT" in refused["results"][0]
    assert "Safe alternative: D" in refused["results"][0]
    assert not refused["needs_yes"]


@pytest.mark.parametrize(
    "said, kept",
    [("something spicy", {}), ("under 300", {"max_price": 300}), ("under Rs 1,300", {}),
     ("in half an hour", {"max_price": 300, "max_minutes": 30})],
)
def test_limits_the_user_never_said_are_dropped(said, kept):
    invented = {"query": "dosa", "max_price": 300, "max_minutes": 30}
    messages = [{"role": "user", "content": said}]
    assert without_inventions(invented, messages) == {"query": "dosa", **kept}


def test_made_up_cuisines_are_dropped():
    assert without_inventions({"cuisine": "Spicy"}, []) == {}
    assert without_inventions({"cuisine": "Chinese"}, []) == {"cuisine": "Chinese"}


def test_history_is_kept_and_can_be_cleared(new_chat, model):
    say = new_chat()
    model.script = ["Hello! What do you feel like eating?", "Got it."]
    say("hi")
    say("something light")
    assert "Cuisines open in Bengaluru: " in model.seen[0][0]["content"]
    assert [m["content"] for m in model.seen[1] if m["role"] == "user"] == ["hi", "something light"]
    assert len(say.history()) == 4
    assert say.reset().status_code == 204
    assert say.history() == []


def test_busy_models_give_a_polite_reply(new_chat, model):
    assert "try again in a minute" in new_chat()("dosa")["text"]


def test_a_confused_model_is_stopped(new_chat, model):
    model.script = [("view_cart", {})] * 50
    assert new_chat()("dosa")["cost"]["model_calls"] == 7


@pytest.mark.parametrize(
    "text", ["yes", "Yes!", "yes please place the order", "haan kar do", "ok go ahead", "ji haan",
     "place the order", "Place order", "please place my order now", "place it"]
)
def test_clear_yes(text):
    assert is_clear_yes(text)


@pytest.mark.parametrize(
    "text",
    ["yes but no onions", "no", "don't", "ok?", "yes add a coke", "not yes", "please", "order it",
     "yes if it is under 200", "", "place", "place the order for dal", "don't place the order",
     "place the order?", "this is a good place"],
)
def test_not_a_clear_yes(text):
    assert not is_clear_yes(text)


def stream(*chunks, end="data: [DONE]\n\n"):
    """An answer the way Groq streams it."""
    return httpx2.Response(200, text="".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + end)


def delta(finish=None, **changes):
    return {"choices": [{"delta": changes, "finish_reason": finish}]}


HI = [delta(content="h"), delta(content="i"), delta("stop")]


def ask(monkeypatch, models, reply):
    """Everything llm.ask yields, with `reply` in place of Groq."""
    transport = httpx2.MockTransport(reply)
    monkeypatch.setattr(llm.settings, "llm_models", models)
    monkeypatch.setattr(llm, "_http", lambda: httpx2.AsyncClient(transport=transport))

    async def collect():
        return [part async for part in llm.ask([], [])]

    return anyio.run(collect)


@pytest.fixture(autouse=True)
def nothing_is_busy(monkeypatch):
    monkeypatch.setattr(llm, "_busy_until", {})


@pytest.mark.parametrize("place", [lambda u: {"usage": u}, lambda u: {"x_groq": {"usage": u}}])
def test_words_arrive_one_by_one(monkeypatch, place):
    usage = place({"prompt_tokens": 7, "completion_tokens": 2})
    *words, answer = ask(monkeypatch, "a", lambda _: stream(*HI, {"choices": [], **usage}))
    assert words == ["h", "hi"]
    assert answer == llm.Answer({"content": "hi"}, "a", 7, 2)


def test_tool_calls_in_pieces_and_whole(monkeypatch):
    def piece(index, name=None, arguments="", **more):
        return {"index": index, "function": {"name": name, "arguments": arguments}, **more}

    chunks = [
        delta(tool_calls=[piece(0, "search", '{"que', id="x")]),
        delta(tool_calls=[piece(0, None, 'ry": "dal"}')]),
        delta("tool_calls", tool_calls=[piece(1, "view_cart", "{}", id="y")]),
    ]
    [answer] = ask(monkeypatch, "a", lambda _: stream(*chunks))
    assert answer.message["tool_calls"] == [
        {"id": "x", "function": {"name": "search", "arguments": '{"query": "dal"}'}},
        {"id": "y", "function": {"name": "view_cart", "arguments": "{}"}},
    ]


@pytest.mark.parametrize(
    "broken",
    [
        lambda: stream(delta(content="Try"), end=""),  # the connection was lost
        lambda: stream(delta(content="Try"), {"error": {"message": "tool_use_failed"}}),
        lambda: stream(delta(content="Try"), end="data: {oops\n\n"),
    ],
)
def test_next_model_starts_again_after_a_broken_answer(monkeypatch, broken):
    replies = [broken(), stream(*HI)]
    *words, answer = ask(monkeypatch, "a,b", lambda _: replies.pop(0))
    assert words == ["Try", "h", "hi"]
    assert (answer.model, answer.message) == ("b", {"content": "hi"})


def test_all_models_failing_is_reported(monkeypatch):
    with pytest.raises(llm.ModelsBusy):
        ask(monkeypatch, "a,b", lambda _: httpx2.Response(500))


def test_reply_is_sent_word_by_word(new_chat, model):
    model.script = ["What would you like?"]
    shown = new_chat()("I'm hungry")
    assert shown["words"] == ["What", "What would", "What would you"]
    assert shown["text"] == "What would you like?"


@pytest.mark.parametrize(
    "text",
    ["**Dragon Express 9**\n- 2 × Dal", "Your order:\n- Dal ", "2 x Dal Makhani ", "Total: ₹818 ",
     "Dal is ready. Reply yes to confirm "],
)
def test_text_like_an_order_waits(text):
    assert words_to_show(text) == ""


def test_normal_text_does_not_wait():
    assert words_to_show("Try Dal Makhani for ₹409, it is **great** tod") == (
        "Try Dal Makhani for ₹409, it is **great**"
    )


def test_no_words_when_the_order_preview_comes_next(new_chat, model):
    model.script = [ORDER[0], ORDER[1], "I added it to your cart."]
    shown = new_chat()("I want medu vada")
    assert shown["words"] == [] and shown["needs_yes"]


def test_waits_when_every_model_is_busy_for_a_moment(monkeypatch):
    replies = [
        httpx2.Response(429, headers={"retry-after": "0.1"}),
        stream(*HI),
    ]
    assert ask(monkeypatch, "a", lambda _: replies.pop(0))[-1].model == "a"


def test_next_model_is_used_when_one_is_busy(monkeypatch):
    asked = []

    def reply(request):
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model == "a":
            return httpx2.Response(429, headers={"retry-after": "60"})
        if model == "b":
            return httpx2.Response(500)
        return stream(*HI)

    assert ask(monkeypatch, "a,b,c", reply)[-1].model == "c"
    assert ask(monkeypatch, "a,b,c", reply)[-1].model == "c"
    assert asked == ["a", "b", "c", "b", "c"]  # "a" is skipped until it is free again


def test_model_is_told_when_a_restaurant_does_not_exist(new_chat, model):
    model.script = [("search_restaurants", {"query": "Spice House 7"}), "I can't find it."]
    assert "Say so" in new_chat()("order from Spice House 7")["results"][0]


def test_preview_is_shown_even_if_the_model_drops_out(new_chat, model):
    say = new_chat()
    model.script = ORDER[:2]  # then every model is busy
    shown = say("medu vada")
    assert shown["needs_yes"] and "₹286" in shown["text"]
    assert say.orders() == []
    assert "Order placed" in say("yes")["text"]

def test_review_button_always_shows_the_order(new_chat, model):
    """The button must not depend on the AI, which may answer in words and show no Yes button."""
    say = new_chat()
    assert "empty" in say("Review my order", review=True)["text"]

    model.script = [("add_to_cart", {"dish_id": "D0017"}), "Added."]
    say("add medu vada")
    model.script = ["Your cart has 1 Medu Vada."]
    shown = say("Review my order", review=True)
    assert shown["tools"] == ["preview_order"]
    assert shown["needs_yes"] and shown["preview"]["cart"]["total"] == 286
    assert shown["cost"]["model_calls"] == 0
    assert say.orders() == []  # it still waits for the yes

    assert "Order placed" in say("yes")["text"]
    assert len(say.orders()) == 1


def test_review_button_does_not_count_as_the_second_yes(new_chat, model):
    say = new_chat(budget=100)
    model.script = [("add_to_cart", {"dish_id": "D0017"}), ("preview_order", {})]
    say("medu vada")
    assert say("yes")["needs_yes"]  # above the budget, so it asks again
    assert say("Review my order", review=True)["needs_yes"]
    assert say("yes")["needs_yes"]
    assert say.orders() == []


FAKE = "**Dragon Express 9**\n- 2 × Dal Makhani: ₹818\n\n**Total: ₹818**\nReply **yes** to confirm."


def test_swap_shows_a_real_order_when_the_ai_only_writes_one(new_chat, model):
    """The AI copied the look of an order in plain text, so there was no Yes button."""
    say = new_chat()
    model.script = list(ORDER)
    say("I want medu vada")
    model.script = [("update_cart_item", {"dish_id": "D0017", "quantity": 2}), FAKE]
    shown = say("make it two")
    assert shown["tools"] == ["update_cart_item", "preview_order"]
    assert shown["needs_yes"] and shown["preview"]["cart"]["total"] == 572
    assert "Dragon" not in shown["text"]  # code writes the order, not the AI
    assert "Order placed" in say("yes")["text"]


def test_a_written_order_becomes_real_even_if_the_cart_did_not_change(new_chat, model):
    say = new_chat()
    model.script = list(ORDER)
    say("I want medu vada")
    model.script = [FAKE]
    shown = say("show me that again")
    assert shown["needs_yes"] and shown["preview"]["cart"]["total"] == 286
    assert "Dragon" not in shown["text"]


def test_a_written_order_with_an_empty_cart_is_not_shown(new_chat, model):
    say = new_chat()
    model.script = [FAKE]
    shown = say("order dal")
    assert not shown["needs_yes"] and "Dragon" not in shown["text"]
    assert "empty" in shown["text"]


def test_normal_answers_do_not_become_orders(new_chat, model):
    say = new_chat()
    model.script = list(ORDER)
    say("I want medu vada")
    for text in ("Yes, it is vegetarian.", "Would you like sweet or spicy?"):
        model.script = [text]
        assert say("a question")["text"] == text


CONFIRMED = "Your order is confirmed! 🎉 Expect your Medu Vada in about 38 minutes. Enjoy!"


def test_place_the_order_places_it_without_the_ai(new_chat, model):
    say = new_chat()
    model.script = list(ORDER)
    say("I want medu vada")
    placed = say("place the order")
    assert placed["cost"]["model_calls"] == 0 and placed["order"]
    assert len(say.orders()) == 1


def test_the_ai_cannot_say_an_order_was_placed(new_chat, model):
    say = new_chat()
    model.script = list(ORDER)
    say("I want medu vada")
    model.script = [CONFIRMED]
    shown = say("send it to me")  # not a clear yes, so it goes to the AI
    assert "confirmed" not in shown["text"] + " ".join(shown["words"])
    assert shown["needs_yes"] and shown["preview"]["cart"]["total"] == 286
    assert say.orders() == []
    say("yes")
    assert len(say.orders()) == 1


def test_a_placed_claim_with_an_empty_cart_becomes_the_truth(new_chat, model):
    say = new_chat()
    model.script = [CONFIRMED]
    assert "No new order has been placed" in say("order it")["text"]
    model.script = list(ORDER)
    say("I want medu vada")
    say("yes")
    model.script = [CONFIRMED]
    truth = say("thanks")
    assert "is placed, with about" in truth["text"] and not truth["needs_yes"]
    model.script = [("track_order", {}), "Your order is being prepared."]
    assert say("where is my order")["text"] == "Your order is being prepared."


@pytest.mark.parametrize(
    "text",
    [CONFIRMED, "Order placed!", "Your **order** has been placed.", "I’ve placed your order.",
     "Great, your order is on its way", "Aapka order confirm ho gaya hai!", "Order place kar diya."],
)
def test_text_that_says_an_order_was_placed(text):
    assert says_placed(text)


@pytest.mark.parametrize(
    "text",
    ["Your order has not been placed yet.", "Once your order is placed, you can track it.",
     "Would you like to order dal?", "Is your order confirmed?", "In what order?",
     "I added it to your cart.", "What would you like to order?"],
)
def test_text_that_does_not_say_so(text):
    assert not says_placed(text)


# --- Swapping one dish for another ---

VADA = {"dish_id": "D1", "name": "Medu Vada (Regular)"}
KADAI = {"dish_id": "D2", "name": "Kadai Paneer (Combo)"}
BUTTER = {"dish_id": "D3", "name": "Paneer Butter Masala"}
DAL = {"dish_id": "D4", "name": "Dal Makhani"}


@pytest.mark.parametrize(
    "text, cart, old",
    [
        ("swap the paneer for something less spicy", [KADAI], "D2"),
        ("swap the paneer for something less spicy", [KADAI, DAL], "D2"),
        ("Replace kadai paneer with dal makhani", [KADAI, BUTTER], "D2"),
        ("change it to paneer butter masala", [DAL], "D4"),
        ("change to dal", [KADAI], "D2"),
        ("i want something spicy instead", [VADA], "D1"),
        ("dal instead of the vada", [VADA, KADAI], "D1"),
        ("swap the spicy one for dal", [KADAI], "D2"),
        ("paneer ki jagah dal makhani", [KADAI, VADA], "D2"),
        ("isko badal do, dal de do", [KADAI], "D2"),
        ("Can you replace the vadas?", [VADA, DAL], "D1"),
        # Not clear enough to remove anything, so code leaves the cart alone.
        ("swap the paneer for dal", [KADAI, BUTTER], None),
        ("swap it for dal", [KADAI, DAL], None),
        ("swap the biryani for dal", [KADAI], None),
        ("dal instead of biryani", [KADAI], None),
        ("also add dal instead", [KADAI], None),
        ("don't change the paneer, add dal", [KADAI], None),
        ("add dal makhani", [KADAI], None),
        ("make it two", [KADAI], None),
        ("swap the paneer", [], None),
    ],
)
def test_which_dish_a_swap_takes_out(text, cart, old):
    assert dish_to_replace(text, cart) == old


def names(reply):
    return [(i["dish_id"], i["quantity"]) for i in reply["preview"]["cart"]["items"]]


def test_swap_removes_the_old_dish_even_if_the_ai_forgets(new_chat, model):
    say = new_chat()
    model.script = [("add_to_cart", {"dish_id": "D0001", "quantity": 2}), ("preview_order", {})]
    say("two mysore masala dosa")
    model.script = [
        ("search_restaurants", {"max_spice": 1}),
        ("add_to_cart", {"dish_id": "D0003", "quantity": 2}),
        ("preview_order", {}),
    ]
    shown = say("swap the dosa for something less spicy")
    assert names(shown) == [("D0003", 2)]
    assert shown["tools"] == [
        "search_restaurants", "add_to_cart", "update_cart_item", "preview_order",
    ]
    assert shown["needs_yes"] and say.orders() == []


def test_swap_when_the_ai_removes_the_old_dish_itself(new_chat, model):
    for before in (True, False):  # it may remove the old dish first or last
        say = new_chat()
        model.script = [("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {})]
        say("mysore masala dosa")
        steps = [
            ("update_cart_item", {"dish_id": "D0001", "quantity": 0}),
            ("add_to_cart", {"dish_id": "D0003"}),
        ]
        model.script = (steps if before else steps[::-1]) + [("preview_order", {})]
        assert names(say("swap the dosa for upma")) == [("D0003", 1)]


def test_adding_a_dish_keeps_the_others(new_chat, model):
    say = new_chat()
    model.script = [("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {})]
    say("mysore masala dosa")
    model.script = [("add_to_cart", {"dish_id": "D0003"}), ("preview_order", {})]
    assert names(say("add upma too")) == [("D0001", 1), ("D0003", 1)]


def test_a_refused_swap_keeps_the_old_dish(new_chat, model):
    say = new_chat(allergens=["gluten"])
    model.script = [("add_to_cart", {"dish_id": "D0010"}), ("preview_order", {})]
    say("lemon rice")
    model.script = [("add_to_cart", {"dish_id": "D0002"}), ("preview_order", {})]  # not veg
    assert names(say("swap the rice for chettinad chicken")) == [("D0010", 1)]
