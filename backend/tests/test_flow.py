"""End-to-end workflow tests against an in-memory DynamoDB (tests/fakes/boto3).

Runs the real Lambda handlers: order placement, regional routing, scoring, stock reservation,
automatic partner dispatch, the delivery engine, customer confirmation, history, the HQ views and
the judge simulation. Time is moved forward with a fake clock instead of sleeping.
Cognito sign-up / sign-in happen in the browser against Cognito itself and are not covered here.

Run from backend/:  python -m pytest -q
"""
import datetime as _dt
import json
import os
import sys

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "fakes"))
sys.path.insert(1, os.path.join(HERE, "..", "src"))

import boto3  # noqa: E402  (the fake)

TABLE_KEYS = {"branches": ("branchId",), "inventory": ("branchId", "itemType"), "orders": ("orderId",),
              "partners": ("branchId", "partnerId"), "activity": ("branchId", "sk")}
for _t, _k in TABLE_KEYS.items():
    os.environ[f"{_t.upper()}_TABLE"] = _t
    boto3.SCHEMA[_t] = _k
os.environ["USER_POOL_ID"] = "pool"
os.environ["DEMO_KEY"] = "test-key-123"

import admin_handler, catalog, customer_handler, db, delivery, hq_handler, orders, regions, scoring, weather_handler  # noqa

CLOCK = [0.0]


class FakeDT(_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return _dt.datetime.now(tz) + _dt.timedelta(seconds=CLOCK[0])


for _m in (db, orders, hq_handler, regions, delivery, customer_handler, scoring):
    _m.datetime = FakeDT


def _grid():
    pts = [{**{k: c[k] for k in ("cityId", "name", "state", "region", "lat", "lon")},
            "tempC": 25 - (c["lat"] - 8) * 0.8, "minFeelsC": 22 - (c["lat"] - 8) * 0.9} for c in catalog.CITIES]
    db.put("branches", {"branchId": "_map", "points": pts, "observedAt": db.now_iso(), "retrievedAt": db.now_iso(), "source": "test"})
    return len(pts)


weather_handler.refresh_grid = _grid
weather_handler.fetch = lambda lat, lon: {"tempC": 10.0, "feelsLikeC": 8.0, "minFeelsC": 5.0, "minTempC": 6.0, "forecast": [],
                                          "observedAt": db.now_iso(), "retrievedAt": db.now_iso(), "source": "test"}
admin_handler.refresh_all = weather_handler.refresh_all


def call(module, route, body=None, groups=(), sub="u1", path=None, query=None, headers=None):
    ev = {"routeKey": route, "body": json.dumps(body or {}), "headers": headers or {}, "pathParameters": path or {},
          "queryStringParameters": query, "requestContext": {"authorizer": {"jwt": {"claims": {
              "sub": sub, "email": f"{sub}@example.com", "name": sub, "cognito:groups": "[" + " ".join(groups) + "]"}}}}}
    r = module.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def admin(route, body=None, query=None):
    return call(hq_handler, route, body, groups=("admin",), sub="hq", query=query)[1]


def place(sub, city, items=(("blanket", 3),), urgency="tonight", people=3):
    return call(customer_handler, "POST /orders", {
        "cityId": city, "lines": [{"itemType": i, "qty": q} for i, q in items], "urgency": urgency, "people": people,
        "customerName": f"Customer {sub}", "phone": "9876543210", "address": "Near the bus stand, gate 2", "consent": True},
        sub=sub)


def tick(seconds=2.0):
    CLOCK[0] += seconds
    return admin("POST /hq/simulate", {"action": "tick"})


def order(oid):
    return db.get("orders", orderId=oid)


@pytest.fixture(autouse=True)
def fresh():
    for t in boto3.TABLES.values():
        t.clear()
    CLOCK[0] = 0
    status, out = call(admin_handler, "POST /admin/setup", {}, headers={"x-demo-key": "test-key-123"})
    assert status == 200 and out["regions"] == ["north", "east", "west", "south"]


# ---------- setup ----------

def test_setup_creates_regions_fixed_partners_and_stock():
    parts = db.scan_all("partners")
    assert len(parts) == 12 and {p["branchId"] for p in parts} == {"north", "east", "west", "south"}
    inv = db.scan_all("inventory")
    assert {i["itemType"] for i in inv} == {"blanket", "warmclothes", "foodpack", "firstaid"}
    assert len(catalog.CITIES) == 54 and len({c["cityId"] for c in catalog.CITIES}) == 54
    assert all(c["region"] in catalog.REGION_IDS for c in catalog.CITIES)


def test_setup_never_deletes_real_orders():
    _, o = place("c1", "delhi")
    call(admin_handler, "POST /admin/setup", {"reset": True}, headers={"x-demo-key": "test-key-123"})
    assert order(o["orderId"]) is not None


def test_admin_endpoints_require_key_and_role():
    assert call(admin_handler, "POST /admin/setup", {}, headers={"x-demo-key": "nope"})[0] == 403
    assert call(hq_handler, "GET /hq/overview", sub="c1")[0] == 403  # customer token


# ---------- customer order flow ----------

def test_order_goes_to_city_region_scored_and_auto_assigned():
    s, o = place("c1", "srinagar")
    assert s == 201 and o["region"] == "North" and o["city"] == "Srinagar"
    stored = order(o["orderId"])
    assert stored["branchId"] == "north" and 0 <= stored["scoreAtIntake"] <= 100
    assert stored["status"] == "ASSIGNED"
    partner = db.get("partners", branchId="north", partnerId=stored["partnerId"])
    assert partner and partner["activeOrderId"] == o["orderId"] and not partner.get("simulated")
    s, o2 = place("c2", "chennai")
    assert order(o2["orderId"])["branchId"] == "south" and order(o2["orderId"])["partnerId"].startswith("south-")


def test_validation_rejects_bad_orders():
    assert call(customer_handler, "POST /orders", {"cityId": "atlantis"}, sub="c1")[0] == 400
    s, out = call(customer_handler, "POST /orders", {"cityId": "delhi", "lines": [{"itemType": "blanket", "qty": 2}],
                  "urgency": "tonight", "people": 2, "customerName": "A B", "phone": "123", "address": "Some long address",
                  "consent": True}, sub="c1")
    assert s == 400 and "mobile" in out["error"]


def test_regional_restriction_and_priority_queue():
    # fills the 3 north partners; trips of different length, so the Delhi one frees its partner first
    north = [place(f"n{i}", c, urgency="week")[1]["orderId"] for i, c in enumerate(("delhi", "agra", "dehradun"))]
    _, waiting_low = place("n3", "jaipur", urgency="week")
    _, waiting_high = place("n4", "leh", urgency="tonight")
    assert {order(x)["status"] for x in north} == {"ASSIGNED"}
    assert order(waiting_low["orderId"])["status"] == "ALLOCATED"   # stock reserved, no free partner
    assert order(waiting_high["orderId"])["status"] == "ALLOCATED"
    south_free = [p for p in db.query("partners", "branchId", "south") if not p.get("activeOrderId")]
    assert len(south_free) == 3                                      # South never picks up North orders
    # The first North partner to free up must take the highest-scoring waiting order (Leh, tonight),
    # not the older low-urgency Jaipur order.
    assert order(waiting_high["orderId"])["scoreAtIntake"] > order(waiting_low["orderId"])["scoreAtIntake"]
    for _ in range(120):
        tick(60)
        hi, lo = order(waiting_high["orderId"])["status"], order(waiting_low["orderId"])["status"]
        if hi != "ALLOCATED" or lo != "ALLOCATED":
            break
    assert hi in ("ASSIGNED", "ON_THE_WAY") and lo == "ALLOCATED"  # only one partner freed: it took the top order
    assert order(waiting_high["orderId"])["partnerId"].startswith("north-")


def test_delivery_lifecycle_waits_for_customer_confirmation_then_history():
    _, o = place("c1", "shimla")
    oid = o["orderId"]
    est = o["travelSeconds"]
    assert 250 < o["distanceKm"] < 450 and 5 * 3600 < est < 10 * 3600   # Delhi hub -> Shimla, estimated by road
    tick(2)
    assert order(oid)["status"] == "ON_THE_WAY" and order(oid)["etaSeconds"] == est
    tick(est - 60)
    assert order(oid)["status"] == "ON_THE_WAY"                          # not there before the estimated time
    tick(120)
    assert order(oid)["status"] == "DELIVERED"
    tick(3600)
    assert order(oid)["status"] == "DELIVERED"                           # real orders wait for the customer
    pid = order(oid)["partnerId"]
    freed = db.get("partners", branchId="north", partnerId=pid)
    assert not freed.get("activeOrderId") and freed["deliveries"] == 1                     # partner freed, counted

    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert [x["orderId"] for x in mine["current"]] == [oid] and mine["current"][0]["canAcknowledge"]
    assert call(customer_handler, "POST /orders/{id}/acknowledge", sub="intruder", path={"id": oid})[0] == 404
    assert call(customer_handler, "POST /orders/{id}/acknowledge", sub="c1", path={"id": oid})[0] == 200

    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert mine["current"] == [] and mine["history"][0]["orderId"] == oid
    h = mine["history"][0]
    assert h["status"] == "COMPLETED" and h["acknowledgedAt"] and h["city"] == "Shimla" and h["lines"]
    ov = admin("GET /hq/overview")
    north = next(r for r in ov["regions"] if r["branch"]["branchId"] == "north")
    assert oid not in [x["orderId"] for x in north["waiting"] + north["ongoing"]]            # gone from active
    assert oid in [x["orderId"] for x in admin("GET /hq/history")["orders"]]                 # kept in history
    assert any("confirmed receipt" in a["details"] for a in north["activity"])
    assert order(oid) is not None                                                            # never deleted


def test_customers_only_see_their_own_orders():
    place("alice", "delhi")
    _, bob = call(customer_handler, "GET /me/orders", sub="bob")
    assert bob["current"] == [] and bob["history"] == []


def test_stock_never_goes_negative():
    db.table("inventory").update_item(Key={"branchId": "east", "itemType": "firstaid"},
                                      UpdateExpression="SET availableQty = :v", ExpressionAttributeValues={":v": 5})
    _, a = place("e1", "kolkata", items=(("firstaid", 4),))
    _, b = place("e2", "patna", items=(("firstaid", 4),))
    inv = db.get("inventory", branchId="east", itemType="firstaid")
    assert inv["availableQty"] == 0 and inv["reservedQty"] == 5
    assert order(b["orderId"])["status"] == "PARTIAL"


# ---------- simulation ----------

def _snapshot_no_double_booking():
    for p in db.scan_all("partners"):
        active = [o for o in db.scan_all("orders") if o.get("partnerId") == p["partnerId"]
                  and o["status"] in ("ASSIGNED", "ON_THE_WAY")]
        assert len(active) <= 1


def test_simulation_runs_to_completion_by_priority_and_clears_cleanly():
    _, real = place("real1", "amritsar")
    before_stock = {(i["branchId"], i["itemType"]): i["availableQty"] for i in db.scan_all("inventory")}
    real_status = order(real["orderId"])["status"]

    admin("POST /hq/simulate", {"action": "start"})
    sims = [o for o in db.scan_all("orders") if o.get("simulated")]
    assert len(sims) == 20 and {o["branchId"] for o in sims} == {"north", "east", "west", "south"}
    assert len({o["customerName"] for o in sims}) == 20
    assert sum(1 for p in db.scan_all("partners") if p.get("simulated")) == 12
    assert all(o["cityId"] in catalog.CITY_BY_ID and catalog.CITY_BY_ID[o["cityId"]]["region"] == o["branchId"] for o in sims)

    stages, reassign_ok = {}, []
    prev = admin("GET /hq/overview")
    for _ in range(60):
        # expected order computed independently: band rank, then score, then oldest
        rank = {"High": 3, "Elevated": 2, "Normal": 1}
        waiting_before = {r["branch"]["branchId"]: [o["orderId"] for o in sorted(
            [o for o in r["waiting"] if o.get("simulated")],
            key=lambda o: (-rank[o["effectiveBand"]], -o["score"], o["createdAt"]))] for r in prev["regions"]}
        out = tick(2)
        _snapshot_no_double_booking()
        cur = admin("GET /hq/overview")
        for r in cur["regions"]:
            rid = r["branch"]["branchId"]
            new = [o["orderId"] for o in r["ongoing"] if o["orderId"] in waiting_before[rid]]
            if new:
                reassign_ok.append(set(new) == set(waiting_before[rid][:len(new)]))
            for o in r["waiting"] + r["ongoing"]:
                if o.get("simulated"):
                    stages.setdefault(o["orderId"], set()).add(o["status"])
                    if o.get("partnerId"):
                        assert o["partnerId"].startswith("sim-" + rid)   # sim orders -> own-region sim partners
        prev = cur
        if out["done"]:
            break
    assert out["done"] and out["completed"] == 20
    assert reassign_ok and all(reassign_ok)                                # next order is always top priority
    assert all({"ON_THE_WAY", "DELIVERED"} <= s for s in stages.values())  # visible stages
    assert order(real["orderId"])["partnerId"].startswith("north-")       # real order kept its real partner
    feed = " ".join(a["details"] for a in prev["feed"])
    assert "Priority score:" in feed and "available again" in feed

    admin("POST /hq/simulate", {"action": "clear"})
    assert not [o for o in db.scan_all("orders") if o.get("simulated")]
    assert not [p for p in db.scan_all("partners") if p.get("simulated")]
    assert not [a for a in db.scan_all("activity") if a["details"].startswith("[Sim]")]
    sim_names = {n for names in catalog.SIM_PARTNERS.values() for n in names}
    assert not [a for a in db.scan_all("activity") if any(n in a["details"] for n in sim_names)]
    after_stock = {(i["branchId"], i["itemType"]): i["availableQty"] for i in db.scan_all("inventory")}
    assert after_stock == before_stock                                   # stock restored exactly
    assert order(real["orderId"])["status"] in (real_status, "ON_THE_WAY", "DELIVERED")


def test_simulation_is_repeatable():
    admin("POST /hq/simulate", {"action": "start"})
    tick(2)
    admin("POST /hq/simulate", {"action": "start"})                       # restart replaces the old run
    assert sum(1 for o in db.scan_all("orders") if o.get("simulated")) == 20
    assert sum(1 for p in db.scan_all("partners") if p.get("simulated")) == 12


def test_travel_estimates():
    import travel
    near = travel.estimate("delhi", "north")                      # order inside the hub city
    far = travel.estimate("leh", "north")
    chennai = travel.estimate("chennai", "south")
    assert near["distanceKm"] == 10 and 20 * 60 < near["travelSeconds"] < 45 * 60
    assert far["travelSeconds"] > chennai["travelSeconds"] > near["travelSeconds"]
    assert 300 < chennai["distanceKm"] < 450
    assert travel.describe(3600 * 7 + 1800) == "7 h 30 min" and travel.describe(1500) == "25 min"


# ---------- cancellation ----------

def _stock(region, item="blanket"):
    i = db.get("inventory", branchId=region, itemType=item)
    return i["availableQty"], i.get("reservedQty", 0)


def test_customer_can_cancel_within_an_hour_even_on_the_way_and_partner_moves_on():
    before = _stock("north")
    north = [place(f"n{i}", c, urgency="week")[1]["orderId"] for i, c in enumerate(("shimla", "agra", "dehradun"))]
    _, waiting = place("n9", "jaipur", urgency="tonight")
    assert order(waiting["orderId"])["status"] == "ALLOCATED"        # all 3 partners busy
    tick(2)
    shimla = order(north[0])
    assert shimla["status"] == "ON_THE_WAY"
    _, mine = call(customer_handler, "GET /me/orders", sub="n0")
    assert mine["current"][0]["canCancel"] and mine["current"][0]["cancelUntil"]

    assert call(customer_handler, "POST /orders/{id}/cancel", sub="someone-else", path={"id": north[0]})[0] == 404
    tick(30 * 60)                                                     # 30 minutes after placing: still allowed
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="n0", path={"id": north[0]})
    assert s == 200 and out["status"] == "CANCELLED"
    got = order(north[0])
    assert got["status"] == "CANCELLED" and got["cancelledAt"]       # kept in the database
    freed = db.get("partners", branchId="north", partnerId=shimla["partnerId"])
    assert freed.get("activeOrderId") == waiting["orderId"]          # partner went straight to the waiting order
    assert not freed.get("deliveries")                               # a cancelled trip isn't counted as a delivery

    _, mine = call(customer_handler, "GET /me/orders", sub="n0")
    assert mine["current"] == [] and mine["history"][0]["status"] == "CANCELLED"
    assert north[0] in [o["orderId"] for o in admin("GET /hq/history")["orders"]]
    assert any("cancelled their order" in a["details"] for a in db.query("activity", "branchId", "north"))
    # stock: the cancelled order's items are back; only the other open orders hold stock now
    reserved_now = sum(l["allocated"] for oid in north[1:] + [waiting["orderId"]] for l in order(oid)["lines"]
                       if l["itemType"] == "blanket")
    assert _stock("north") == (before[0] - reserved_now, before[1] + reserved_now)


def test_cancel_refused_after_one_hour_and_after_delivery():
    _, late = place("c1", "leh")
    tick(61 * 60)
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="c1", path={"id": late["orderId"]})
    assert s == 400 and "within 60 minutes" in out["error"]
    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert not mine["current"][0]["canCancel"]

    _, near = place("c2", "delhi")                                    # ~30 min trip, delivered inside the hour
    tick(2); tick(40 * 60)
    assert order(near["orderId"])["status"] == "DELIVERED"
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="c2", path={"id": near["orderId"]})
    assert s == 400 and "already been delivered" in out["error"]
