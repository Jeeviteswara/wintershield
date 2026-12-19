"""Automatic dispatch for one branch.

Runs after a new order, after a delivery frees a partner, after a restock and on every
simulation tick. Priority is only ever compared inside the same branch.

1. Orders already fully reserved but waiting for a partner get the next free partner,
   highest priority first.
2. Waiting orders (PENDING / PARTIAL) get stock, highest priority first; fully reserved
   ones are matched to the next free partner.
Real orders only go to real partners and simulated orders only to simulated partners.
Every write is a conditional DynamoDB transaction, so two triggers at once can't
double-book stock or a partner.
"""
import db
import orders as O
from allocation import assign_partners, free_partners, plan_allocation, priority_key
from catalog import branch_label
from weather_handler import get_grid


def _label(order_id, text):
    return f"[Sim] {text}" if str(order_id).startswith("sim-") else text


def commit_plan(branch_id, plan, by="system", actor=("system", "")):
    now = db.now_iso()

    def ops(partner_id, partner_name):
        stock = [db.tx_update("inventory", {"branchId": branch_id, "itemType": c["itemType"]},
                              "SET availableQty = availableQty - :q, reservedQty = reservedQty + :q, updatedAt = :now",
                              {":q": c["qty"], ":now": now}, condition="availableQty >= :q")
                 for c in plan["changes"]]
        status = "ASSIGNED" if partner_id else plan["newStatus"]
        extra, vals = ", #l = :lines, scoreAtDispatch = :sc", {":lines": plan["lines"], ":sc": plan.get("score") or 0}
        score = int(round(plan.get("score") or 0))
        note = "Stock reserved" if plan["short"] == 0 else "Stock reserved, %d items short" % plan["short"]
        text = f"{note} for {plan.get('customerName', 'order')} in {(plan.get('localityName') or plan.get('cityName', ''))} (priority score {score}); waiting for a free partner"
        if partner_id:
            extra += ", partnerId = :p, partnerName = :pn, assignedAt = :now2"
            vals.update({":p": partner_id, ":pn": partner_name, ":now2": now})
            note += f"; assigned to {partner_name}"
            text = (f"{partner_name} assigned to deliver an order to {plan.get('customerName', '')} in "
                    f"{(plan.get('localityName') or plan.get('cityName', ''))}. Priority score: {score}")
        ref = {"orderId": plan["orderId"], "version": plan["version"]}
        out = stock + [O.order_update(ref, status, by, extra, vals, allowed=("PENDING", "PARTIAL"), note=note),
                       db.tx_put("activity", db.activity_item(branch_id, "partner_assigned" if partner_id else "stock_reserved",
                                                              plan["orderId"], _label(plan["orderId"], text), *actor))]
        if partner_id:
            out.append(O.claim_partner_op(branch_id, partner_id, plan["orderId"]))
        return out

    if db.transact(ops(plan.get("partnerId"), plan.get("partnerName"))):
        return {**plan, "result": "committed"}
    if plan.get("partnerId") and db.transact(ops(None, None)):
        return {**plan, "partnerId": None, "partnerName": None, "result": "committed",
                "note": "Partner became busy; order waits for the next free partner"}
    return {**plan, "result": "conflict", "note": "Stock or order changed. It will be retried automatically."}


def assign_order(order, partner, by="system", actor=("system", "")):
    short = sum(int(l["qty"]) - int(l["allocated"]) for l in order["lines"])
    note = f"Assigned to {partner['name']}" + (f" ({short} items short)" if short else "")
    text = (f"{partner['name']} assigned to deliver an order to {order['customerName']} in {(order.get('localityName') or order.get('cityName', ''))}. "
            f"Priority score: {int(round(order.get('score') or 0))}")
    now = db.now_iso()
    ok = db.transact([
        O.order_update(order, "ASSIGNED", by, ", partnerId = :p, partnerName = :pn, assignedAt = :now2, scoreAtDispatch = :sc",
                       {":p": partner["partnerId"], ":pn": partner["name"], ":now2": now, ":sc": order.get("score") or 0},
                       allowed=("PARTIAL", "ALLOCATED"), note=note),
        O.claim_partner_op(order["branchId"], partner["partnerId"], order["orderId"]),
        db.tx_put("activity", db.activity_item(order["branchId"], "partner_assigned", order["orderId"],
                                               _label(order["orderId"], text), *actor)),
    ])
    return ok, note


def auto_dispatch(branch_id, grid=None):
    """Returns a list of short event strings describing what was dispatched."""
    grid = grid if grid is not None else get_grid()
    events = []
    orders = O.enrich_for_branch(db.query("orders", "branchId", branch_id, index="byBranch"), grid)
    partners = db.query("partners", "branchId", branch_id)
    for sim in (False, True):
        group = [o for o in orders if bool(o.get("simulated")) == sim]
        free = free_partners([p for p in partners if bool(p.get("simulated")) == sim])
        # 1. reserved orders waiting for a partner
        for o in sorted([o for o in group if o["status"] == "ALLOCATED" and not o.get("partnerId")], key=priority_key):
            if not free:
                break
            partner = free.pop(0)
            ok, note = assign_order(o, partner)
            if ok:
                events.append(f"{branch_label(branch_id)}: {partner['name']} → {o['customerName']} "
                              f"({(o.get('localityName') or o.get('cityName'))}, score {int(round(o.get('score') or 0))})")
        # 2. reserve stock for waiting orders, then pair with remaining free partners
        inventory = db.query("inventory", "branchId", branch_id)
        plan = plan_allocation(group, inventory)
        assign_partners(plan["plans"], free)
        for p in plan["plans"]:
            r = commit_plan(branch_id, p)
            if r["result"] == "committed":
                events.append(f"{branch_label(branch_id)}: "
                              + (f"{r['partnerName']} → {p['customerName']} ({(p.get('localityName') or p.get('cityName'))}, score {int(round(p.get('score') or 0))})"
                                 if r.get("partnerName") else f"stock reserved for {p['customerName']}, waiting for a free partner"))
    return events


def safe_auto_dispatch(branch_id):
    try:
        return auto_dispatch(branch_id)
    except Exception as e:  # dispatch must never break the request that triggered it
        print("auto_dispatch failed", branch_id, repr(e))
        return []
