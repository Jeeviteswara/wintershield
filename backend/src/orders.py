"""Order lifecycle shared by the customer, branch and partner handlers.

PENDING -> PARTIAL / ALLOCATED -> ASSIGNED -> ON_THE_WAY -> DELIVERED -> COMPLETED
(CANCELLED from any state before ON_THE_WAY)
"""
from datetime import datetime, timedelta, timezone

import db
from catalog import branch_label, region_of
from catalog import ITEM_LABELS
from scoring import parse_iso, score_order, risk_level

OPEN = ("PENDING", "PARTIAL", "ALLOCATED", "ASSIGNED", "ON_THE_WAY", "DELIVERED")
CLOSED = ("COMPLETED", "CANCELLED")
# A customer may cancel within CANCEL_WINDOW_MINUTES of placing the order, until it is delivered.
CANCELLABLE_BY_CUSTOMER = ("PENDING", "PARTIAL", "ALLOCATED", "ASSIGNED", "ON_THE_WAY")
CANCEL_WINDOW_MINUTES = 60

NAMES = {"#s": "status", "#v": "version", "#l": "lines", "#t": "timeline"}


def timeline_event(status, by, note=""):
    return {"status": status, "at": db.now_iso(), "by": by, "note": note}


def order_update(order, new_status, by, extra_set="", extra_values=None, allowed=None, note="", remove=""):
    """Transaction op that moves an order to new_status, guarded by version and allowed states."""
    allowed = allowed or (order["status"],)
    placeholders = {f":ok{i}": s for i, s in enumerate(allowed)}
    expr = ("SET #s = :new, #v = #v + :one, updatedAt = :now, #t = list_append(#t, :ev)" + extra_set
            + (f" REMOVE {remove}" if remove else ""))
    values = {":new": new_status, ":one": 1, ":now": db.now_iso(), ":ver": order["version"],
              ":ev": [timeline_event(new_status, by, note)], **placeholders, **(extra_values or {})}
    cond = f"#v = :ver AND #s IN ({', '.join(placeholders)})"
    return db.tx_update("orders", {"orderId": order["orderId"]}, expr, values, condition=cond, names=NAMES)


def release_reserved_ops(order):
    """Return reserved (allocated but not delivered) stock to available."""
    ops = []
    for line in order["lines"]:
        q = int(line.get("allocated", 0)) - int(line.get("delivered", 0))
        if q > 0:
            ops.append(db.tx_update(
                "inventory", {"branchId": order["branchId"], "itemType": line["itemType"]},
                "SET reservedQty = reservedQty - :q, availableQty = availableQty + :q, updatedAt = :now",
                {":q": q, ":now": db.now_iso()}, condition="reservedQty >= :q"))
    return ops


def deliver_stock_ops(order):
    ops = []
    for line in order["lines"]:
        q = int(line.get("allocated", 0)) - int(line.get("delivered", 0))
        if q > 0:
            ops.append(db.tx_update(
                "inventory", {"branchId": order["branchId"], "itemType": line["itemType"]},
                "SET reservedQty = reservedQty - :q, deliveredQty = deliveredQty + :q, updatedAt = :now",
                {":q": q, ":now": db.now_iso()}, condition="reservedQty >= :q"))
    return ops


def release_partner_op(order, delivered=True):
    """Free the order's partner; count a delivery only when it was actually delivered."""
    update = "SET deliveries = if_not_exists(deliveries, :zero) + :one REMOVE activeOrderId" if delivered \
        else "REMOVE activeOrderId"
    return db.tx_update("partners", {"branchId": order["branchId"], "partnerId": order["partnerId"]},
                        update, {":o": order["orderId"], ":zero": 0, ":one": 1}, condition="activeOrderId = :o")


def cancel_deadline(order):
    return parse_iso(order["createdAt"]) + timedelta(minutes=CANCEL_WINDOW_MINUTES)


def can_customer_cancel(order, now=None):
    now = now or datetime.now(timezone.utc)
    return order["status"] in CANCELLABLE_BY_CUSTOMER and now < cancel_deadline(order)


def claim_partner_op(branch_id, partner_id, order_id):
    return db.tx_update("partners", {"branchId": branch_id, "partnerId": partner_id},
                        "SET activeOrderId = :o", {":o": order_id, ":a": "available"},
                        condition="attribute_not_exists(activeOrderId) AND availability = :a")


def with_labels(lines):
    return [{**l, "label": ITEM_LABELS.get(l["itemType"], l["itemType"])} for l in lines]


def city_weather(grid, city_id):
    """Weather for one city from the shared map grid, shaped for scoring."""
    if not grid:
        return None
    for p in grid.get("points", []):
        if p.get("cityId") == city_id:
            return {"tempC": p.get("tempC"), "minFeelsC": p.get("minFeelsC"), "observedAt": grid.get("observedAt")}
    return None


def cities_public(grid, now=None, open_counts=None):
    out = []
    for p in (grid or {}).get("points", []):
        level, freshness = risk_level({"minFeelsC": p.get("minFeelsC"), "observedAt": grid.get("observedAt")}, now)
        out.append({**p, "risk": level, "weatherFreshness": freshness,
                    "openOrders": (open_counts or {}).get(p.get("cityId"), 0)})
    return out


def enrich_for_branch(orders, grid, now=None):
    now = now or datetime.now(timezone.utc)
    out = []
    for o in orders:
        scored = score_order(o, city_weather(grid, o.get("cityId")), now) if o["status"] in OPEN else {}
        out.append({**o, **scored, "lines": with_labels(o["lines"])})
    return out


def customer_view(o, region_names):
    return {
        "orderId": o["orderId"], "branchId": o["branchId"], "region": region_names.get(region_of(o["branchId"]), o["branchId"]),
        "branchName": branch_label(o["branchId"]),
        "city": o.get("cityName", ""),
        "status": o["status"], "lines": with_labels(o["lines"]), "urgency": o["urgency"],
        "createdAt": o["createdAt"], "updatedAt": o["updatedAt"], "timeline": o.get("timeline", []),
        "customerName": o.get("customerName"), "people": o.get("people"), "acknowledgedAt": o.get("acknowledgedAt"),
        "assignedAt": o.get("assignedAt"), "departedAt": o.get("departedAt"), "etaSeconds": o.get("etaSeconds"),
        "deliveredAt": o.get("deliveredAt"), "scoreAtIntake": o.get("scoreAtIntake"),
        "distanceKm": o.get("distanceKm"), "travelSeconds": o.get("travelSeconds"),
        "locality": o.get("localityName"), "localityState": o.get("localityState"),
        "localityTown": o.get("localityTown"),
        "partnerName": o.get("partnerName"), "address": o.get("address"), "note": o.get("note", ""),
        "canCancel": can_customer_cancel(o),
        "cancelUntil": cancel_deadline(o).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "canAcknowledge": o["status"] == "DELIVERED",
    }


def branch_public(b, now=None):
    level, freshness = risk_level(b.get("weather"), now)
    return {**b, "risk": level, "weatherFreshness": freshness}
