"""Bootstrap API (header x-demo-key). Not exposed in the app UI.

POST /admin/setup  {"reset": false}  create the 4 regional branches, their fixed delivery partners and
                                     opening stock; remove legacy branches/items; fetch weather. Idempotent.
                   {"reset": true}   also restore opening stock (partners on a delivery are left alone).
                   Real orders and history are never deleted.
POST /admin/staff  {"email", "name"}  invite the main admin (Cognito group "admin")
"""
import hmac
import os

import boto3

import db
from catalog import GRID_ID, OPENING_STOCK, REAL_PARTNERS, REGION_IDS, REGIONS
from weather_handler import refresh_all

cognito = boto3.client("cognito-idp")


def _check_key(event):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    expected = os.environ.get("DEMO_KEY", "")
    return bool(expected) and hmac.compare_digest(headers.get("x-demo-key", ""), expected)


def _wipe(name, keep=lambda item: False):
    keys = db.KEYS[name]
    t = db.table(name)
    with t.batch_writer() as batch:
        for item in db.scan_all(name):
            if not keep(item):
                batch.delete_item(Key={k: item[k] for k in keys})


def setup(event):
    if not _check_key(event):
        return 403, {"error": "Wrong admin key"}
    reset = db.body(event).get("reset") is True
    now = db.now_iso()
    _wipe("branches", keep=lambda b: b["branchId"] in REGION_IDS or b["branchId"] == GRID_ID)
    existing = {b["branchId"] for b in db.branches(ProjectionExpression="branchId")}
    for r in REGIONS:
        if r["branchId"] not in existing:
            db.put("branches", {**r, "createdAt": now})
    # Partners: only the fixed ones (plus any running simulation's); legacy invited partners are removed.
    fixed = {f"{region}-p{i}" for region, names in REAL_PARTNERS.items() for i in range(1, len(names) + 1)}
    _wipe("partners", keep=lambda p: p["branchId"] in REGION_IDS and (p["partnerId"] in fixed or p.get("simulated")))
    for region, names in REAL_PARTNERS.items():
        for i, name in enumerate(names, 1):
            pid = f"{region}-p{i}"
            current = db.get("partners", branchId=region, partnerId=pid)
            if not current or (reset and not current.get("activeOrderId")):
                db.put("partners", {"branchId": region, "partnerId": pid, "name": name, "availability": "available",
                                    "createdAt": now})
    _wipe("inventory", keep=lambda i: i["branchId"] in REGION_IDS and i["itemType"] in OPENING_STOCK and not reset)
    have = {(i["branchId"], i["itemType"]) for i in db.scan_all("inventory")}
    with db.table("inventory").batch_writer() as batch:
        for r in REGIONS:
            for item, qty in OPENING_STOCK.items():
                if (r["branchId"], item) not in have:
                    batch.put_item(Item={"branchId": r["branchId"], "itemType": item, "availableQty": qty,
                                         "reservedQty": 0, "deliveredQty": 0, "updatedAt": now})
    for r in REGIONS:
        db.put("activity", db.activity_item(r["branchId"], "setup", r["branchId"],
                                            f"{r['name']} region ready (hub: {r['hub']}, {len(REAL_PARTNERS[r['branchId']])} delivery partners)",
                                            "admin"))
    return 200, {"regions": [r["branchId"] for r in REGIONS], "reset": reset, "weather": refresh_all()}


def staff(event):
    if not _check_key(event):
        return 403, {"error": "Wrong admin key"}
    data = db.body(event)
    email = db.text(data, "email", 120, required=True).lower()
    name = db.text(data, "name", 60, required=True)
    pool = os.environ["USER_POOL_ID"]
    try:
        cognito.admin_create_user(
            UserPoolId=pool, Username=email, DesiredDeliveryMediums=["EMAIL"],
            UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"},
                            {"Name": "name", "Value": name}])
        note = "Check that inbox for the temporary password. Sign in once to set a new one."
    except cognito.exceptions.UsernameExistsException:
        note = "Existing account made admin. Sign out and sign in again to see the change."
    cognito.admin_add_user_to_group(UserPoolId=pool, Username=email, GroupName="admin")
    return 201, {"email": email, "role": "admin", "note": note}


handler = db.handle({"POST /admin/setup": setup, "POST /admin/staff": staff})
