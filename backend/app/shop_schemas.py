"""Shapes of search, menu and cart data. The MCP tools will reuse these."""
from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas import AllergensIn

MAX_QUANTITY = 20

Rupees = Annotated[int, Field(gt=0, le=100_000)]
Minutes = Annotated[int, Field(gt=0, le=300)]


class SearchFilters(BaseModel):
    query: str = Field("", max_length=100, description="Dish, cuisine or restaurant name")
    cuisine: str | None = Field(None, max_length=50)
    veg_only: bool = False
    nonveg_only: bool = Field(False, description="Only meat and fish. The diet still applies")
    max_price: Rupees | None = None
    max_minutes: Minutes | None = Field(None, description="Longest delivery time")
    min_rating: float | None = Field(None, ge=0, le=5)
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    exclude_allergens: AllergensIn = []
    limit: int = Field(5, ge=1, le=20, description="Number of restaurants")
    all_sizes: bool = Field(False, description="Every size of each dish, for the web page")


class HiddenDish(BaseModel):
    name: str
    veg_type: str
    reasons: list[str] = Field(description='Such as "has peanut"')
    count: int = Field(description="Every size at every restaurant")


class ProblemOut(BaseModel):
    code: str
    message: str


class DishOut(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    delivery_minutes: int


class MenuDishOut(DishOut):
    allowed: bool
    problems: list[ProblemOut]


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str


class SearchResult(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class Suggestion(BaseModel):
    change: str
    value: int
    matching_dishes: int


class SearchOut(BaseModel):
    results: list[SearchResult]
    matching_dishes: int
    blocked_for_safety: int = Field(description="Matches hidden by diet or allergens")
    suggestions: list[Suggestion]


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[MenuDishOut]


class AddItem(BaseModel):
    dish_id: str = Field(max_length=10)
    quantity: int = Field(1, ge=1, le=MAX_QUANTITY)
    max_total: Rupees | None = Field(None, description="Limit the user stated for the order")
    max_minutes: Minutes | None = Field(None, description="Delivery time the user asked for")
    exclude_allergens: AllergensIn = []


class UpdateItem(BaseModel):
    quantity: int = Field(ge=0, le=MAX_QUANTITY, description="New quantity; 0 removes it")


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int


class CartOut(BaseModel):
    restaurant: RestaurantOut | None
    items: list[CartItemOut]
    total: int
    delivery_minutes: int | None
    max_total: int | None
    max_minutes: int | None
    exclude_allergens: list[str]
    needs_second_confirmation: bool
    limit_crossed: str | None = Field(description="Why a second yes is needed")
    problems: list[ProblemOut] = Field(description="Must be fixed before ordering")


class ErrorOut(BaseModel):
    code: str
    message: str
    alternatives: list[DishOut] = []