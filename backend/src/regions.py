"""Read model for the main admin: each branch's queue, partners, stock and activity, grouped by region."""
from datetime import datetime, timezone

import db
import orders as O
from allocation import priority_key
from catalog import BRANCH_BY_ID, BRANCHES_IN, ITEM_LABELS, REGION_NAMES, REGIONS, branch_label, region_of

WAITING = ("PENDING", "PARTIAL", "ALLOCATED")
DISPATCHED = ("ASSIGNED", "ON_THE_WAY", "DELIVERED")
LEGACY_IDS = [r["branchId"] for r in REGIONS]  # orders placed before branches existed used the region id


def load_all():
    """Orders, partners and stock for every branch in one scan per table (fast even with many branches)."""
    out = {"orders": {}, "partners": {}, "inventory": {}}
    for name in out:
        for item in db.scan_all(name):
            out[name].setdefault(item["branchId"], []).append(item)
    return out


def branch_snapshot(branch_id, grid, now=None, activity_limit=40, data=None):
    now = now or datetime.now(timezone.utc)
    info = BRANCH_BY_ID.get(branch_id)
    if info:
        weather = O.city_weather(grid, info["cityId"])
    else:  # a region id: orders placed before branches existed
        info = {"branchId": branch_id, "region": branch_id, "name": REGION_NAMES.get(branch_id)}
        weather = (db.get("branches", branchId=branch_id) or {}).get("weather")
    if data is None:
        raw_orders = db.query("orders", "branchId", branch_id, index="byBranch")
        inventory = db.query("inventory", "branchId", branch_id)
        raw_partners = db.query("partners", "branchId", branch_id)
    else:
        raw_orders = data["orders"].get(branch_id, [])
        inventory = [dict(i) for i in data["inventory"].get(branch_id, [])]
        raw_partners = data["partners"].get(branch_id, [])
    orders = O.enrich_for_branch(raw_orders, grid, now)
    for i in inventory:
        i["label"] = ITEM_LABELS.get(i["itemType"], i["itemType"])
    partners = sorted(raw_partners, key=lambda p: (bool(p.get("simulated")), p.get("name", "")))
    activity = db.query("activity", "branchId", branch_id, newest_first=True, limit=activity_limit)

    waiting = sorted([o for o in orders if o["status"] in WAITING], key=priority_key)
    ongoing = sorted([o for o in orders if o["status"] in DISPATCHED], key=lambda o: o["updatedAt"], reverse=True)
    completed = [o for o in orders if o["status"] == "COMPLETED"]
    free = [p for p in partners if p.get("availability") == "available" and not p.get("activeOrderId")]
    summary = {
        "active": len(waiting) + len(ongoing),
        "highPriority": sum(1 for o in waiting + ongoing if o.get("effectiveBand") == "High"),
        "waiting": len(waiting),
        "delivering": sum(1 for o in ongoing if o["status"] in ("ASSIGNED", "ON_THE_WAY")),
        "awaitingConfirmation": sum(1 for o in ongoing if o["status"] == "DELIVERED"),
        "completedTotal": len(completed),
        "partnersFree": len(free), "partnersTotal": len(partners),
        "stockAvailable": sum(int(i.get("availableQty", 0)) for i in inventory),
        "simOrders": sum(1 for o in orders if o.get("simulated")),
        "simCompleted": sum(1 for o in completed if o.get("simulated")),
    }
    branch = {**O.branch_public({**info, "weather": weather}, now), "branchId": branch_id,
              "region": info.get("region"), "label": branch_label(branch_id)}
    branch.pop("partners", None)
    branch.pop("simPartners", None)
    return {"branch": branch, "summary": summary, "waiting": waiting, "ongoing": ongoing,
            "inventory": inventory, "partners": partners, "activity": activity}


def _add(total, part):
    for k, v in part.items():
        total[k] = total.get(k, 0) + v
    return total


def region_views(grid, now=None, activity_limit=20):
    """The 4 regions, each with its branches' snapshots and summed totals."""
    now = now or datetime.now(timezone.utc)
    data = load_all()
    out = []
    for r in REGIONS:
        snaps = [branch_snapshot(b["branchId"], grid, now, activity_limit, data) for b in BRANCHES_IN[r["branchId"]]]
        legacy = branch_snapshot(r["branchId"], grid, now, activity_limit, data)  # orders placed before branches existed
        if legacy["summary"]["active"]:
            snaps.append(legacy)
        summary = {}
        for s in snaps:
            _add(summary, s["summary"])
        out.append({"region": {"regionId": r["branchId"], "name": r["name"], "color": r["color"]},
                    "summary": summary, "branches": snaps})
    return out


def history(region=None, branch=None, limit=500):
    """Closed orders (completed or cancelled), newest first. Never deleted from the database."""
    ids = [branch] if branch else [b["branchId"] for rid in ([region] if region else BRANCHES_IN) for b in BRANCHES_IN[rid]]
    if not branch:
        ids += [rid for rid in LEGACY_IDS if not region or rid == region]
    rows = []
    for bid in ids:
        for o in db.query("orders", "branchId", bid, index="byBranch"):
            if o["status"] in O.CLOSED:
                rows.append({**o, "lines": O.with_labels(o["lines"]), "region": REGION_NAMES.get(region_of(bid), bid),
                             "branchLabel": branch_label(bid)})
    rows.sort(key=lambda o: o.get("acknowledgedAt") or o["updatedAt"], reverse=True)
    return rows[:limit]
