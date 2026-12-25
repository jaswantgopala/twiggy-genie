"""Order again: put the dishes of an old order back in the cart. The user still has to say yes."""
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cart import _empty, cart_out, lock_cart
from app.models import CartItem, Group, User
from app.orders import OrderOut, _find_order, list_orders
from app.rules import Diet, check_dish, check_restaurant
from app.search import DISHES, RESTAURANTS, ShopError
from app.shop_schemas import CartOut


class PastOrderOut(OrderOut):
    is_group: bool = Field(description="Friends' dishes are in it, so it can't be ordered again")


class AgainIn(BaseModel):
    replace: bool = Field(False, description="Empty the cart first, if there is something in it")


class AgainOut(BaseModel):
    cart: CartOut
    left_out: list[str] = Field(description="Dishes that no longer fit the user's diet or allergies")


def past_orders(db: Session, user: User) -> list[PastOrderOut]:
    shown = list_orders(db, user)
    ids = [order.id for order in shown]
    groups = set(db.scalars(select(Group.order_id).where(Group.order_id.in_(ids))))
    return [PastOrderOut(**order.model_dump(), is_group=order.id in groups) for order in shown]


def order_again(db: Session, user: User, order_id: str, replace: bool) -> AgainOut:
    order = _find_order(db, user, order_id)
    if db.scalar(select(Group.code).where(Group.order_id == order.id)):
        raise ShopError(
            "GROUP_ORDER",
            "This was a group order. Start a new one, so that everyone's allergies are checked.",
        )
    db.refresh(user, with_for_update=True)  # the profile may have changed since that order
    cart = lock_cart(db, user)
    if cart.items and not replace:
        raise ShopError("CART_NOT_EMPTY", "There is already something in your cart.")
    problems = check_restaurant(RESTAURANTS[order.restaurant_id], user.city)
    if problems:
        raise ShopError(problems[0].code, problems[0].message)

    fits, left_out = [], []
    for item in order.items:
        dish = DISHES[item["dish_id"]]
        if check_dish(dish, Diet(user.diet), frozenset(user.allergens)):
            left_out.append(dish.name)
        else:
            fits.append(CartItem(dish_id=dish.id, quantity=item["quantity"]))
    if not fits:
        raise ShopError("NOTHING_FITS", "Nothing in this order fits your diet and allergies now.")

    _empty(cart)
    db.flush()  # delete the old rows first, because the same dish may come back
    cart.restaurant_id = order.restaurant_id
    cart.items.extend(fits)
    cart.version += 1
    db.commit()
    return AgainOut(cart=cart_out(user, cart), left_out=left_out)
