"""POST /requests (new assistance request) and PATCH /requests/{id} (priority override)."""
import db
from db import BadRequest
from scoring import URGENCY, BAND_RANK, score_request

MAX_QTY = 500


def _text(data, field, max_len, required=False):
    value = data.get(field, "")
    if not isinstance(value, str):
        raise BadRequest(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise BadRequest(f"{field} is required")
    if len(value) > max_len:
        raise BadRequest(f"{field} must be at most {max_len} characters")
    return value


def create(event):
    data = db.body(event)
    zone = db.get("zones", _text(data, "zoneId", 40, required=True))
    if not zone:
        raise BadRequest("Unknown zone")
    item = db.get("inventory", _text(data, "itemType", 40, required=True))
    if not item:
        raise BadRequest("Unknown item type")
    qty = data.get("qty")
    if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= MAX_QTY:
        raise BadRequest(f"qty must be a whole number from 1 to {MAX_QTY}")
    urgency = data.get("urgency")
    if urgency not in URGENCY:
        raise BadRequest("urgency must be routine, soon or urgent")
    if data.get("consent") is not True:
        raise BadRequest("Consent is required to store this request")

    req = {
        "requestId": db.new_id("req"),
        "zoneId": zone["zoneId"],
        "itemType": item["itemType"],
        "qtyRequested": qty,
        "qtyAllocated": 0,
        "qtyDelivered": 0,
        "urgency": urgency,
        "description": _text(data, "description", 280, required=True),
        "requesterName": _text(data, "requesterName", 60) or "Anonymous",
        "createdAt": db.now_iso(),
        "cancelled": False,
    }
    scored = score_request(req, zone.get("weather"))
    req["scoreAtIntake"] = scored["score"]
    db.table("requests").put_item(Item=db.to_ddb(req))
    db.table("activity").put_item(Item=db.to_ddb(db.activity_item(
        "request_created", req["requestId"],
        f"{qty} x {item['itemType']} for {zone['name']} ({urgency})", actor="requester")))
    return 201, {**req, **scored}


def override(event):
    request_id = event["pathParameters"]["id"]
    data = db.body(event)
    band = data.get("band")
    if band is not None and band not in BAND_RANK:
        raise BadRequest("band must be Normal, Elevated, High or null")
    reason = _text(data, "reason", 140, required=band is not None)
    if not db.get("requests", request_id):
        return 404, {"error": "Request not found"}
    t = db.table("requests")
    if band is None:
        t.update_item(Key={"requestId": request_id}, UpdateExpression="REMOVE priorityOverride")
        details = "Priority override cleared"
    else:
        t.update_item(Key={"requestId": request_id},
                      UpdateExpression="SET priorityOverride = :o",
                      ExpressionAttributeValues={":o": {"band": band, "reason": reason, "at": db.now_iso()}})
        details = f"Priority set to {band}: {reason}"
    db.table("activity").put_item(Item=db.to_ddb(db.activity_item("priority_override", request_id, details)))
    return 200, {"requestId": request_id, "details": details}


handler = db.handle({"POST /requests": create, "PATCH /requests/{id}": override})
