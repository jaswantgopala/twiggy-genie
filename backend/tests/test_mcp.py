"""Tests the MCP server with a real MCP client."""
import anyio
import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.mcp_server import make_mcp_app, mcp

TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "clear_cart",
    "view_cart", "preview_order", "place_order", "track_order", "cancel_order",
}


@pytest.fixture
def sessions(tmp_path):
    """A database file, so simultaneous calls get separate connections, as on Postgres."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    db.Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def new_token(client, sessions, monkeypatch):
    monkeypatch.setattr(db, "SessionLocal", sessions)

    def make(diet="veg", allergens=(), city="Bengaluru", budget=None):
        body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        return client.post("/api/eval/token", json=body).json()["token"]

    return make


def http_client(app, token):
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


def run(steps, *tokens, mode="auto"):
    """Connect one MCP client for each token, then run the steps with them."""

    async def main():
        app = make_mcp_app()
        async with mcp.session_manager.run():
            await connect(app, list(tokens), [])

    async def connect(app, left, clients):
        if not left:
            return await steps(*clients)
        async with http_client(app, left[0]) as http:
            transport = streamable_http_client("http://test/mcp", http_client=http)
            async with Client(transport, mode=mode) as client:
                await connect(app, left[1:], [*clients, client])

    anyio.run(main)


async def ok(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def refused(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return result.content[0].text


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_full_order(new_token, mode):
    async def steps(user):
        assert {tool.name for tool in (await user.list_tools()).tools} == TOOLS
        found = await ok(user, "search_restaurants", query="medu vada")
        assert found["matching_dishes"] > 0
        assert (await ok(user, "add_to_cart", dish_id="D0017"))["total"] == 286
        preview = await ok(user, "preview_order")
        placed = await ok(user, "place_order", confirmation_id=preview["confirmation_id"])
        assert placed["result"] == "PLACED"
        assert (await ok(user, "track_order"))["id"] == placed["order"]["id"]
        cancelled = await ok(user, "cancel_order", order_id=placed["order"]["id"])
        assert cancelled["status"] == "CANCELLED"

    run(steps, new_token(), mode=mode)


@pytest.mark.parametrize("header", [None, "Bearer wrong", "Basic abc"])
def test_a_valid_token_is_required(new_token, header):
    async def main():
        app = make_mcp_app()
        async with mcp.session_manager.run(), http_client(app, "") as http:
            headers = {"Accept": "application/json, text/event-stream"}
            if header:
                headers["Authorization"] = header
            else:
                del http.headers["Authorization"]
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            assert (await http.post("/mcp", json=body, headers=headers)).status_code == 401

    anyio.run(main)


def test_refusals_explain_why_and_offer_safe_dishes(new_token):
    async def steps(user):
        text = await refused(user, "add_to_cart", dish_id="D0010")
        assert "ALLERGEN_CONFLICT" in text
        assert '"alternatives":[{' in text
        assert "CONFIRMATION_NOT_FOUND" in await refused(
            user, "place_order", confirmation_id="yes"
        )
        assert "ORDER_NOT_FOUND" in await refused(user, "track_order")
        assert "quantity" in await refused(user, "add_to_cart", dish_id="D0017", quantity=-1)

    run(steps, new_token(allergens=["peanut"]))


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_simultaneous_users_never_mix(new_token, mode):
    async def steps(vegan, meat_eater):
        for _ in range(5):
            await ok(meat_eater, "clear_cart")
            results = {}

            async def call(name, client):
                results[name] = await client.call_tool("add_to_cart", {"dish_id": "D0002"})

            async with anyio.create_task_group() as group:
                group.start_soon(call, "veg", vegan)
                group.start_soon(call, "nonveg", meat_eater)
            assert results["veg"].is_error
            assert not results["nonveg"].is_error
        assert (await ok(vegan, "view_cart"))["items"] == []

    run(steps, new_token("veg"), new_token("nonveg"), mode=mode)