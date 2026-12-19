"""Main admin (HQ) API. Cognito group "admin". Also the 1-minute delivery engine schedule.

GET  /hq/overview          all 4 regions: priority queues, partners, deliveries, activity, map
GET  /hq/history?region=   completed / cancelled orders (kept permanently)
POST /hq/simulate          {"action": "start" | "tick" | "clear"}

Simulation (judge demo): 5 simulated customers per region (20 orders) and 3 simulated partners
per region (12). It uses the real scoring, stock reservation, dispatch and delivery engine; the
only difference from real orders is that simulated customers confirm receipt automatically.
Everything simulated is flagged and labelled SIM, and "clear" removes only simulated orders,
partners and log entries, restoring stock exactly.
"""
import random
from datetime import datetime, timezone

import db
import orders as O
import regions as R
from catalog import CITIES, ITEM_TYPES, REGION_NAMES, REGIONS, SIM_PARTNERS
from db import BadRequest
from delivery import advance_all
from dispatch import auto_dispatch
from scoring import score_order
from weather_handler import get_grid

ORDERS_PER_REGION = 5
SIM_CUSTOMERS = ["Arjun Sharma", "Meera Pillai", "Rohit Verma", "Fatima Begum", "Harish Negi", "Kavya Menon",
                 "Sandeep Yadav", "Anjali Gupta", "Mohammed Rafiq", "Deepa Thakur", "Vivek Mishra", "Nandini Rao",
                 "Tenzin Dorje", "Rekha Devi", "Amandeep Kaur", "Sunil Bhatt", "Pallavi Kulkarni", "Abdul Karim",
                 "Geeta Rawat", "Manoj Tiwari", "Lalitha Krishnan", "Bikash Sarkar", "Ritu Chauhan", "Naveen Kumar"]
PLACES = ["Bus stand night shelter", "Railway colony, block C", "Old market lane", "Riverside settlement",
          "Ward 7 community hall", "Construction workers' camp", "Government primary school", "Temple road footpath",
          "Flyover underpass", "Hospital waiting shed"]


def overview(event):
    db.require(event, "admin")
    try:
        advance_all()  # keep real deliveries moving even when nobody else is polling
    except Exception as e:  # never let the engine stop the dashboard from loading
        print("ERROR advance failed in overview", repr(e))
    now = datetime.now(timezone.utc)
    grid = get_grid()
    regions = [R.region_snapshot(r["branchId"], grid, now) for r in REGIONS]
    feed = sorted((dict(a, region=s["branch"]["name"]) for s in regions for a in s["activity"]),
                  key=lambda a: a["sk"], reverse=True)[:60]
    sim_orders = [o for s in regions for o in s["waiting"] + s["ongoing"] if o.get("simulated")]
    sim_done = sum(1 for o in R.history(None, 2000) if o.get("simulated") and o["status"] == "COMPLETED")
    return 200, {
        "regions": regions, "feed": feed, "cities": O.cities_public(grid, now), "map": grid,
        "generatedAt": db.now_iso(), "serverTime": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "simulation": {"orders": len(sim_orders) + sim_done, "completed": sim_done,
                       "partners": sum(1 for s in regions for p in s["partners"] if p.get("simulated"))},
    }


def history(event):
    db.require(event, "admin")
    region = (event.get("queryStringParameters") or {}).get("region")
    if region and region not in REGION_NAMES:
        raise BadRequest("Unknown region")
    return 200, {"orders": R.history(region)}


def _sim_order(region, n, name, rnd, grid):
    city = rnd.choice([c for c in CITIES if c["region"] == region])
    people = rnd.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 15])
    items = rnd.sample(sorted(ITEM_TYPES), rnd.choice([1, 2, 2, 3]))
    hours_ago = rnd.uniform(0.1, 6)
    created = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - hours_ago * 3600, timezone.utc)
    created_iso = created.isoformat(timespec="seconds").replace("+00:00", "Z")
    o = {
        "orderId": db.new_id("sim"), "simulated": True, "customerId": f"sim-customer-{region}-{n}",
        "customerName": name, "customerEmail": "", "phone": "9000000000",
        "address": f"{rnd.choice(PLACES)}, {city['name']}", "people": people, "note": "Simulated order",
        "branchId": region, "cityId": city["cityId"], "cityName": city["name"],
        "lines": [{"itemType": i, "qty": max(1, min(50, people + rnd.randint(-1, 3))), "allocated": 0, "delivered": 0} for i in items],
        "urgency": rnd.choices(["tonight", "soon", "week"], [5, 3, 2])[0], "status": "PENDING", "version": 1,
        "createdAt": created_iso, "updatedAt": db.now_iso(),
        "timeline": [{"status": "PENDING", "at": created_iso, "by": "customer", "note": "Order placed (simulation)"}],
    }
    s = score_order(o, O.city_weather(grid, city["cityId"]))
    o["scoreAtIntake"] = s["score"]
    return o, s


def clear_region(region):
    removed = 0
    for o in db.query("orders", "branchId", region, index="byBranch"):
        if not o.get("simulated"):
            continue
        ops = []
        for l in o["lines"]:
            d = int(l.get("delivered", 0))
            r = 0 if o["status"] == "CANCELLED" else int(l.get("allocated", 0)) - d
            if d or r:
                ops.append(db.tx_update("inventory", {"branchId": region, "itemType": l["itemType"]},
                                        "SET availableQty = availableQty + :back, reservedQty = reservedQty - :r, deliveredQty = deliveredQty - :d",
                                        {":back": d + r, ":r": r, ":d": d}, condition="reservedQty >= :r AND deliveredQty >= :d"))
        ops.append(db.tx_delete("orders", {"orderId": o["orderId"]}))
        if db.transact(ops):
            removed += 1
    for p in db.query("partners", "branchId", region):
        if p.get("simulated"):
            db.table("partners").delete_item(Key={"branchId": region, "partnerId": p["partnerId"]})
    with db.table("activity").batch_writer() as batch:
        for a in db.query("activity", "branchId", region):
            if str(a.get("details", "")).startswith("[Sim]"):
                batch.delete_item(Key={"branchId": region, "sk": a["sk"]})
    return removed


def start():
    rnd = random.Random()
    grid = get_grid()
    events = []
    names = rnd.sample(SIM_CUSTOMERS, ORDERS_PER_REGION * len(REGIONS))  # 20 different customers
    for ri, r in enumerate(REGIONS):
        region, name = r["branchId"], r["name"]
        clear_region(region)
        db.put("activity", db.activity_item(region, "simulation", region,
               f"[Sim] Simulation started: {ORDERS_PER_REGION} customers, {len(SIM_PARTNERS[region])} delivery partners", "simulation"))
        for i, pname in enumerate(SIM_PARTNERS[region], 1):
            db.put("partners", {"branchId": region, "partnerId": f"sim-{region}-p{i}", "name": pname, "email": "", "phone": "",
                                "availability": "available", "simulated": True, "createdAt": db.now_iso()})
        for n, cname in enumerate(names[ri * ORDERS_PER_REGION:(ri + 1) * ORDERS_PER_REGION], 1):
            o, s = _sim_order(region, n, cname, rnd, grid)
            items = ", ".join(f"{l['qty']} {l['itemType']}" for l in o["lines"])
            db.transact([db.tx_put("orders", o, condition="attribute_not_exists(orderId)"),
                         db.tx_put("activity", db.activity_item(region, "order_placed", o["orderId"],
                                   f"[Sim] New customer order received: {cname}, {o['cityName']}, {o['people']} people ({items}). "
                                   f"Priority score calculated: {s['score']} ({s['band']})", "simulation"))])
        events.append(f"{name}: {ORDERS_PER_REGION} customer orders received and scored; {len(SIM_PARTNERS[region])} partners on duty")
        events += auto_dispatch(region)
    return events


def simulate(event):
    db.require(event, "admin")
    action = db.body(event).get("action")
    if action == "start":
        return 200, {"events": start()}
    if action == "tick":
        events, sim = advance_all()
        return 200, {"events": events, **sim, "done": sim["orders"] > 0 and sim["completed"] == sim["orders"]}
    if action == "clear":
        removed = sum(clear_region(r["branchId"]) for r in REGIONS)
        return 200, {"events": [f"Removed {removed} simulated orders, the simulated partners and their log entries; stock restored"]}
    raise BadRequest("action must be start, tick or clear")


_http = db.handle({"GET /hq/overview": overview, "GET /hq/history": history, "POST /hq/simulate": simulate})


def handler(event, context):
    if "routeKey" in event:
        return _http(event, context)
    events, _ = advance_all()  # EventBridge Scheduler: every minute
    return {"events": len(events)}
