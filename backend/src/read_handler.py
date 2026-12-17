"""GET /dashboard - everything the coordinator view needs in one call."""
from datetime import datetime, timezone

import db
from allocation import priority_key
from views import enrich_requests, enrich_zones


def dashboard(_event):
    now = datetime.now(timezone.utc)
    zones = db.scan_all("zones")
    requests = enrich_requests(db.scan_all("requests"), zones, now)
    inventory = sorted(db.scan_all("inventory"), key=lambda i: i["itemType"])
    volunteers = sorted(db.scan_all("volunteers"), key=lambda v: v["volunteerId"])
    tasks = sorted(db.scan_all("tasks"), key=lambda t: t["assignedAt"], reverse=True)
    activity = sorted(db.scan_all("activity"), key=lambda a: a["timestamp"], reverse=True)[:40]

    open_reqs = [r for r in requests if r["status"] in ("Open", "Partial")]
    queue = sorted(requests, key=lambda r: (r["status"] not in ("Open", "Partial"), priority_key(r)))
    summary = {
        "openHighPriority": sum(1 for r in open_reqs if r["effectiveBand"] == "High"),
        "openRequests": len(open_reqs),
        "stockAvailable": sum(int(i.get("availableQty", 0)) for i in inventory),
        "volunteersFree": sum(1 for v in volunteers
                              if v.get("availability") == "available" and not v.get("activeTaskId")),
        "pendingDeliveries": sum(1 for t in tasks if t["status"] in ("Unassigned", "Assigned", "In Progress")),
    }
    return 200, {
        "generatedAt": db.now_iso(),
        "summary": summary,
        "zones": enrich_zones(zones, now),
        "requests": queue,
        "inventory": inventory,
        "volunteers": volunteers,
        "tasks": tasks,
        "activity": activity,
    }


handler = db.handle({"GET /dashboard": dashboard})
