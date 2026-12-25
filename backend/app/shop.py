"""Web addresses for search, menus, the cart and orders."""
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app import again, cart, ideas, orders, search, spending
from app.again import AgainIn, AgainOut, PastOrderOut
from app.auth import CurrentUser
from app.db import Db
from app.ideas import IdeasOut
from app.orders import OrderOut, PlaceOrder, PlaceOut, PreviewOut
from app.search import ShopError
from app.shop_schemas import (
    AddItem,
    CartOut,
    ErrorOut,
    HiddenDish,
    MenuOut,
    SearchFilters,
    SearchOut,
    UpdateItem,
)
from app.spending import SpendingOut

router = APIRouter(prefix="/api")


@router.get("/restaurants/search")
def search_restaurants(filters: Annotated[SearchFilters, Query()], user: CurrentUser) -> SearchOut:
    return search.search(user, filters)


@router.get("/restaurants/hidden")
def hidden_dishes(
    filters: Annotated[SearchFilters, Query()], user: CurrentUser
) -> list[HiddenDish]:
    """The dishes that the same search hid for safety, with the reasons."""
    return search.hidden_dishes(user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: CurrentUser) -> MenuOut:
    return search.get_menu(user, restaurant_id)


@router.get("/ideas")
def get_ideas(user: CurrentUser, db: Db) -> IdeasOut:
    return ideas.get_ideas(db, user)


@router.get("/spending")
def get_spending(user: CurrentUser, db: Db) -> SpendingOut:
    return spending.get_spending(db, user)


@router.get("/cart")
def view_cart(user: CurrentUser, db: Db) -> CartOut:
    return cart.view_cart(db, user)


@router.post("/cart/items")
def add_to_cart(body: AddItem, user: CurrentUser, db: Db) -> CartOut:
    return cart.add_to_cart(db, user, body)


@router.put("/cart/items/{dish_id}")
def update_cart_item(dish_id: str, body: UpdateItem, user: CurrentUser, db: Db) -> CartOut:
    return cart.update_cart_item(db, user, dish_id, body.quantity)


@router.delete("/cart")
def clear_cart(user: CurrentUser, db: Db) -> CartOut:
    return cart.clear_cart(db, user)


@router.post("/orders/preview")
def preview_order(user: CurrentUser, db: Db) -> PreviewOut:
    return orders.preview_order(db, user)


@router.post("/orders")
def place_order(body: PlaceOrder, user: CurrentUser, db: Db) -> PlaceOut:
    return orders.place_order(db, user, body.confirmation_id)


@router.get("/orders")
def list_orders(user: CurrentUser, db: Db) -> list[PastOrderOut]:
    return again.past_orders(db, user)


@router.get("/orders/live")  # must stay above /orders/{order_id}
def live_orders(user: CurrentUser, db: Db) -> StreamingResponse:
    """Order updates as server-sent events, so the page does not have to keep asking."""
    db.close()  # this answer stays open for minutes and must not hold a database connection
    return StreamingResponse(
        orders.live_orders(user),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/orders/{order_id}")
def track_order(order_id: str, user: CurrentUser, db: Db) -> OrderOut:
    return orders.track_order(db, user, order_id)


@router.post("/orders/{order_id}/again")
def order_again(order_id: str, body: AgainIn, user: CurrentUser, db: Db) -> AgainOut:
    return again.order_again(db, user, order_id, body.replace)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, user: CurrentUser, db: Db) -> OrderOut:
    return orders.cancel_order(db, user, order_id)


async def _shop_error(_: Request, error: ShopError) -> JSONResponse:
    status = 404 if error.code.endswith("_NOT_FOUND") else 409
    body = ErrorOut(code=error.code, message=error.message, alternatives=error.alternatives)
    return JSONResponse(body.model_dump(), status_code=status)


def add_shop(app: FastAPI) -> None:
    app.include_router(router)
    app.add_exception_handler(ShopError, _shop_error)