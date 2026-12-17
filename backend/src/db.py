"""Shared DynamoDB and HTTP helpers for the Lambda handlers."""
import base64
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.types import TypeSerializer

_resource = boto3.resource("dynamodb")
client = _resource.meta.client
_ser = TypeSerializer()

TABLE_KEYS = {
    "zones": "zoneId",
    "requests": "requestId",
    "inventory": "itemType",
    "volunteers": "volunteerId",
    "tasks": "taskId",
    "activity": "eventId",
}


def table_name(name):
    return os.environ[f"{name.upper()}_TABLE"]


def table(name):
    return _resource.Table(table_name(name))


def scan_all(name):
    t, items, kwargs = table(name), [], {}
    while True:
        page = t.scan(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return [plain(i) for i in items]
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def get(name, key_value):
    item = table(name).get_item(Key={TABLE_KEYS[name]: key_value}).get("Item")
    return plain(item) if item else None


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def plain(obj):
    """Decimal -> int/float, recursively, for JSON and for the pure modules."""
    if isinstance(obj, list):
        return [plain(x) for x in obj]
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    return obj


def to_ddb(obj):
    """float -> Decimal so boto3 accepts it."""
    if isinstance(obj, list):
        return [to_ddb(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_ddb(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, float):
        return Decimal(str(obj))
    return obj


def typed(values):
    """Serialize a dict of plain values for the low-level transact API."""
    return {k: _ser.serialize(v) for k, v in to_ddb(values).items()}


def activity_item(action, target_id, details, actor="coordinator"):
    return {
        "eventId": new_id("evt"),
        "timestamp": now_iso(),
        "actorType": actor,
        "action": action,
        "targetId": target_id,
        "details": details,
    }


def tx_put(name, item, condition=None):
    put = {"TableName": table_name(name), "Item": typed(item)}
    if condition:
        put["ConditionExpression"] = condition
    return {"Put": put}


def tx_update(name, key_value, update, values=None, condition=None, names=None):
    u = {"TableName": table_name(name),
         "Key": typed({TABLE_KEYS[name]: key_value}),
         "UpdateExpression": update}
    if values:
        u["ExpressionAttributeValues"] = typed(values)
    if condition:
        u["ConditionExpression"] = condition
    if names:
        u["ExpressionAttributeNames"] = names
    return {"Update": u}


def transact(items):
    """Returns True on success, False if any condition failed (caller reports a conflict)."""
    try:
        client.transact_write_items(TransactItems=items)
        return True
    except client.exceptions.TransactionCanceledException:
        return False


# ---------- HTTP ----------

class BadRequest(Exception):
    pass


def body(event):
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise BadRequest("Body must be valid JSON")
    if not isinstance(data, dict):
        raise BadRequest("Body must be a JSON object")
    return data


def respond(status, payload):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(plain(payload), default=str),
    }


def handle(routes):
    """Small router: routes = {"POST /requests": fn(event) -> (status, payload)}."""
    def handler(event, _context):
        fn = routes.get(event.get("routeKey"))
        if not fn:
            return respond(404, {"error": "Route not found"})
        try:
            status, payload = fn(event)
            return respond(status, payload)
        except BadRequest as e:
            return respond(400, {"error": str(e)})
        except Exception as e:  # keep the demo readable; details go to CloudWatch
            print("ERROR", repr(e))
            return respond(500, {"error": "Something went wrong. Check CloudWatch logs."})
    return handler
