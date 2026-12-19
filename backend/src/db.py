"""Shared DynamoDB, auth and HTTP helpers for the Lambda handlers."""
import base64
import json
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

_resource = boto3.resource("dynamodb")
client = _resource.meta.client

KEYS = {
    "branches": ("branchId",),
    "inventory": ("branchId", "itemType"),
    "orders": ("orderId",),
    "partners": ("branchId", "partnerId"),
    "activity": ("branchId", "sk"),
}


def table_name(name):
    return os.environ[f"{name.upper()}_TABLE"]


def table(name):
    return _resource.Table(table_name(name))


def plain(obj):
    if isinstance(obj, list):
        return [plain(x) for x in obj]
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    return obj


def to_ddb(obj):
    if isinstance(obj, list):
        return [to_ddb(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_ddb(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, float):
        return Decimal(str(obj))
    return obj


def typed(values):
    # The client comes from the boto3 *resource*, which converts plain Python values to DynamoDB's
    # typed format by itself. Converting here as well would wrap every value twice ({"S": ..} -> M).
    return to_ddb(values)


def scan_all(name, **kwargs):
    t, items = table(name), []
    while True:
        page = t.scan(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return plain(items)
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def branches(**kwargs):
    """Branch cities only (skips internal items such as the temperature map)."""
    return [b for b in scan_all("branches", **kwargs) if not str(b["branchId"]).startswith("_")]


def tx_delete(name, key, condition=None):
    d = {"TableName": table_name(name), "Key": typed(key)}
    if condition:
        d["ConditionExpression"] = condition
    return {"Delete": d}


def query(name, key_name, key_value, index=None, newest_first=False, limit=None):
    kwargs = {"KeyConditionExpression": Key(key_name).eq(key_value), "ScanIndexForward": not newest_first}
    if index:
        kwargs["IndexName"] = index
    if limit:
        kwargs["Limit"] = limit
    t, items = table(name), []
    while True:
        page = t.query(**kwargs)
        items.extend(page.get("Items", []))
        if limit or "LastEvaluatedKey" not in page:
            return plain(items)
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def get(name, **key):
    item = table(name).get_item(Key=key).get("Item")
    return plain(item) if item else None


def put(name, item):
    table(name).put_item(Item=to_ddb(item))


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def activity_item(branch_id, action, target_id, details, actor_type, actor_id=""):
    ts = now_iso()
    return {"branchId": branch_id, "sk": f"{ts}#{uuid.uuid4().hex[:6]}", "timestamp": ts,
            "action": action, "targetId": target_id, "details": details,
            "actorType": actor_type, "actorId": actor_id}


def tx_put(name, item, condition=None):
    p = {"TableName": table_name(name), "Item": typed(item)}
    if condition:
        p["ConditionExpression"] = condition
    return {"Put": p}


def _used(placeholders, text):
    """DynamoDB rejects #names / :values that the expressions don't mention, so keep only used ones."""
    return {k: v for k, v in (placeholders or {}).items() if re.search(re.escape(k) + r"(?![A-Za-z0-9_])", text)}


def tx_update(name, key, update, values=None, condition=None, names=None):
    text = update + " " + (condition or "")
    u = {"TableName": table_name(name), "Key": typed(key), "UpdateExpression": update}
    values, names = _used(values, text), _used(names, text)
    if values:
        u["ExpressionAttributeValues"] = typed(values)
    if condition:
        u["ConditionExpression"] = condition
    if names:
        u["ExpressionAttributeNames"] = names
    return {"Update": u}


def transact(items):
    try:
        client.transact_write_items(TransactItems=items)
        return True
    except client.exceptions.TransactionCanceledException as e:
        print("transaction cancelled", e.response.get("CancellationReasons"))
        return False
    except client.exceptions.ProvisionedThroughputExceededException:
        return False


# ---------- auth (Cognito ID token, verified by the API Gateway JWT authorizer) ----------

class BadRequest(Exception):
    pass


class Forbidden(Exception):
    pass


def identity(event):
    claims = (event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}) or {}).get("claims", {})
    raw = claims.get("cognito:groups", "")
    groups = raw if isinstance(raw, list) else [g for g in str(raw).strip("[]").replace(",", " ").split() if g]
    role = ("admin" if "admin" in groups else "branch" if "branch" in groups
            else "partner" if "partner" in groups else "customer")
    return {"sub": claims.get("sub"), "email": claims.get("email", ""), "name": claims.get("name", ""),
            "role": role, "branchId": claims.get("custom:branchId")}


def require(event, role):
    me = identity(event)
    if not me["sub"]:
        raise Forbidden("Sign in required")
    if me["role"] != role:
        raise Forbidden(f"This action is for {role} accounts")
    if role in ("branch", "partner") and not me["branchId"]:
        raise Forbidden("Your account is not linked to a branch")
    return me


# ---------- HTTP ----------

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


def text(data, field, max_len, required=False, min_len=0):
    value = data.get(field, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise BadRequest(f"{field} must be text")
    value = value.strip()
    if required and len(value) < max(1, min_len):
        raise BadRequest(f"{field} is required" if not min_len else f"{field} must be at least {min_len} characters")
    if len(value) > max_len:
        raise BadRequest(f"{field} must be at most {max_len} characters")
    return value


def path_id(event):
    return (event.get("pathParameters") or {}).get("id", "")


def respond(status, payload):
    return {"statusCode": status, "headers": {"content-type": "application/json"},
            "body": json.dumps(plain(payload), default=str)}


def handle(routes):
    def handler(event, _context):
        fn = routes.get(event.get("routeKey"))
        if not fn:
            return respond(404, {"error": "Route not found"})
        try:
            status, payload = fn(event)
            return respond(status, payload)
        except BadRequest as e:
            return respond(400, {"error": str(e)})
        except Forbidden as e:
            return respond(403, {"error": str(e)})
        except Exception as e:
            import traceback
            print("ERROR", repr(e), traceback.format_exc())
            return respond(500, {"error": "Something went wrong. Please try again."})
    return handler
