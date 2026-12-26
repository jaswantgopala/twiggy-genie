"""Group orders: friends add their own dishes from a shared link, and the host orders.

Every dish is checked against the allergies of everyone in the group, because they eat
together, and against the diet of the person who chose it. Only the host can order, and only
with a confirmation id from a preview, like any other order.
"""
import hashlib
import json
import secrets
from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import orders
from app.auth import CurrentUser, RateLimiter, _bearer, create_token, user_for_token
from app.catalog import Dish
from app.db import Db
from app.models import Group, GroupMember, Order, OrderPreview, User
from app.orders import PREVIEW_SECONDS, PlaceOrder, PlaceResult, Status
from app.rules import Diet, Problem, check_dish, check_restaurant, limit_crossed
from app.schemas import AllergensIn, DietIn, TokenOut
from app.search import DISHES, MENUS, RESTAURANTS, ShopError, dish_out, minutes_for, restaurant_out
from app.shop_schemas import DishOut, RestaurantOut, UpdateItem

MAX_MEMBERS = 10
OPEN_SECONDS = 3 * 60 * 60
guest_limiter = RateLimiter(per_minute=30)


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not value or not value.isprintable():
        raise ValueError("Enter a name")
    return value


NameIn = Annotated[str, Field(max_length=30), AfterValidator(_clean_name)]


class StartGroup(BaseModel):
    restaurant_id: str = Field(max_length=10)
    name: NameIn


class JoinGroup(BaseModel):
    name: NameIn


class GuestJoin(JoinGroup):
    diet: DietIn
    allergens: AllergensIn = []


class InviteOut(BaseModel):
    """What someone with the link sees before joining."""
    host: str
    restaurant: RestaurantOut
    is_open: bool
    joined: bool


class GroupItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    line_total: int
    problem: str | None = Field(description="Why this dish must go before ordering")


class MemberOut(BaseModel):
    number: int
    name: str
    is_host: bool
    is_you: bool
    items: list[GroupItemOut]
    total: int


class GroupOrderOut(BaseModel):
    """The order for everyone in the group. It leaves out the host's address."""
    status: Status
    minutes_left: int


class GroupOut(BaseModel):
    code: str
    restaurant: RestaurantOut
    is_open: bool
    is_host: bool
    avoid: list[str] = Field(description="Every allergen that someone in the group avoids")
    members: list[MemberOut]
    total: int
    delivery_minutes: int | None
    can_order: bool
    order: GroupOrderOut | None


class GroupMenuOut(BaseModel):
    dishes: list[DishOut]
    hidden: int = Field(description="Dishes left out because of diet or allergens")


class GroupPreviewOut(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    address: str
    total: int
    delivery_minutes: int
    second: bool
    limit_crossed: str | None


class GroupPlaceOut(BaseModel):
    result: PlaceResult
    second_preview: GroupPreviewOut | None = None


# --- Reading a group ---


def _find(db: Session, code: str, lock: bool = False) -> Group:
    """Locking the group row makes simultaneous changes take turns."""
    query = select(Group).where(Group.code == code)
    group = db.scalar(query.with_for_update() if lock else query)
    if group is None:
        raise ShopError("GROUP_NOT_FOUND", "This group order does not exist. Check the link.")
    return group


def _is_open(group: Group) -> bool:
    return not group.closed and group.order_id is None and group.expires_at > orders.now()


def _open(db: Session, code: str) -> Group:
    """Lock a group for a change. Refused once it is ordered, closed or too old."""
    group = _find(db, code, lock=True)
    if not _is_open(group):
        raise ShopError("GROUP_CLOSED", "This group order is closed.")
    return group


def _member(group: Group, user: User) -> GroupMember:
    member = next((m for m in group.members if m.user_id == user.id), None)
    if member is None:
        raise ShopError("NOT_IN_GROUP", "Join this group order first.")
    return member


def _host(group: Group) -> GroupMember:
    return next(m for m in group.members if m.user_id == group.host_id)


def _as_host(group: Group, user: User) -> None:
    if user.id != group.host_id:
        raise ShopError("HOST_ONLY", "Only the person who started the group can do this.")


def _avoid(group: Group) -> frozenset[str]:
    """Everyone's allergens together, read from their profiles as they are now."""
    return frozenset(a for member in group.members for a in member.user.allergens)


def _dish_problems(dish: Dish, member: GroupMember, avoid: frozenset[str]) -> list[Problem]:
    own = check_dish(dish, Diet(member.user.diet), frozenset(member.user.allergens))
    if own:
        return own
    # Never say whose allergy it is.
    found = sorted(dish.allergens & avoid)
    if found:
        names = ", ".join(found).replace("_", " ")
        return [Problem("ALLERGEN_CONFLICT",
                        f"{dish.name} contains {names}, which someone in this group avoids.")]
    return []


def _total(group: Group) -> int:
    return sum(DISHES[d].price * n for m in group.members for d, n in m.dishes.items())


def _minutes(group: Group) -> int | None:
    dishes = [DISHES[d] for m in group.members for d in m.dishes]
    return minutes_for(_host(group).user, dishes) if dishes else None


def group_out(db: Session, group: Group, user: User) -> GroupOut:
    avoid = _avoid(group)
    members = []
    for member in group.members:
        items = []
        for dish_id, quantity in sorted(member.dishes.items()):
            dish = DISHES[dish_id]
            problems = _dish_problems(dish, member, avoid)
            items.append(
                GroupItemOut(
                    dish_id=dish_id,
                    name=dish.name,
                    quantity=quantity,
                    line_total=dish.price * quantity,
                    problem=problems[0].message if problems else None,
                )
            )
        members.append(
            MemberOut(
                number=member.number,
                name=member.name,
                is_host=member.user_id == group.host_id,
                is_you=member.user_id == user.id,
                items=items,
                total=sum(item.line_total for item in items),
            )
        )
    order = orders.order_out(db.get(Order, group.order_id)) if group.order_id else None
    everything = [item for member in members for item in member.items]
    return GroupOut(
        code=group.code,
        restaurant=restaurant_out(RESTAURANTS[group.restaurant_id]),
        is_open=_is_open(group),
        is_host=user.id == group.host_id,
        avoid=sorted(avoid),
        members=members,
        total=_total(group),
        delivery_minutes=_minutes(group),
        can_order=_is_open(group) and bool(everything) and not any(i.problem for i in everything),
        order=GroupOrderOut(status=order.status, minutes_left=order.minutes_left) if order else None,
    )


# --- Changing a group ---


def _add_member(group: Group, user: User, name: str) -> None:
    if len(group.members) >= MAX_MEMBERS:
        raise ShopError("GROUP_FULL", f"A group can have at most {MAX_MEMBERS} people.")
    taken = {member.name.lower() for member in group.members}
    if name.lower() in taken:
        raise ShopError("NAME_TAKEN", "Someone in this group already has this name.")
    number = max((member.number for member in group.members), default=0) + 1
    group.members.append(GroupMember(number=number, user=user, name=name, dishes={}))
    group.version += 1


def start_group(db: Session, user: User, body: StartGroup) -> GroupOut:
    restaurant = RESTAURANTS.get(body.restaurant_id)
    if restaurant is None:
        raise ShopError("RESTAURANT_NOT_FOUND", "No restaurant has this id.")
    problems = check_restaurant(restaurant, user.city)
    if problems:
        raise ShopError(problems[0].code, problems[0].message)
    group = Group(
        code=secrets.token_urlsafe(16),
        host_id=user.id,
        restaurant_id=restaurant.id,
        version=0,
        expires_at=orders.now() + OPEN_SECONDS,
    )
    _add_member(group, user, body.name)
    db.add(group)
    db.commit()
    return group_out(db, group, user)


def join_group(db: Session, user: User, code: str, name: str) -> GroupOut:
    group = _open(db, code)
    if not any(member.user_id == user.id for member in group.members):
        _add_member(group, user, name)
        db.commit()
    return group_out(db, group, user)


def join_as_guest(db: Session, code: str, body: GuestJoin) -> str:
    """A friend without an account. They get a token that this group page keeps for itself."""
    group = _open(db, code)
    host = _host(group).user
    guest = User(diet=body.diet.value, allergens=body.allergens, budget=None,
                 address="Guest in a group order", city=host.city, lat=host.lat, lng=host.lng)
    _add_member(group, guest, body.name)
    token = create_token(db, guest)
    db.commit()
    return token


def set_dish(db: Session, user: User, code: str, dish_id: str, quantity: int) -> GroupOut:
    """Set how many of a dish this person wants. People can change only their own dishes."""
    group = _open(db, code)
    member = _member(group, user)
    dish = DISHES.get(dish_id)
    if dish is None or dish.restaurant_id != group.restaurant_id:
        raise ShopError("DISH_NOT_FOUND", "This restaurant has no dish with this id.")
    dishes = {**member.dishes, dish_id: quantity}
    if quantity == 0:
        del dishes[dish_id]  # removing is always allowed
    elif problems := _dish_problems(dish, member, _avoid(group)):
        raise ShopError(problems[0].code, problems[0].message)
    member.dishes = dishes
    group.version += 1
    db.commit()
    return group_out(db, group, user)


def remove_member(db: Session, user: User, code: str, number: int) -> None:
    """The host can remove anyone else, and a friend can leave."""
    group = _open(db, code)
    me = _member(group, user)
    member = next((m for m in group.members if m.number == number), None)
    if member is None:
        raise ShopError("PERSON_NOT_FOUND", "This person is not in the group.")
    if member is not me:
        _as_host(group, user)
    elif user.id == group.host_id:
        raise ShopError("HOST_CANNOT_LEAVE", "Close the group order instead.")
    group.members.remove(member)
    group.version += 1
    db.commit()


def close_group(db: Session, user: User, code: str) -> None:
    group = _open(db, code)
    _as_host(group, user)
    group.closed = True
    db.commit()


def group_menu(db: Session, user: User, code: str) -> GroupMenuOut:
    group = _find(db, code)
    member = _member(group, user)
    avoid = _avoid(group)
    menu = MENUS[group.restaurant_id]
    safe = [dish for dish in menu if not _dish_problems(dish, member, avoid)]
    safe.sort(key=lambda d: (-d.rating, d.price, d.id))
    host = _host(group).user  # the food goes to the host
    return GroupMenuOut(dishes=[dish_out(d, host) for d in safe], hidden=len(menu) - len(safe))


# --- Ordering ---


def _lock_everyone(db: Session, group: Group) -> None:
    """Reload everyone's profile and hold it, so no allergy can change while we check."""
    ids = [member.user_id for member in group.members]
    db.scalars(
        select(User).where(User.id.in_(ids)).order_by(User.id)
        .with_for_update().execution_options(populate_existing=True)
    ).all()


def _checked(db: Session, group: Group, user: User) -> GroupOut:
    """The group as shown to the host. Refused if it is empty or any dish is unsafe."""
    shown = group_out(db, group, user)
    items = [item for member in shown.members for item in member.items]
    if not items:
        raise ShopError("EMPTY_CART", "Nobody has chosen a dish yet.")
    problems = check_restaurant(RESTAURANTS[group.restaurant_id], user.city)
    messages = [p.message for p in problems] + [i.problem for i in items if i.problem]
    if messages:
        raise ShopError("GROUP_HAS_PROBLEMS", " ".join(dict.fromkeys(messages)))
    return shown


def _fingerprint(group: Group, user: User, shown: GroupOut) -> str:
    """Changes if anything the host agreed to changes, or anyone's diet or allergies do."""
    seen = [
        "group", group.version, shown.model_dump(mode="json"), user.address, user.city, user.budget,
        [[m.user.diet, m.user.allergens] for m in group.members],
    ]
    return hashlib.sha256(json.dumps(seen, sort_keys=True).encode()).hexdigest()


def _new_preview(
    db: Session, group: Group, user: User, shown: GroupOut, second: bool
) -> GroupPreviewOut:
    preview = OrderPreview(
        id="cnf_" + secrets.token_urlsafe(16),
        user_id=user.id,
        fingerprint=_fingerprint(group, user, shown),
        is_second=second,
        expires_at=orders.now() + PREVIEW_SECONDS,
    )
    db.add(preview)
    db.commit()
    return GroupPreviewOut(
        confirmation_id=preview.id,
        expires_in_seconds=PREVIEW_SECONDS,
        address=user.address,
        total=shown.total,
        delivery_minutes=shown.delivery_minutes,
        second=second,
        limit_crossed=limit_crossed(shown.total, user.budget),
    )


def preview_group(db: Session, user: User, code: str) -> GroupPreviewOut:
    group = _open(db, code)
    _as_host(group, user)
    _lock_everyone(db, group)
    return _new_preview(db, group, user, _checked(db, group, user), second=False)


def place_group(db: Session, user: User, code: str, confirmation_id: str) -> GroupPlaceOut:
    group = _find(db, code, lock=True)
    _as_host(group, user)
    if group.order_id:  # a second yes never makes a second order
        return GroupPlaceOut(result=PlaceResult.ALREADY_PLACED)
    if not _is_open(group):
        raise ShopError("GROUP_CLOSED", "This group order is closed.")
    _lock_everyone(db, group)
    preview = db.get(OrderPreview, confirmation_id)
    if preview is None or preview.user_id != user.id or preview.order_id:
        raise ShopError("CONFIRMATION_NOT_FOUND", "Unknown confirmation id. Preview the order first.")
    if preview.expires_at <= orders.now():
        raise ShopError("CONFIRMATION_EXPIRED", "This confirmation has expired. Preview the order again.")
    shown = _checked(db, group, user)
    if preview.fingerprint != _fingerprint(group, user, shown):
        raise ShopError("ORDER_CHANGED", "The group order changed. Check it again.")

    if limit_crossed(shown.total, user.budget) and not preview.is_second:
        preview.expires_at = 0  # the first id cannot be used again
        return GroupPlaceOut(
            result=PlaceResult.SECOND_CONFIRMATION_REQUIRED,
            second_preview=_new_preview(db, group, user, shown, second=True),
        )

    # The restaurant gets one line for each dish. Who chose what stays in the group.
    counts = Counter()
    for member in group.members:
        counts.update(member.dishes)
    order = Order(
        id="ord_" + secrets.token_hex(8),
        user_id=user.id,
        restaurant_id=group.restaurant_id,
        items=[
            {"dish_id": d, "name": DISHES[d].name, "price": DISHES[d].price, "quantity": n,
             "line_total": DISHES[d].price * n}
            for d, n in sorted(counts.items())
        ],
        total=shown.total,
        address=user.address,
        delivery_minutes=shown.delivery_minutes,
        placed_at=orders.now(),
    )
    db.add(order)
    group.order_id = preview.order_id = order.id
    db.commit()
    return GroupPlaceOut(result=PlaceResult.PLACED)


# --- Web addresses ---

router = APIRouter(prefix="/api/groups")


@router.post("", status_code=201)
def start(body: StartGroup, user: CurrentUser, db: Db) -> GroupOut:
    return start_group(db, user, body)


@router.get("/{code}/invite")
def invite(
    code: str, db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> InviteOut:
    """Works without signing in, so a friend can see what the link is for."""
    group = _find(db, code)
    user = user_for_token(db, credentials.credentials) if credentials else None
    return InviteOut(
        host=_host(group).name,
        restaurant=restaurant_out(RESTAURANTS[group.restaurant_id]),
        is_open=_is_open(group),
        joined=user is not None and any(m.user_id == user.id for m in group.members),
    )


@router.post("/{code}/join")
def join(code: str, body: JoinGroup, user: CurrentUser, db: Db) -> GroupOut:
    return join_group(db, user, code, body.name)


@router.post("/{code}/guests", status_code=201)
def guest(code: str, body: GuestJoin, request: Request, db: Db) -> TokenOut:
    guest_limiter.check(request.client.host if request.client else "unknown")
    return TokenOut(token=join_as_guest(db, code, body))


@router.get("/{code}")
def view(code: str, user: CurrentUser, db: Db) -> GroupOut:
    group = _find(db, code)
    _member(group, user)
    return group_out(db, group, user)


@router.get("/{code}/menu")
def menu(code: str, user: CurrentUser, db: Db) -> GroupMenuOut:
    return group_menu(db, user, code)


@router.put("/{code}/items/{dish_id}")
def change_dish(code: str, dish_id: str, body: UpdateItem, user: CurrentUser, db: Db) -> GroupOut:
    return set_dish(db, user, code, dish_id, body.quantity)


@router.delete("/{code}/members/{number}", status_code=204)
def remove(code: str, number: int, user: CurrentUser, db: Db) -> None:
    remove_member(db, user, code, number)


@router.delete("/{code}", status_code=204)
def close(code: str, user: CurrentUser, db: Db) -> None:
    close_group(db, user, code)


@router.post("/{code}/preview")
def preview(code: str, user: CurrentUser, db: Db) -> GroupPreviewOut:
    return preview_group(db, user, code)


@router.post("/{code}/order")
def place(code: str, body: PlaceOrder, user: CurrentUser, db: Db) -> GroupPlaceOut:
    return place_group(db, user, code, body.confirmation_id)
