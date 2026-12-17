"""POST /allocate  body: {"dryRun": true|false}

dryRun=true  -> returns the suggested plan (nothing is written).
dryRun=false -> commits each line as ONE DynamoDB transaction:
    inventory: availableQty -= q, reservedQty += q   IF availableQty >= q
    request:   qtyAllocated += q                     IF qtyAllocated unchanged
    task:      new delivery task                     IF taskId is new
    volunteer: activeTaskId = task                   IF volunteer still free
    activity:  audit record
If anything changed since the plan (e.g. another coordinator took the stock),
the transaction is cancelled and that line is reported as a conflict.
"""
from datetime import datetime, timezone

import db
from allocation import assign_volunteers, plan_allocation
from views import enrich_requests


def build_plan():
    now = datetime.now(timezone.utc)
    zones = db.scan_all("zones")
    requests = enrich_requests(db.scan_all("requests"), zones, now)
    plan = plan_allocation(requests, db.scan_all("inventory"))
    assign_volunteers(plan["lines"], db.scan_all("volunteers"))
    zone_names = {z["zoneId"]: z["name"] for z in zones}
    for line in plan["lines"]:
        line["zoneName"] = zone_names.get(line["zoneId"], line["zoneId"])
    return plan


def commit_line(line, actor):
    q = line["qty"]
    now = db.now_iso()
    task_id = db.new_id("task")
    base = [
        db.tx_update("inventory", line["itemType"],
                     "SET availableQty = availableQty - :q, reservedQty = reservedQty + :q, updatedAt = :now",
                     {":q": q, ":now": now}, condition="availableQty >= :q"),
        db.tx_update("requests", line["requestId"],
                     "SET qtyAllocated = qtyAllocated + :q",
                     {":q": q, ":exp": line["expectedAllocated"], ":f": False},
                     condition="qtyAllocated = :exp AND cancelled = :f"),
    ]

    def task_ops(volunteer_id):
        task = {
            "taskId": task_id, "requestId": line["requestId"], "zoneId": line["zoneId"],
            "itemType": line["itemType"], "qty": q,
            "status": "Assigned" if volunteer_id else "Unassigned",
            "volunteerId": volunteer_id, "assignedAt": now, "updatedAt": now,
        }
        who = line.get("volunteerName") if volunteer_id else "no volunteer free"
        ops = [db.tx_put("tasks", task, condition="attribute_not_exists(taskId)"),
               db.tx_put("activity", db.activity_item(
                   "stock_reserved", line["requestId"],
                   f"Reserved {q} x {line['itemType']} for {line['zoneName']}; task {task_id} ({who})", actor))]
        if volunteer_id:
            ops.append(db.tx_update("volunteers", volunteer_id, "SET activeTaskId = :t",
                                    {":t": task_id, ":a": "available"},
                                    condition="attribute_not_exists(activeTaskId) AND availability = :a"))
        return ops

    vid = line.get("volunteerId")
    if db.transact(base + task_ops(vid)):
        return {**line, "result": "committed", "taskId": task_id}
    if vid and db.transact(base + task_ops(None)):  # volunteer got busy: keep stock, leave task unassigned
        return {**line, "result": "committed", "taskId": task_id, "volunteerId": None,
                "volunteerName": None, "note": "Volunteer became busy; task left unassigned"}
    return {**line, "result": "conflict",
            "note": "Stock or request changed since the preview. Refresh and try again."}


def allocate(event):
    data = db.body(event)
    plan = build_plan()
    if data.get("dryRun", True):
        return 200, {"dryRun": True, **plan}
    actor = str(data.get("actor", "coordinator"))[:30]
    results = [commit_line(line, actor) for line in plan["lines"]]
    committed = sum(1 for r in results if r["result"] == "committed")
    return 200, {"dryRun": False, "results": results, "unmet": plan["unmet"],
                 "committed": committed, "conflicts": len(results) - committed}


handler = db.handle({"POST /allocate": allocate})
