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


def place(sub, city, items=(("blanket", 3),), urgency="tonight", people=3, locality=None):
    body = {"cityId": city, "lines": [{"itemType": i, "qty": q} for i, q in items], "urgency": urgency, "people": people,
            "customerName": f"Customer {sub}", "phone": "9876543210", "address": "Near the bus stand, gate 2", "consent": True}
    if locality:
        body["locality"] = locality
    return call(customer_handler, "POST /orders", body, sub=sub)


def area(name, lat, lon, state="Delhi", town="Delhi"):
    return {"name": name, "town": town, "state": state, "lat": lat, "lon": lon}


def branch_view(ov, branch_id):
    return next(b for r in ov["regions"] for b in r["branches"] if b["branch"]["branchId"] == branch_id)


def partners(branch_id):
    return db.query("partners", "branchId", branch_id)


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
    assert status == 200 and out["regions"] == ["north", "east", "west", "south"] and out["branches"] == len(catalog.BRANCHES)


# ---------- setup ----------

def test_setup_creates_branches_each_with_own_partners_and_stock():
    assert len(catalog.BRANCHES) == 42 and all(len(catalog.BRANCHES_IN[r]) >= 10 for r in catalog.REGION_IDS)
    parts = db.scan_all("partners")
    assert len(parts) == 3 * len(catalog.BRANCHES)
    assert all(len(partners(b["branchId"])) == 3 for b in catalog.BRANCHES)
    assert len({p["name"] for p in parts}) == len(parts)                       # every partner is a different person
    inv = db.scan_all("inventory")
    assert {(i["branchId"], i["itemType"]) for i in inv} == {(b["branchId"], t) for b in catalog.BRANCHES for t in catalog.ITEM_TYPES}
    import travel
    for b in catalog.BRANCHES:                                                 # a fixed spot inside its city, not the centre
        c = catalog.CITY_BY_ID[b["cityId"]]
        assert 1.5 < travel.straight_km(b["lat"], b["lon"], c["lat"], c["lon"]) < 6.5 and c["region"] == b["region"]
    assert len(catalog.CITIES) == 150 and len({c["cityId"] for c in catalog.CITIES}) == 150
    assert all(c["region"] in catalog.REGION_IDS for c in catalog.CITIES)


def test_setup_never_deletes_real_orders():
    _, o = place("c1", "delhi")
    call(admin_handler, "POST /admin/setup", {"reset": True}, headers={"x-demo-key": "test-key-123"})
    assert order(o["orderId"]) is not None


def test_admin_endpoints_require_key_and_role():
    assert call(admin_handler, "POST /admin/setup", {}, headers={"x-demo-key": "nope"})[0] == 403
    assert call(hq_handler, "GET /hq/overview", sub="c1")[0] == 403  # customer token


# ---------- customer order flow ----------

def test_order_goes_to_nearest_branch_in_region_scored_and_auto_assigned():
    s, o = place("c1", "srinagar")
    assert s == 201 and o["region"] == "North" and o["city"] == "Srinagar" and o["branchName"] == "Srinagar branch"
    stored = order(o["orderId"])
    assert stored["branchId"] == "north-srinagar" and stored["region"] == "north" and 0 <= stored["scoreAtIntake"] <= 100
    assert stored["status"] == "ASSIGNED"
    p = db.get("partners", branchId="north-srinagar", partnerId=stored["partnerId"])
    assert p and p["activeOrderId"] == o["orderId"] and not p.get("simulated")
    _, o2 = place("c2", "manali")                                              # no Manali branch: nearest is Shimla
    assert order(o2["orderId"])["branchId"] == "north-shimla"
    _, o3 = place("c3", "chennai", locality=area("Kolathur", 13.12, 80.21, "Tamil Nadu", "Chennai"))
    got = order(o3["orderId"])
    assert got["branchId"] == "south-chennai" and got["localityName"] == "Kolathur" and got["localityTown"] == "Chennai"
    assert got["distanceKm"] < 25 and got["travelSeconds"] < 90 * 60          # a short trip inside Chennai
    assert got["partnerId"].startswith("south-chennai-p")


def test_validation_rejects_bad_orders():
    assert call(customer_handler, "POST /orders", {"cityId": "atlantis"}, sub="c1")[0] == 400
    s, out = call(customer_handler, "POST /orders", {"cityId": "delhi", "lines": [{"itemType": "blanket", "qty": 2}],
                  "urgency": "tonight", "people": 2, "customerName": "A B", "phone": "123", "address": "Some long address",
                  "consent": True}, sub="c1")
    assert s == 400 and "mobile" in out["error"]


def test_each_branch_has_its_own_queue_and_dispatches_by_priority():
    # fill the Delhi branch's 3 partners with trips of different length; the central one frees up first
    busy = [place("d0", "delhi", urgency="week")[1]["orderId"],
            place("d1", "delhi", urgency="week", locality=area("Rohini", 28.74, 77.07))[1]["orderId"],
            place("d2", "delhi", urgency="week", locality=area("Dwarka", 28.59, 77.05))[1]["orderId"]]
    _, low = place("d3", "delhi", urgency="week", locality=area("Saket", 28.52, 77.21))
    _, high = place("d4", "delhi", urgency="tonight", locality=area("Narela", 28.85, 77.09))
    assert {order(x)["status"] for x in busy} == {"ASSIGNED"} and {order(x)["branchId"] for x in busy} == {"north-delhi"}
    assert order(low["orderId"])["status"] == order(high["orderId"])["status"] == "ALLOCATED"   # waiting in Delhi's queue
    for other in ("north-chandigarh", "north-jaipur", "south-chennai"):        # other branches never take Delhi's orders
        assert all(not p.get("activeOrderId") for p in partners(other))
    ov = admin("GET /hq/overview")
    assert [o["orderId"] for o in branch_view(ov, "north-delhi")["waiting"]][0] == high["orderId"]  # top of Delhi's stack
    assert order(high["orderId"])["scoreAtIntake"] > order(low["orderId"])["scoreAtIntake"]
    for _ in range(120):
        tick(60)
        hi, lo = order(high["orderId"])["status"], order(low["orderId"])["status"]
        if hi != "ALLOCATED" or lo != "ALLOCATED":
            break
    assert hi in ("ASSIGNED", "ON_THE_WAY") and lo == "ALLOCATED"             # the freed partner took the top order
    assert order(high["orderId"])["partnerId"].startswith("north-delhi-p")


def test_delivery_lifecycle_waits_for_customer_confirmation_then_history():
    _, o = place("c1", "manali")
    oid = o["orderId"]
    est = o["travelSeconds"]
    assert order(oid)["branchId"] == "north-shimla"
    assert 100 < o["distanceKm"] < 200 and 2.5 * 3600 < est < 6 * 3600        # Shimla branch -> Manali by road
    tick(2)
    assert order(oid)["status"] == "ON_THE_WAY" and order(oid)["etaSeconds"] == est
    tick(est - 60)
    assert order(oid)["status"] == "ON_THE_WAY"                               # not there before the estimated time
    tick(120)
    assert order(oid)["status"] == "DELIVERED"
    tick(3600)
    assert order(oid)["status"] == "DELIVERED"                                # real orders wait for the customer
    freed = db.get("partners", branchId="north-shimla", partnerId=order(oid)["partnerId"])
    assert not freed.get("activeOrderId") and freed["deliveries"] == 1        # partner freed, counted

    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert [x["orderId"] for x in mine["current"]] == [oid] and mine["current"][0]["canAcknowledge"]
    assert call(customer_handler, "POST /orders/{id}/acknowledge", sub="intruder", path={"id": oid})[0] == 404
    assert call(customer_handler, "POST /orders/{id}/acknowledge", sub="c1", path={"id": oid})[0] == 200

    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert mine["current"] == [] and mine["history"][0]["orderId"] == oid
    h = mine["history"][0]
    assert h["status"] == "COMPLETED" and h["acknowledgedAt"] and h["city"] == "Manali" and h["lines"]
    ov = admin("GET /hq/overview")
    b = branch_view(ov, "north-shimla")
    assert oid not in [x["orderId"] for x in b["waiting"] + b["ongoing"]]                 # gone from active
    assert any("confirmed receipt" in a["details"] for a in b["activity"])
    for q in ({}, {"region": "north"}, {"branch": "north-shimla"}):                        # kept in history
        assert oid in [x["orderId"] for x in admin("GET /hq/history", query=q)["orders"]]
    assert oid not in [x["orderId"] for x in admin("GET /hq/history", query={"branch": "north-delhi"})["orders"]]
    assert oid not in [x["orderId"] for x in admin("GET /hq/history", query={"region": "south"})["orders"]]
    assert order(oid) is not None                                                          # never deleted


def test_customers_only_see_their_own_orders():
    place("alice", "delhi")
    _, bob = call(customer_handler, "GET /me/orders", sub="bob")
    assert bob["current"] == [] and bob["history"] == []


def test_each_branch_has_its_own_stock_which_never_goes_negative():
    db.table("inventory").update_item(Key={"branchId": "east-kolkata", "itemType": "firstaid"},
                                      UpdateExpression="SET availableQty = :v", ExpressionAttributeValues={":v": 5})
    _, a = place("e1", "kolkata", items=(("firstaid", 4),))
    _, b = place("e2", "kolkata", items=(("firstaid", 4),))
    inv = db.get("inventory", branchId="east-kolkata", itemType="firstaid")
    assert inv["availableQty"] == 0 and inv["reservedQty"] == 5
    assert order(b["orderId"])["status"] == "PARTIAL"
    _, c = place("e3", "patna", items=(("firstaid", 4),))                     # Patna's own stock is untouched
    assert order(c["orderId"])["status"] == "ASSIGNED"
    assert db.get("inventory", branchId="east-patna", itemType="firstaid")["reservedQty"] == 4


def test_orders_from_before_branches_still_finish_and_show_in_history():
    legacy = {"orderId": "ord-legacy1", "customerId": "old", "customerName": "Old Customer", "customerEmail": "",
              "phone": "9876543210", "address": "Old address", "people": 1, "note": "", "branchId": "north",
              "cityId": "delhi", "cityName": "Delhi", "urgency": "soon", "status": "DELIVERED", "version": 3,
              "lines": [{"itemType": "blanket", "qty": 1, "allocated": 1, "delivered": 1}], "partnerName": "Rajesh Kumar",
              "createdAt": db.now_iso(), "updatedAt": db.now_iso(), "deliveredAt": db.now_iso(), "timeline": []}
    db.put("orders", legacy)
    _, mine = call(customer_handler, "GET /me/orders", sub="old")
    assert mine["current"][0]["region"] == "North" and mine["current"][0]["branchName"] == "North region"
    assert call(customer_handler, "POST /orders/{id}/acknowledge", sub="old", path={"id": "ord-legacy1"})[0] == 200
    rows = admin("GET /hq/history", query={"region": "north"})["orders"]
    assert any(r["orderId"] == "ord-legacy1" and r["region"] == "North" for r in rows)


# ---------- simulation ----------

def _no_double_booking():
    for p in db.scan_all("partners"):
        active = [o for o in db.scan_all("orders") if o.get("partnerId") == p["partnerId"]
                  and o["status"] in ("ASSIGNED", "ON_THE_WAY")]
        assert len(active) <= 1


def test_simulation_sends_orders_to_nearest_branches_and_runs_by_priority_then_clears():
    _, real = place("real1", "amritsar")
    before_stock = {(i["branchId"], i["itemType"]): i["availableQty"] for i in db.scan_all("inventory")}
    real_status = order(real["orderId"])["status"]

    admin("POST /hq/simulate", {"action": "start"})
    sims = [o for o in db.scan_all("orders") if o.get("simulated")]
    assert len(sims) == 20 and len({o["customerName"] for o in sims}) == 20
    for r in catalog.REGION_IDS:
        assert sum(1 for o in sims if o["region"] == r) == 5
    for o in sims:                                                             # each goes to its city's nearest branch
        c = catalog.CITY_BY_ID[o["cityId"]]
        assert o["branchId"] == catalog.nearest_branch(c["region"], c["lat"], c["lon"])["branchId"]
    used = {o["branchId"] for o in sims}
    sim_partners = [p for p in db.scan_all("partners") if p.get("simulated")]
    assert len(sim_partners) == 3 * len(used) and {p["branchId"] for p in sim_partners} == used

    stages, reassign_ok = {}, []
    rank = {"High": 3, "Elevated": 2, "Normal": 1}
    prev = admin("GET /hq/overview")
    for _ in range(60):
        waiting_before = {b["branch"]["branchId"]: [o["orderId"] for o in sorted(
            [o for o in b["waiting"] if o.get("simulated")],
            key=lambda o: (-rank[o["effectiveBand"]], -o["score"], o["createdAt"]))] for r in prev["regions"] for b in r["branches"]}
        out = tick(2)
        _no_double_booking()
        cur = admin("GET /hq/overview")
        for r in cur["regions"]:
            for b in r["branches"]:
                bid = b["branch"]["branchId"]
                new = [o["orderId"] for o in b["ongoing"] if o["orderId"] in waiting_before.get(bid, [])]
                if new:
                    reassign_ok.append(set(new) == set(waiting_before[bid][:len(new)]))
                for o in b["waiting"] + b["ongoing"]:
                    if o.get("simulated"):
                        stages.setdefault(o["orderId"], set()).add(o["status"])
                        if o.get("partnerId"):
                            assert o["partnerId"].startswith(f"sim-{bid}-p")   # only that branch's SIM partners
        prev = cur
        if out["done"]:
            break
    assert out["done"] and out["completed"] == 20
    assert prev["simulation"]["completed"] == 20
    assert all({"ON_THE_WAY", "DELIVERED"} <= s for s in stages.values())     # visible stages
    assert all(reassign_ok)                                                    # a freed partner always takes the top order
    real_branch = order(real["orderId"])["branchId"]
    assert order(real["orderId"])["partnerId"].startswith(f"{real_branch}-p")   # real order kept its real partner
    log = " ".join(a["details"] for a in db.scan_all("activity"))
    assert "Priority score:" in log and "available again" in log and prev["feed"]

    admin("POST /hq/simulate", {"action": "clear"})
    assert not [o for o in db.scan_all("orders") if o.get("simulated")]
    assert not [p for p in db.scan_all("partners") if p.get("simulated")]
    assert not [a for a in db.scan_all("activity") if a["details"].startswith("[Sim]")]
    sim_names = {n for b in catalog.BRANCHES for n in b["simPartners"]}
    assert not [a for a in db.scan_all("activity") if any(n in a["details"] for n in sim_names)]
    after_stock = {(i["branchId"], i["itemType"]): i["availableQty"] for i in db.scan_all("inventory")}
    assert after_stock == before_stock                                         # stock restored exactly
    assert order(real["orderId"])["status"] in (real_status, "ON_THE_WAY", "DELIVERED")


def test_simulation_is_repeatable():
    admin("POST /hq/simulate", {"action": "start"})
    tick(2)
    admin("POST /hq/simulate", {"action": "start"})                            # restart replaces the old run
    sims = [o for o in db.scan_all("orders") if o.get("simulated")]
    assert len(sims) == 20
    assert sum(1 for p in db.scan_all("partners") if p.get("simulated")) == 3 * len({o["branchId"] for o in sims})


def test_travel_estimates():
    import travel
    local = travel.estimate("north-delhi", 28.61, 77.21)                       # inside the branch's own city
    mid = travel.estimate("north-chandigarh", 31.10, 77.17)                     # Chandigarh -> Shimla
    far = travel.estimate("north-srinagar", 34.16, 77.58)                       # Srinagar -> Leh
    assert local["distanceKm"] < 8 and 20 * 60 < local["travelSeconds"] < 45 * 60
    assert far["travelSeconds"] > mid["travelSeconds"] > local["travelSeconds"]
    assert travel.describe(3600 * 7 + 1800) == "7 h 30 min" and travel.describe(1500) == "25 min"


# ---------- cancellation ----------

def _stock(branch_id, item="blanket"):
    i = db.get("inventory", branchId=branch_id, itemType=item)
    return i["availableQty"], i.get("reservedQty", 0)


def test_customer_can_cancel_within_an_hour_even_on_the_way_and_partner_moves_on():
    before = _stock("north-chandigarh")
    busy = [place(f"n{i}", c, urgency="week")[1]["orderId"] for i, c in enumerate(("patiala", "ludhiana", "ambala"))]
    _, waiting = place("n9", "chandigarh", urgency="tonight")
    assert {order(x)["branchId"] for x in busy + [waiting["orderId"]]} == {"north-chandigarh"}
    assert order(waiting["orderId"])["status"] == "ALLOCATED"                 # all 3 Chandigarh partners busy
    tick(2)
    first = order(busy[0])
    assert first["status"] == "ON_THE_WAY"
    _, mine = call(customer_handler, "GET /me/orders", sub="n0")
    assert mine["current"][0]["canCancel"] and mine["current"][0]["cancelUntil"]

    assert call(customer_handler, "POST /orders/{id}/cancel", sub="someone-else", path={"id": busy[0]})[0] == 404
    tick(30 * 60)                                                              # 30 minutes after placing: still allowed
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="n0", path={"id": busy[0]})
    assert s == 200 and out["status"] == "CANCELLED"
    got = order(busy[0])
    assert got["status"] == "CANCELLED" and got["cancelledAt"]                # kept in the database
    freed = db.get("partners", branchId="north-chandigarh", partnerId=first["partnerId"])
    assert freed.get("activeOrderId") == waiting["orderId"]                   # partner went straight to the waiting order
    assert not freed.get("deliveries")                                        # a cancelled trip isn't a delivery

    _, mine = call(customer_handler, "GET /me/orders", sub="n0")
    assert mine["current"] == [] and mine["history"][0]["status"] == "CANCELLED"
    assert busy[0] in [o["orderId"] for o in admin("GET /hq/history")["orders"]]
    assert any("cancelled their order" in a["details"] for a in db.query("activity", "branchId", "north-chandigarh"))
    reserved_now = sum(l["allocated"] for oid in busy[1:] + [waiting["orderId"]] for l in order(oid)["lines"]
                       if l["itemType"] == "blanket")
    assert _stock("north-chandigarh") == (before[0] - reserved_now, before[1] + reserved_now)


def test_cancel_refused_after_one_hour_and_after_delivery():
    _, late = place("c1", "leh")
    tick(61 * 60)
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="c1", path={"id": late["orderId"]})
    assert s == 400 and "within 60 minutes" in out["error"]
    _, mine = call(customer_handler, "GET /me/orders", sub="c1")
    assert not mine["current"][0]["canCancel"]

    _, near = place("c2", "delhi")                                             # ~30 min trip, delivered inside the hour
    tick(2); tick(40 * 60)
    assert order(near["orderId"])["status"] == "DELIVERED"
    s, out = call(customer_handler, "POST /orders/{id}/cancel", sub="c2", path={"id": near["orderId"]})
    assert s == 400 and "already been delivered" in out["error"]


# ---------- "Use my location": the customer's own area ----------

def test_order_keeps_customers_own_area_and_uses_its_nearest_branch():
    # Coimbatore isn't one of the 54 cities; the app sends a South city plus the real place
    s, o = place("k1", "madurai", locality=area("Coimbatore", 11.0168, 76.9558, "Tamil Nadu", "Coimbatore"))
    assert s == 201 and o["locality"] == "Coimbatore" and o["localityState"] == "Tamil Nadu" and o["region"] == "South"
    stored = order(o["orderId"])
    assert stored["localityLat"] == 11.02 and stored["localityLon"] == 76.96 and not stored.get("localityTown")
    import travel
    near = catalog.nearest_branch("south", 11.02, 76.96)["branchId"]
    assert stored["branchId"] == near                                          # nearest branch to the customer, not to Madurai
    assert stored["distanceKm"] == travel.estimate(near, 11.02, 76.96)["distanceKm"]
    b = branch_view(admin("GET /hq/overview"), near)
    assert any(x.get("localityName") == "Coimbatore" for x in b["waiting"] + b["ongoing"])
    assert any("Coimbatore" in a["details"] for a in b["activity"])           # the log names the real place


def test_location_must_match_the_region_and_be_in_india():
    s, out = place("k2", "delhi", locality=area("Panaji", 15.49, 73.83, "Goa", "Panaji"))
    assert s == 400 and "different regions" in out["error"]
    s, out = place("k3", "delhi", locality=area("London", 51.5, -0.12, "England", "London"))
    assert s == 400 and "within India" in out["error"]
    s, o = place("k4", "delhi", locality=area("Gurugram", 28.46, 77.03, "Haryana", "Gurugram"))
    assert s == 201 and order(o["orderId"])["branchId"] == "north-delhi"      # Haryana -> North, Delhi branch


def test_state_names_from_the_location_service_map_to_regions():
    from catalog import region_for_state, CITIES
    assert region_for_state("National Capital Territory of Delhi") == "north"
    assert region_for_state("Jammu & Kashmir") == region_for_state("Jammu and Kashmir") == "north"
    assert region_for_state("Puducherry") == "south" and region_for_state("Goa") == "west"
    assert region_for_state("Atlantis") is None
    assert all(region_for_state(c["state"]) == c["region"] for c in CITIES)   # consistent with our 54 cities
