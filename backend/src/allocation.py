"""Stock-constrained allocation for one branch (pure functions).

1. Eligible: orders still waiting for stock (PENDING or PARTIAL), not excluded by staff.
2. Order: effective band (overrides win) -> score -> oldest first.
3. Each order line gets min(still needed, available) of that item.
4. Nothing is ever allocated beyond stock; leftovers are reported as unmet.
5. Fully allocated orders are matched to one free delivery partner each.

This is only a preview. The handler commits each order in a DynamoDB
transaction that re-checks stock and the order version.
"""
from scoring import BAND_RANK

WAITING_FOR_STOCK = ("PENDING", "PARTIAL")


def priority_key(o):
    return (-BAND_RANK.get(o.get("effectiveBand", "Normal"), 1), -o.get("score", 0), o["createdAt"])


def plan_allocation(scored_orders, inventory, exclude=()):
    available = {i["itemType"]: int(i.get("availableQty", 0)) for i in inventory}
    eligible = [o for o in scored_orders if o.get("status") in WAITING_FOR_STOCK and o["orderId"] not in set(exclude)]
    eligible.sort(key=priority_key)

    plans, unmet = [], []
    for o in eligible:
        new_lines, give_total, short_total, changes = [], 0, 0, []
        for line in o["lines"]:
            need = int(line["qty"]) - int(line.get("allocated", 0))
            have = available.get(line["itemType"], 0)
            give = max(0, min(need, have))
            available[line["itemType"]] = have - give
            new_lines.append({**line, "allocated": int(line.get("allocated", 0)) + give})
            if give:
                changes.append({"itemType": line["itemType"], "qty": give})
            give_total += give
            short_total += need - give
        if give_total:
            plans.append({
                "orderId": o["orderId"], "version": o["version"], "lines": new_lines, "changes": changes,
                "newStatus": "ALLOCATED" if short_total == 0 else "PARTIAL",
                "short": short_total, "score": o.get("score"), "band": o.get("effectiveBand"),
                "customerName": o.get("customerName"), "cityName": o.get("cityName"), "localityName": o.get("localityName"), "createdAt": o["createdAt"],
            })
        if short_total:
            unmet.append({"orderId": o["orderId"], "short": short_total,
                          "items": [{"itemType": l["itemType"], "short": int(l["qty"]) - int(l["allocated"])}
                                    for l in new_lines if int(l["qty"]) > int(l["allocated"])]})
    return {"plans": plans, "unmet": unmet, "remaining": available}


def free_partners(partners):
    return [p for p in partners if p.get("availability") == "available" and not p.get("activeOrderId")]


def assign_partners(plans, partners):
    """Fully allocated orders get one free partner each, in priority order."""
    free = free_partners(partners)
    for p in plans:
        if p["newStatus"] == "ALLOCATED" and free:
            partner = free.pop(0)
            p["partnerId"], p["partnerName"] = partner["partnerId"], partner.get("name", "Partner")
        else:
            p["partnerId"], p["partnerName"] = None, None
    return plans
