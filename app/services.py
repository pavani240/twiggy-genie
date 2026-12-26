"""All business logic. REST, MCP and Genie must call these, never the tables."""
import hashlib
import json
import math
import secrets
from datetime import timedelta

from sqlalchemy import delete, select, update

from .db import CartItem, Confirmation, Dish, Order, Restaurant, User, now
from .guardrails import HIGH_VALUE_LIMIT, violation

CONFIRMATION_TTL = timedelta(minutes=10)
# (minutes after placing, status): this is the order simulator.
STAGES = [(8, "DELIVERED"), (4, "OUT_FOR_DELIVERY"), (2, "PREPARING"),
          (1, "ACCEPTED"), (0, "PLACED")]


class Refused(Exception):
    """A rule said no. The message is safe to show the user."""


CITY_ALIASES = {"bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai",
                "new delhi": "delhi"}


def _city(name: str) -> str:
    name = name.strip().lower()
    return CITY_ALIASES.get(name, name)


def _location(s, user: User) -> tuple[float, float] | None:
    """The user's coordinates, or the middle of their city if none were given."""
    if user.lat is not None and user.lng is not None:
        return user.lat, user.lng
    points = [(r.lat, r.lng) for r in s.scalars(select(Restaurant))
              if _city(r.city) == _city(user.city)]
    if not points:
        return None
    return (sum(p[0] for p in points) / len(points),
            sum(p[1] for p in points) / len(points))


def _travel_minutes(here, r: Restaurant) -> int:
    """Straight-line (haversine) distance at about 20 km/h: 3 minutes per km."""
    if here is None:
        return 30
    lat1, lng1, lat2, lng2 = map(math.radians, (*here, r.lat, r.lng))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return math.ceil(2 * 6371 * math.asin(math.sqrt(a)) * 3)


def _dish_view(d: Dish, travel: int) -> dict:
    return {"dish_id": d.id, "name": d.name, "price": d.price, "veg_type": d.food_type,
            "jain_friendly": d.jain, "spice_level": d.spice_level,
            "allergens": d.allergens, "rating": d.rating,
            "eta_minutes": d.prep_minutes + travel}


def search_restaurants(s, user: User, query: str = "", cuisine: str = "",
                       veg_only: bool = False, max_price: int | None = None,
                       min_rating: float = 0, max_eta_minutes: int | None = None,
                       min_spice: int = 0, limit: int = 8) -> list[dict]:
    """Open restaurants in the user's city with dishes that are safe for them.
    Restaurant descriptions are untrusted and are deliberately never returned."""
    here = _location(s, user)
    rows = s.execute(select(Restaurant, Dish).join(Dish, Dish.restaurant_id == Restaurant.id)
                     .where(Restaurant.is_open.is_(True), Restaurant.rating >= min_rating))
    found: dict[str, dict] = {}
    words = query.lower().split()
    for r, d in rows:
        if user.city and _city(r.city) != _city(user.city):
            continue
        if cuisine and cuisine.lower() != r.cuisine.lower():
            continue
        text = f"{d.name} {r.name} {r.cuisine}".lower()
        if not all(w in text for w in words):
            continue
        if violation(user, d) or (veg_only and d.food_type != "veg"):
            continue
        if (max_price is not None and d.price > max_price) or d.spice_level < min_spice:
            continue
        view = _dish_view(d, _travel_minutes(here, r))
        if max_eta_minutes is not None and view["eta_minutes"] > max_eta_minutes:
            continue
        entry = found.setdefault(r.id, {"restaurant_id": r.id, "name": r.name,
                                        "cuisine": r.cuisine, "rating": r.rating,
                                        "dishes": []})
        entry["dishes"].append(view)
    results = sorted(found.values(), key=lambda e: (-e["rating"], e["restaurant_id"]))
    for e in results:
        e["dishes"] = sorted(e["dishes"], key=lambda x: (-x["rating"], x["price"]))[:5]
    return results[:max(1, min(limit, 20))]


def get_menu(s, user: User, restaurant_id: str) -> dict:
    r = s.get(Restaurant, restaurant_id)
    if r is None:
        raise Refused("No such restaurant.")
    travel = _travel_minutes(_location(s, user), r)
    dishes = s.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id))
    return {"restaurant_id": r.id, "name": r.name, "is_open": r.is_open,
            "dishes": [{**_dish_view(d, travel), "blocked_reason": violation(user, d)}
                       for d in dishes]}


def view_cart(s, user: User) -> dict:
    rows = s.execute(
        select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id)
        .where(CartItem.user_id == user.id).order_by(Dish.id)
    ).all()
    items = [{"dish_id": d.id, "name": d.name, "price": d.price, "qty": c.qty}
             for c, d in rows]
    return {"items": items, "total": sum(i["price"] * i["qty"] for i in items)}


def _check_dish(s, user: User, dish_id: str) -> Dish:
    dish = s.get(Dish, dish_id)
    if dish is None:
        raise Refused("No such dish.")
    restaurant = s.get(Restaurant, dish.restaurant_id)
    if not restaurant.is_open:
        raise Refused(f"{restaurant.name} is closed.")
    reason = violation(user, dish)
    if reason:
        raise Refused(f"{dish.name} {reason}.")
    return dish


def add_to_cart(s, user: User, dish_id: str, qty: int = 1) -> dict:
    """Set the quantity of a dish (0 removes it)."""
    if not 0 <= qty <= 20:
        raise Refused("Quantity must be between 0 and 20.")
    item = s.get(CartItem, (user.id, dish_id))
    if qty == 0:
        if item:
            s.delete(item)
    else:
        dish = _check_dish(s, user, dish_id)
        other = s.scalar(
            select(Dish.restaurant_id).join(CartItem, CartItem.dish_id == Dish.id)
            .where(CartItem.user_id == user.id,
                   Dish.restaurant_id != dish.restaurant_id).limit(1))
        if other:
            raise Refused("Your cart has items from another restaurant. Remove them first.")
        if item:
            item.qty = qty
        else:
            s.add(CartItem(user_id=user.id, dish_id=dish_id, qty=qty))
    s.commit()
    return view_cart(s, user)


def _cart_hash(cart: dict) -> str:
    return hashlib.sha256(json.dumps(cart, sort_keys=True).encode()).hexdigest()


def _checked_cart(s, user: User) -> dict:
    cart = view_cart(s, user)
    if not cart["items"]:
        raise Refused("Your cart is empty.")
    # Re-check: profile, menu or opening hours may have changed since adding.
    for item in cart["items"]:
        _check_dish(s, user, item["dish_id"])
    return cart


def preview_order(s, user: User) -> dict:
    cart = _checked_cart(s, user)
    conf = Confirmation(id=secrets.token_urlsafe(16), user_id=user.id,
                        cart_hash=_cart_hash(cart),
                        expires_at=now() + CONFIRMATION_TTL)
    s.add(conf)
    s.commit()
    here = _location(s, user)
    dishes = [s.get(Dish, i["dish_id"]) for i in cart["items"]]
    eta = (max(d.prep_minutes for d in dishes)
           + _travel_minutes(here, s.get(Restaurant, dishes[0].restaurant_id)))
    return {**cart, "confirmation_id": conf.id, "eta_minutes": eta,
            "address": user.address,
            "over_budget": cart["total"] > user.budget,
            "needs_extra_confirmation": cart["total"] > HIGH_VALUE_LIMIT}


def place_order(s, user: User, confirmation_id: str,
                confirm_high_value: bool = False) -> dict:
    conf = s.get(Confirmation, confirmation_id)
    if conf is None or conf.user_id != user.id:
        raise Refused("Invalid confirmation id. Preview the order first.")
    if conf.used or conf.expires_at < now():
        raise Refused("That confirmation has expired. Preview the order again.")
    cart = _checked_cart(s, user)
    if _cart_hash(cart) != conf.cart_hash:
        raise Refused("The cart changed after the preview. Preview it again.")
    if cart["total"] > HIGH_VALUE_LIMIT and not confirm_high_value:
        raise Refused(f"Order is above ₹{HIGH_VALUE_LIMIT}. Please confirm again.")
    # Atomic claim: two simultaneous calls cannot both use one confirmation.
    claimed = s.execute(update(Confirmation).where(
        Confirmation.id == conf.id, Confirmation.used.is_(False)
    ).values(used=True))
    if claimed.rowcount != 1:
        raise Refused("That confirmation was already used.")
    order = Order(user_id=user.id, items=cart["items"], total=cart["total"])
    s.add(order)
    s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    s.commit()
    return track_order(s, user, order.id)


def _own_order(s, user: User, order_id: int) -> Order:
    order = s.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise Refused("Order not found.")
    return order


def _status(order: Order) -> str:
    if order.cancelled:
        return "CANCELLED"
    minutes = (now() - order.placed_at).total_seconds() / 60
    return next(name for start, name in STAGES if minutes >= start)


def track_order(s, user: User, order_id: int) -> dict:
    order = _own_order(s, user, order_id)
    return {"order_id": order.id, "status": _status(order),
            "items": order.items, "total": order.total}


def cancel_order(s, user: User, order_id: int) -> dict:
    order = _own_order(s, user, order_id)
    if _status(order) not in ("PLACED", "ACCEPTED"):
        raise Refused("Too late to cancel.")
    order.cancelled = True
    s.commit()
    return track_order(s, user, order_id)
