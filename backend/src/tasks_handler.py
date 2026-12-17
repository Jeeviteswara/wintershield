"""GET /tasks?volunteerId=  and  PATCH /tasks/{id}

PATCH body: {"action": "assign" | "start" | "deliver" | "cancel", "volunteerId": "...", "actor": "..."}
Unassigned -> Assigned -> In Progress -> Delivered   (or Cancelled)
Every state change is a single DynamoDB transaction, with conditions so a
task never has two active volunteers and stock never goes negative.
"""
import db
from db import BadRequest

ACTIVE = ("Unassigned", "Assigned", "In Progress")


def list_tasks(event):
    vid = (event.get("queryStringParameters") or {}).get("volunteerId")
    tasks = db.scan_all("tasks")
    if vid:
        tasks = [t for t in tasks if t.get("volunteerId") == vid]
    zones = {z["zoneId"]: z["name"] for z in db.scan_all("zones")}
    for t in tasks:
        t["zoneName"] = zones.get(t["zoneId"], t["zoneId"])
    return 200, {"tasks": sorted(tasks, key=lambda t: t["assignedAt"], reverse=True)}


def _release_volunteer(vid, task_id):
    return db.tx_update("volunteers", vid, "REMOVE activeTaskId",
                        {":t": task_id}, condition="activeTaskId = :t")


def act(event):
    task_id = event["pathParameters"]["id"]
    data = db.body(event)
    action = data.get("action")
    actor = str(data.get("actor", "coordinator"))[:30]
    task = db.get("tasks", task_id)
    if not task:
        return 404, {"error": "Task not found"}
    status, q, now = task["status"], task["qty"], db.now_iso()
    old_vid = task.get("volunteerId")
    names = {"#s": "status"}

    def task_update(new_status, extra_set="", extra_vals=None, remove_vid=False):
        expr = f"SET #s = :new, updatedAt = :now{extra_set}" + (" REMOVE volunteerId" if remove_vid else "")
        vals = {":new": new_status, ":now": now, ":old": status, **(extra_vals or {})}
        return db.tx_update("tasks", task_id, expr, vals, condition="#s = :old", names=names)

    if action == "assign":
        vid = data.get("volunteerId")
        if status not in ("Unassigned", "Assigned"):
            raise BadRequest("Only unassigned or assigned tasks can be (re)assigned")
        vol = db.get("volunteers", vid) if isinstance(vid, str) else None
        if not vol:
            raise BadRequest("Unknown volunteer")
        if vid == old_vid:
            return 200, {"taskId": task_id, "status": status}
        ops = [task_update("Assigned", ", volunteerId = :v", {":v": vid}),
               db.tx_update("volunteers", vid, "SET activeTaskId = :t", {":t": task_id, ":a": "available"},
                            condition="attribute_not_exists(activeTaskId) AND availability = :a")]
        if old_vid:
            ops.append(_release_volunteer(old_vid, task_id))
        details = f"Task assigned to {vol.get('displayName', vid)}"
        new_status = "Assigned"

    elif action == "start":
        if status != "Assigned":
            raise BadRequest("Only an assigned task can be started")
        ops = [task_update("In Progress")]
        details, new_status = "Delivery started", "In Progress"

    elif action == "deliver":
        if status not in ("Assigned", "In Progress"):
            raise BadRequest("Only an assigned or in-progress task can be delivered")
        ops = [task_update("Delivered"),
               db.tx_update("inventory", task["itemType"],
                            "SET reservedQty = reservedQty - :q, deliveredQty = deliveredQty + :q, updatedAt = :now",
                            {":q": q, ":now": now}, condition="reservedQty >= :q"),
               db.tx_update("requests", task["requestId"], "SET qtyDelivered = qtyDelivered + :q", {":q": q})]
        if old_vid:
            ops.append(_release_volunteer(old_vid, task_id))
        details, new_status = f"Delivered {q} x {task['itemType']}", "Delivered"

    elif action == "cancel":
        if status not in ACTIVE:
            raise BadRequest("Task is already finished")
        ops = [task_update("Cancelled", remove_vid=True),
               db.tx_update("inventory", task["itemType"],
                            "SET reservedQty = reservedQty - :q, availableQty = availableQty + :q, updatedAt = :now",
                            {":q": q, ":now": now}, condition="reservedQty >= :q"),
               db.tx_update("requests", task["requestId"], "SET qtyAllocated = qtyAllocated - :q",
                            {":q": q}, condition="qtyAllocated >= :q")]
        if old_vid:
            ops.append(_release_volunteer(old_vid, task_id))
        details, new_status = f"Task cancelled; {q} x {task['itemType']} returned to stock", "Cancelled"

    else:
        raise BadRequest("action must be assign, start, deliver or cancel")

    ops.append(db.tx_put("activity", db.activity_item(f"task_{action}", task_id, details, actor)))
    if not db.transact(ops):
        return 409, {"error": "This task changed or the volunteer is busy. Refresh and try again."}
    return 200, {"taskId": task_id, "status": new_status, "details": details}


handler = db.handle({"GET /tasks": list_tasks, "PATCH /tasks/{id}": act})
