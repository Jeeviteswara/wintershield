"""Customer API (signed-in customers only see their own orders).

GET  /me                       who am I (any role)
POST /orders                   place an order with the city's branch
GET  /me/orders                current orders + history
POST /orders/{id}/acknowledge  confirm the delivery arrived -> order moves to history
POST /orders/{id}/cancel       cancel before dispatch
"""
import re
from datetime import datetime, timezone

import db
import travel
import orders as O
from catalog import CITY_BY_ID, ITEM_TYPES, REGION_NAMES, branch_label, nearest_branch, region_for_state
from delivery import safe_advance
from dispatch import safe_auto_dispatch
from scoring import band_for
from weather_handler import get_grid
from db import BadRequest
from scoring import URGENCY, score_order

MAX_ACTIVE_ORDERS = 3
PHONE = re.compile(r"^[6-9]\d{9}$")


def me(event):
    who = db.identity(event)
    return 200, {**who, "regionName": REGION_NAMES.get(who["branchId"])}


def _locality(raw, branch_id):
    """The customer's own area from "Use my location": area name (e.g. Kolathur), town (e.g. Chennai), state and a
    position rounded to about 1 km. Optional. The region still comes from the chosen city and must match the state's."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise BadRequest("Invalid location")
    name, state, town = db.text(raw, "name", 60), db.text(raw, "state", 60), db.text(raw, "town", 60)
    lat, lon = raw.get("lat"), raw.get("lon")
    if not name or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)):
        raise BadRequest("Invalid location")
    if not (6 <= lat <= 38 and 68 <= lon <= 98):
        raise BadRequest("WinterShield only delivers within India")
    region = region_for_state(state)
    if region and region != branch_id:
        raise BadRequest("Your location and the chosen city are in different regions. Choose your city again.")
    return {"localityName": name, "localityTown": town if town and town != name else None, "localityState": state or None,
            "localityLat": round(float(lat), 2), "localityLon": round(float(lon), 2)}


def place(event):
    me_ = db.require(event, "customer")
    data = db.body(event)
    city = CITY_BY_ID.get(data.get("cityId"))
    if not city:
        raise BadRequest("Choose your city")
    region = city["region"]
    locality = _locality(data.get("locality"), region)
    # The order goes to the branch of this region that is closest to the customer (their area, or their city)
    dest = (locality["localityLat"], locality["localityLon"]) if locality else (city["lat"], city["lon"])
    branch = nearest_branch(region, *dest)
    branch_id = branch["branchId"]
    if not db.get("branches", branchId=branch_id):
        raise BadRequest("That branch is not set up yet. Please try again later.")

    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list) or not 1 <= len(raw_lines) <= len(ITEM_TYPES):
        raise BadRequest("Add at least one item")
    lines, seen = [], set()
    for l in raw_lines:
        item, qty = (l or {}).get("itemType"), (l or {}).get("qty")
        if item not in ITEM_TYPES or item in seen:
            raise BadRequest("Each item can be added once")
        if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= 50:
            raise BadRequest("Quantity must be a whole number from 1 to 50")
        seen.add(item)
        lines.append({"itemType": item, "qty": qty, "allocated": 0, "delivered": 0})

    urgency = data.get("urgency")
    if urgency not in URGENCY:
        raise BadRequest("Choose how soon you need it")
    phone = re.sub(r"[\s-]", "", str(data.get("phone", "")))
    if phone.startswith("+91"):
        phone = phone[3:]
    if not PHONE.match(phone):
        raise BadRequest("Enter a 10-digit Indian mobile number")
    address = db.text(data, "address", 200, required=True, min_len=8)
    customer_name = db.text(data, "customerName", 60, required=True, min_len=2)
    people = data.get("people", 1)
    if not isinstance(people, int) or isinstance(people, bool) or not 1 <= people <= 100:
        raise BadRequest("Number of people must be from 1 to 100")
    if data.get("consent") is not True:
        raise BadRequest("Please agree to share these details with the branch and delivery partner")

    mine = db.query("orders", "customerId", me_["sub"], index="byCustomer")
    if sum(1 for o in mine if o["status"] in O.OPEN) >= MAX_ACTIVE_ORDERS:
        raise BadRequest(f"You already have {MAX_ACTIVE_ORDERS} open orders. Please wait for one to finish.")

    now = db.now_iso()
    order = {
        "orderId": db.new_id("ord"), "customerId": me_["sub"],
        "customerName": customer_name, "customerEmail": me_["email"],
        "phone": phone, "address": address, "people": people, "note": db.text(data, "note", 280),
        "branchId": branch_id, "region": region, "branchName": branch["name"], "cityId": city["cityId"], "cityName": city["name"], "lines": lines, "urgency": urgency, "status": "PENDING", "version": 1,
        "createdAt": now, "updatedAt": now, "timeline": [O.timeline_event("PENDING", "customer", "Order placed")],
        # distanceKm, travelSeconds from the branch to the customer's area (or the chosen city)
        **travel.estimate(branch_id, *dest),
        **locality,
    }
    scored = score_order(order, O.city_weather(get_grid(), city["cityId"]))
    order["scoreAtIntake"] = scored["score"]
    ok = db.transact([
        db.tx_put("orders", order, condition="attribute_not_exists(orderId)"),
        db.tx_put("activity", db.activity_item(branch_id, "order_placed", order["orderId"],
                                               f"New customer order received: {customer_name}, {locality.get('localityName') or city['name']}, {people} people "
                                               f"({sum(l['qty'] for l in lines)} items). Priority score calculated: {scored['score']} ({band_for(scored['score'])})",
                                               "customer", me_["sub"])),
    ])
    if not ok:
        return 409, {"error": "Could not place the order. Please try again."}
    safe_auto_dispatch(branch_id)
    return 201, O.customer_view(order, REGION_NAMES)


def my_orders(event):
    me_ = db.require(event, "customer")
    mine = db.query("orders", "customerId", me_["sub"], index="byCustomer")
    active_regions = {o["branchId"] for o in mine if o["status"] in O.OPEN}
    for region in active_regions:  # move deliveries along before showing them
        safe_advance(region)
    if active_regions:
        mine = db.query("orders", "customerId", me_["sub"], index="byCustomer")
    mine.sort(key=lambda o: o["createdAt"], reverse=True)
    views = [O.customer_view(o, REGION_NAMES) for o in mine]
    return 200, {"current": [v for v in views if v["status"] in O.OPEN],
                 "history": [v for v in views if v["status"] in O.CLOSED],
                 "serverTime": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")}


def _own(event):
    me_ = db.require(event, "customer")
    order = db.get("orders", orderId=db.path_id(event))
    if not order or order["customerId"] != me_["sub"]:
        return me_, None
    return me_, order


def acknowledge(event):
    me_, order = _own(event)
    if not order:
        return 404, {"error": "Order not found"}
    if order["status"] != "DELIVERED":
        raise BadRequest("You can confirm only after the partner marks it delivered")
    ok = db.transact([
        O.order_update(order, "COMPLETED", "customer", ", acknowledgedAt = :now", note="Customer confirmed receipt"),
        db.tx_put("activity", db.activity_item(order["branchId"], "order_completed", order["orderId"],
                                               f"{order['customerName']} confirmed receipt; order completed", "customer", me_["sub"])),
    ])
    return (200, {"orderId": order["orderId"], "status": "COMPLETED"}) if ok else \
        (409, {"error": "The order just changed. Refresh and try again."})


def cancel(event):
    me_, order = _own(event)
    if not order:
        return 404, {"error": "Order not found"}
    if order["status"] not in O.CANCELLABLE_BY_CUSTOMER:
        raise BadRequest("This order can no longer be cancelled because it has already been delivered")
    if not O.can_customer_cancel(order):
        raise BadRequest(f"Orders can only be cancelled within {O.CANCEL_WINDOW_MINUTES} minutes of placing them")
    had_partner = order["status"] in ("ASSIGNED", "ON_THE_WAY") and order.get("partnerId")
    note = "Cancelled by customer" + (f"; {order.get('partnerName')} returns the items to the hub" if had_partner else "")
    ok = db.transact([
        O.order_update(order, "CANCELLED", "customer", ", cancelledAt = :now", note=note),
        *O.release_reserved_ops(order),  # reserved items go back into the hub's stock
        *([O.release_partner_op(order, delivered=False)] if had_partner else []),
        db.tx_put("activity", db.activity_item(order["branchId"], "order_cancelled", order["orderId"],
                                               f"{order['customerName']} cancelled their order in {order.get('cityName')}"
                                               + (f". {order.get('partnerName')} is available again" if had_partner else "")
                                               + "; items returned to stock", "customer", me_["sub"])),
    ])
    if not ok:
        return 409, {"error": "The order just changed. Refresh and try again."}
    if had_partner:
        safe_auto_dispatch(order["branchId"])  # the freed partner takes the next highest-priority order
    return 200, {"orderId": order["orderId"], "status": "CANCELLED"}


handler = db.handle({
    "GET /me": me, "POST /orders": place, "GET /me/orders": my_orders,
    "POST /orders/{id}/acknowledge": acknowledge, "POST /orders/{id}/cancel": cancel,
})
