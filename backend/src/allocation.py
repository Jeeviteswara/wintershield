"""Deterministic, stock-constrained allocation policy (pure functions).

1. Keep requests that are Open or Partial (still have unmet quantity).
2. Sort by effective band (coordinator overrides win), then score, then oldest first.
3. Give each request min(unmet, available) of its item.
4. Record whatever stays unmet; never allocate more than is in stock.
5. Suggest one free volunteer per delivery, preferring the same zone.

The plan is only a preview. allocate_handler commits each line in a
DynamoDB transaction that re-checks stock, so a stale plan can't overspend.
"""
from scoring import BAND_RANK


def priority_key(r):
    return (-BAND_RANK.get(r.get("effectiveBand", "Normal"), 1), -r["score"], r["createdAt"])


def plan_allocation(scored_requests, inventory):
    available = {i["itemType"]: int(i.get("availableQty", 0)) for i in inventory}
    eligible = [r for r in scored_requests if r.get("status") in ("Open", "Partial")]
    eligible.sort(key=priority_key)

    lines, unmet = [], []
    for r in eligible:
        need = int(r["qtyRequested"]) - int(r["qtyAllocated"])
        have = available.get(r["itemType"], 0)
        give = min(need, have)
        if give > 0:
            available[r["itemType"]] = have - give
            lines.append({
                "requestId": r["requestId"],
                "zoneId": r["zoneId"],
                "itemType": r["itemType"],
                "qty": give,
                "expectedAllocated": int(r["qtyAllocated"]),
                "unmetAfter": need - give,
                "score": r["score"],
                "band": r.get("effectiveBand", r.get("band")),
            })
        if need - give > 0:
            unmet.append({"requestId": r["requestId"], "itemType": r["itemType"], "unmet": need - give})
    return {"lines": lines, "unmet": unmet, "remaining": available}


def free_volunteers(volunteers):
    return [v for v in volunteers
            if v.get("availability") == "available" and not v.get("activeTaskId")]


def assign_volunteers(lines, volunteers):
    """Mutates lines with volunteerId/volunteerName (None when nobody is free)."""
    free = free_volunteers(volunteers)
    for line in lines:
        pick = next((v for v in free if v.get("zoneId") == line["zoneId"]), None)
        if pick is None and free:
            pick = free[0]
        if pick:
            free.remove(pick)
            line["volunteerId"] = pick["volunteerId"]
            line["volunteerName"] = pick.get("displayName", pick["volunteerId"])
        else:
            line["volunteerId"] = None
            line["volunteerName"] = None
    return lines
