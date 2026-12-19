"""Delivery engine: moves every order of a branch along its lifecycle, using timestamps.

Same rules for real and simulated orders:
  ASSIGNED   -> ON_THE_WAY  after the partner loads at the hub (~1.5 s)
  ON_THE_WAY -> DELIVERED   when the trip time is up; the partner is freed and immediately
                            dispatched to the branch's next highest-priority order
  DELIVERED  -> COMPLETED   real orders: only when the customer taps "I Received My Order"
                            simulated orders: auto-confirmed after ~3 s
Partners have no app, so the system plays their part. It runs on every HQ simulation tick,
whenever a customer or the admin loads their orders, and every minute from EventBridge.
Every step is a conditional DynamoDB transaction, so overlapping runs can't double-apply.
"""
import random
from datetime import datetime, timezone

import db
import travel
import orders as O
from catalog import BRANCH_IDS, REGIONS, branch_label
from dispatch import auto_dispatch
from scoring import parse_iso

LOAD_SECONDS = 1.5
SIM_TRIP_SECONDS = (10, 15)
SIM_CONFIRM_SECONDS = 3


def _tag(o, text):
    return f"[Sim] {text}" if o.get("simulated") else text


def advance_branch(region, now=None, orders=None):
    """Returns (events, counts) where counts covers simulated orders only."""
    now = now or datetime.now(timezone.utc)
    rnd = random.Random()
    name = branch_label(region)
    events, freed, waiting = [], False, False
    sim = {"orders": 0, "completed": 0}

    def age(ts):
        return (now - parse_iso(ts)).total_seconds() if ts else 1e9

    for o in (orders if orders is not None else db.query("orders", "branchId", region, index="byBranch")):
        st, partner = o["status"], o.get("partnerName")
        if o.get("simulated"):
            sim["orders"] += 1
            sim["completed"] += st == "COMPLETED"
        if st in ("PENDING", "PARTIAL", "ALLOCATED"):
            waiting = True
        elif st == "ASSIGNED" and age(o.get("assignedAt", o["updatedAt"])) >= LOAD_SECONDS:
            if o.get("simulated"):
                eta = rnd.randint(*SIM_TRIP_SECONDS)  # demo: time-compressed
            else:  # real orders: estimated road time from the hub to the customer's city
                eta = int(o.get("travelSeconds") or travel.estimate_for_order(o)["travelSeconds"])
            eta_text = travel.describe(eta)
            km = f", {o['distanceKm']} km" if o.get("distanceKm") and not o.get("simulated") else ""
            if db.transact([O.order_update(o, "ON_THE_WAY", f"partner:{partner}", ", departedAt = :dep, etaSeconds = :eta",
                                           {":dep": db.now_iso(), ":eta": eta}, note=f"Left the {name} hub, about {eta_text} away{km}"),
                            db.tx_put("activity", db.activity_item(region, "delivery_started", o["orderId"],
                                      _tag(o, f"Delivery started: {partner} left for {o['customerName']} in {(o.get('localityName') or o.get('cityName'))} (about {eta_text}{km})"),
                                      "system"))]):
                events.append(f"{name}: delivery started, {partner} → {o['customerName']} ({(o.get('localityName') or o.get('cityName'))})")
        elif st == "ON_THE_WAY" and age(o.get("departedAt")) >= int(o.get("etaSeconds", 12)):
            lines = [{**l, "delivered": int(l["allocated"])} for l in o["lines"]]
            if db.transact([O.order_update(o, "DELIVERED", f"partner:{partner}", ", #l = :lines, deliveredAt = :d",
                                           {":lines": lines, ":d": db.now_iso()},
                                           note="Delivered, waiting for the customer to confirm receipt"),
                            *O.deliver_stock_ops(o), O.release_partner_op(o),
                            db.tx_put("activity", db.activity_item(region, "order_delivered", o["orderId"],
                                      _tag(o, f"Delivery completed: {partner} delivered to {o['customerName']} in {(o.get('localityName') or o.get('cityName'))}. "
                                              f"{partner} is available again"), "system"))]):
                freed = True
                events.append(f"{name}: {partner} delivered to {o['customerName']} and is available again")
        elif st == "DELIVERED" and o.get("simulated") and age(o.get("deliveredAt", o["updatedAt"])) >= SIM_CONFIRM_SECONDS:
            if db.transact([O.order_update(o, "COMPLETED", "customer", ", acknowledgedAt = :now",
                                           note="Receipt confirmed (simulated customer)"),
                            db.tx_put("activity", db.activity_item(region, "order_completed", o["orderId"],
                                      _tag(o, f"{o['customerName']} confirmed receipt; order completed"), "customer"))]):
                sim["completed"] += 1
                events.append(f"{name}: {o['customerName']} confirmed receipt")
    if freed or waiting:
        events += auto_dispatch(region)
    return events, sim


# Every branch, plus the 4 region ids that orders used before branches existed (so old orders still finish).
ENGINE_IDS = BRANCH_IDS + [r["branchId"] for r in REGIONS]


def advance_all(now=None):
    """Every branch in one pass: one scan of the orders table, grouped by branch."""
    events, sim = [], {"orders": 0, "completed": 0}
    by_branch = {}
    for o in db.scan_all("orders"):
        by_branch.setdefault(o["branchId"], []).append(o)
    for bid in ENGINE_IDS:
        e, s = advance_branch(bid, now, by_branch.get(bid, []))
        events += e
        sim["orders"] += s["orders"]
        sim["completed"] += s["completed"]
    return events, sim


def safe_advance(region):
    try:
        advance_branch(region)
    except Exception as e:  # a read must never fail because the engine hiccuped
        print("advance failed", region, repr(e))
