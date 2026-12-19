"""Read model for one regional branch (used by the HQ dashboard)."""
from datetime import datetime, timezone

import db
import orders as O
from allocation import priority_key
from catalog import ITEM_LABELS, REGION_NAMES

WAITING = ("PENDING", "PARTIAL", "ALLOCATED")
DISPATCHED = ("ASSIGNED", "ON_THE_WAY", "DELIVERED")


def region_snapshot(branch_id, grid, now=None, activity_limit=40):
    now = now or datetime.now(timezone.utc)
    branch = db.get("branches", branchId=branch_id) or {"branchId": branch_id}
    orders = O.enrich_for_branch(db.query("orders", "branchId", branch_id, index="byBranch"), grid, now)
    inventory = db.query("inventory", "branchId", branch_id)
    for i in inventory:
        i["label"] = ITEM_LABELS.get(i["itemType"], i["itemType"])
    partners = sorted(db.query("partners", "branchId", branch_id), key=lambda p: (bool(p.get("simulated")), p.get("name", "")))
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
    }
    return {"branch": {**O.branch_public(branch, now), "name": REGION_NAMES.get(branch_id, branch_id)},
            "summary": summary, "waiting": waiting, "ongoing": ongoing,
            "inventory": inventory, "partners": partners, "activity": activity}


def history(branch_id=None, limit=500):
    """Closed orders (completed or cancelled), newest first. Never deleted from the database."""
    rows = []
    for region in ([branch_id] if branch_id else list(REGION_NAMES)):
        for o in db.query("orders", "branchId", region, index="byBranch"):
            if o["status"] in O.CLOSED:
                rows.append({**o, "lines": O.with_labels(o["lines"]), "region": REGION_NAMES.get(region, region)})
    rows.sort(key=lambda o: o.get("acknowledgedAt") or o["updatedAt"], reverse=True)
    return rows[:limit]
