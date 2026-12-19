"""Bootstrap API (header x-demo-key). Not exposed in the app UI.

POST /admin/setup  {"reset": false}  create the branches (several per region), each with 3 fixed delivery
                                     partners and its own opening stock; fetch weather. Idempotent.
                   {"reset": true}   also restore every branch's opening stock (busy partners are left alone).
                   Real orders and history are never deleted.
POST /admin/staff  {"email", "name"}  invite the main admin (Cognito group "admin")
"""
import hmac
import os

import boto3

import db
from catalog import BRANCH_BY_ID, BRANCHES, GRID_ID, OPENING_STOCK, REGION_IDS, REGION_NAMES, REGIONS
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
    # Branches table: the 18 branches, the 4 region records (kept for orders placed before branches) and the map.
    _wipe("branches", keep=lambda b: b["branchId"] in BRANCH_BY_ID or b["branchId"] in REGION_IDS or b["branchId"] == GRID_ID)
    for r in REGIONS:
        if not db.get("branches", branchId=r["branchId"]):
            db.put("branches", {**r, "createdAt": now})
    for b in BRANCHES:
        current = db.get("branches", branchId=b["branchId"]) or {}
        db.put("branches", {**{k: v for k, v in b.items() if k not in ("partners", "simPartners")},
                            "createdAt": current.get("createdAt", now)})
    # Partners: 3 fixed per branch (+ any running simulation's). Region-level partners from before branches
    # are kept so earlier orders can still be delivered; anything else is removed.
    fixed = {f"{b['branchId']}-p{i}" for b in BRANCHES for i in range(1, 4)}
    legacy = {f"{r}-p{i}" for r in REGION_IDS for i in range(1, 4)}
    _wipe("partners", keep=lambda p: p["partnerId"] in fixed or p["partnerId"] in legacy or p.get("simulated"))
    for b in BRANCHES:
        for i, name in enumerate(b["partners"], 1):
            pid = f"{b['branchId']}-p{i}"
            current = db.get("partners", branchId=b["branchId"], partnerId=pid)
            if not current or (reset and not current.get("activeOrderId")):
                db.put("partners", {"branchId": b["branchId"], "partnerId": pid, "name": name, "availability": "available",
                                    "createdAt": now})
    # Stock: each branch has its own. Region-level stock is kept for earlier orders.
    _wipe("inventory", keep=lambda i: i["itemType"] in OPENING_STOCK and (
        i["branchId"] in REGION_IDS or (i["branchId"] in BRANCH_BY_ID and not reset)))
    have = {(i["branchId"], i["itemType"]) for i in db.scan_all("inventory")}
    with db.table("inventory").batch_writer() as batch:
        for b in BRANCHES:
            for item, qty in OPENING_STOCK.items():
                if (b["branchId"], item) not in have:
                    batch.put_item(Item={"branchId": b["branchId"], "itemType": item, "availableQty": qty,
                                         "reservedQty": 0, "deliveredQty": 0, "updatedAt": now})
    for b in BRANCHES:
        db.put("activity", db.activity_item(b["branchId"], "setup", b["branchId"],
                                            f"{b['name']} branch ready ({REGION_NAMES[b['region']]} region, 3 delivery partners)",
                                            "admin"))
    return 200, {"regions": [r["branchId"] for r in REGIONS], "branches": len(BRANCHES), "reset": reset,
                 "weather": refresh_all()}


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
