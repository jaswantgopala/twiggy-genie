"""Web addresses for search, menus and the cart."""
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import JSONResponse

from app import cart, search
from app.auth import CurrentUser
from app.db import Db
from app.search import ShopError
from app.shop_schemas import (
    AddItem,
    CartOut,
    ErrorOut,
    MenuOut,
    SearchFilters,
    SearchOut,
    UpdateItem,
)

router = APIRouter(prefix="/api")


@router.get("/restaurants/search")
def search_restaurants(filters: Annotated[SearchFilters, Query()], user: CurrentUser) -> SearchOut:
    return search.search(user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: CurrentUser) -> MenuOut:
    return search.get_menu(user, restaurant_id)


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


async def _shop_error(_: Request, error: ShopError) -> JSONResponse:
    status = 404 if error.code.endswith("_NOT_FOUND") else 409
    body = ErrorOut(code=error.code, message=error.message, alternatives=error.alternatives)
    return JSONResponse(body.model_dump(), status_code=status)


def add_shop(app: FastAPI) -> None:
    app.include_router(router)
    app.add_exception_handler(ShopError, _shop_error)