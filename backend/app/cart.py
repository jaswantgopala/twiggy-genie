"""Cart changes. Every change rechecks the whole cart before it is saved."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog import Dish
from app.models import Cart, CartItem, User
from app.rules import (
    Diet,
    Problem,
    check_dish,
    check_request_limit,
    check_restaurant,
    limit_crossed,
    needs_second_confirmation,
)
from app.search import DISHES, MENUS, RESTAURANTS, ShopError, dish_out, minutes_for, restaurant_out
from app.shop_schemas import (
    MAX_QUANTITY,
    AddItem,
    CartItemOut,
    CartOut,
    DishOut,
    ProblemOut,
)


def lock_cart(db: Session, user: User) -> Cart:
    """Load the cart. Locking the user row makes simultaneous changes take turns."""
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    cart = db.get(Cart, user.id, populate_existing=True)
    if cart is None:
        cart = Cart(user_id=user.id, version=0, exclude_allergens=[])
        db.add(cart)
    return cart


def cart_dishes(cart: Cart) -> list[Dish]:
    return [DISHES[item.dish_id] for item in cart.items]


def cart_total(cart: Cart) -> int:
    return sum(DISHES[item.dish_id].price * item.quantity for item in cart.items)


def _allergens(user: User, cart: Cart) -> frozenset[str]:
    return frozenset(user.allergens) | frozenset(cart.exclude_allergens)


def cart_problems(user: User, cart: Cart) -> list[Problem]:
    """Everything that would make this cart unsafe or break the user's limits."""
    if not cart.items:
        return []
    problems = check_restaurant(RESTAURANTS[cart.restaurant_id], user.city)
    for dish in cart_dishes(cart):
        problems += check_dish(dish, Diet(user.diet), _allergens(user, cart))
    problems += check_request_limit(cart_total(cart), cart.max_total)
    minutes = minutes_for(user, cart_dishes(cart))
    if cart.max_minutes is not None and minutes > cart.max_minutes:
        problems.append(
            Problem(
                "TOO_SLOW", f"Delivery takes {minutes} minutes; you asked for {cart.max_minutes}."
            )
        )
    return problems


def _alternatives(user: User, cart: Cart, wanted: Dish, quantity: int) -> list[DishOut]:
    """Up to 3 dishes that are safe to add instead, most similar first."""
    others = [item for item in cart.items if item.dish_id != wanted.id]
    spent = sum(DISHES[item.dish_id].price * item.quantity for item in others)
    if others:
        candidates = MENUS[DISHES[others[0].dish_id].restaurant_id]
    elif check_restaurant(RESTAURANTS[wanted.restaurant_id], user.city):
        candidates = list(DISHES.values())
    else:
        candidates = MENUS[wanted.restaurant_id]
    in_cart = {item.dish_id for item in cart.items}

    def is_safe(dish: Dish) -> bool:
        return (
            dish.id != wanted.id
            and dish.id not in in_cart
            and not check_restaurant(RESTAURANTS[dish.restaurant_id], user.city)
            and not check_dish(dish, Diet(user.diet), _allergens(user, cart))
            and not check_request_limit(spent + dish.price * quantity, cart.max_total)
            and (cart.max_minutes is None or minutes_for(user, [dish]) <= cart.max_minutes)
        )

    wanted_words = set(wanted.name.lower().split())

    def difference(dish: Dish) -> tuple:
        shared = len(wanted_words & set(dish.name.lower().split()))
        return (
            -shared,
            abs(dish.spice_level - wanted.spice_level),
            abs(dish.price - wanted.price),
            dish.id,
        )

    picks: dict[str, Dish] = {}
    for dish in sorted(filter(is_safe, candidates), key=difference):
        picks.setdefault(dish.name, dish)
    return [dish_out(dish, user) for dish in list(picks.values())[:3]]


def _save(db: Session, user: User, cart: Cart, dish: Dish, quantity: int) -> CartOut:
    problems = cart_problems(user, cart)
    if problems:
        alternatives = _alternatives(user, cart, dish, quantity)
        db.rollback()
        raise ShopError(
            problems[0].code, " ".join(p.message for p in problems), alternatives
        )
    cart.version += 1
    db.commit()
    return cart_out(user, cart)


def _empty(cart: Cart) -> None:
    cart.items.clear()
    cart.restaurant_id = None
    cart.max_total = None
    cart.max_minutes = None
    cart.exclude_allergens = []


def add_to_cart(db: Session, user: User, body: AddItem) -> CartOut:
    dish = DISHES.get(body.dish_id)
    if dish is None:
        raise ShopError("DISH_NOT_FOUND", "No dish has this id.")
    cart = lock_cart(db, user)
    if cart.items and cart.restaurant_id != dish.restaurant_id:
        current = RESTAURANTS[cart.restaurant_id].name
        db.rollback()
        raise ShopError(
            "DIFFERENT_RESTAURANT",
            f"The cart has dishes from {current}. Clear it before ordering from another restaurant.",
        )

    cart.restaurant_id = dish.restaurant_id
    if body.max_total is not None:
        cart.max_total = body.max_total
    if body.max_minutes is not None:
        cart.max_minutes = body.max_minutes
    # Allergens can be added to the rules but never removed.
    cart.exclude_allergens = sorted({*cart.exclude_allergens, *body.exclude_allergens})

    item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if item is None:
        item = CartItem(dish_id=dish.id, quantity=0)
        cart.items.append(item)
    item.quantity += body.quantity
    if item.quantity > MAX_QUANTITY:
        db.rollback()
        raise ShopError("TOO_MANY", f"You can order at most {MAX_QUANTITY} of one dish.")
    return _save(db, user, cart, dish, body.quantity)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    cart = lock_cart(db, user)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if item is None:
        db.rollback()
        raise ShopError("NOT_IN_CART", "This dish is not in the cart.")
    if quantity == 0:
        # Removing is always allowed, even if other items still have problems.
        cart.items.remove(item)
        if not cart.items:
            _empty(cart)
        cart.version += 1
        db.commit()
        return cart_out(user, cart)
    item.quantity = quantity
    return _save(db, user, cart, DISHES[dish_id], quantity)


def clear_cart(db: Session, user: User) -> CartOut:
    cart = lock_cart(db, user)
    _empty(cart)
    cart.version += 1
    db.commit()
    return cart_out(user, cart)


def view_cart(db: Session, user: User) -> CartOut:
    cart = db.get(Cart, user.id) or Cart(user_id=user.id, exclude_allergens=[])
    return cart_out(user, cart)


def cart_out(user: User, cart: Cart) -> CartOut:
    total = cart_total(cart)
    return CartOut(
        restaurant=restaurant_out(RESTAURANTS[cart.restaurant_id]) if cart.items else None,
        items=[
            CartItemOut(
                dish_id=item.dish_id,
                name=DISHES[item.dish_id].name,
                price=DISHES[item.dish_id].price,
                quantity=item.quantity,
                line_total=DISHES[item.dish_id].price * item.quantity,
            )
            for item in cart.items
        ],
        total=total,
        delivery_minutes=minutes_for(user, cart_dishes(cart)) if cart.items else None,
        max_total=cart.max_total,
        max_minutes=cart.max_minutes,
        exclude_allergens=cart.exclude_allergens,
        needs_second_confirmation=needs_second_confirmation(total, user.budget),
        limit_crossed=limit_crossed(total, user.budget),
        problems=[ProblemOut(code=p.code, message=p.message) for p in cart_problems(user, cart)],
    )