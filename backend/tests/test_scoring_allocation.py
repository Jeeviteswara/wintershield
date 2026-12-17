"""Run from backend/:  python -m pytest -q"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from allocation import assign_volunteers, plan_allocation  # noqa: E402
from scoring import band_for, derive_status, score_request  # noqa: E402
from views import enrich_requests  # noqa: E402

NOW = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)


def iso(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def req(rid="r1", urgency="routine", hours=0, qty=10, allocated=0, zone="Z1", item="blanket", **kw):
    return {"requestId": rid, "zoneId": zone, "itemType": item, "qtyRequested": qty,
            "qtyAllocated": allocated, "qtyDelivered": 0, "urgency": urgency,
            "createdAt": iso(hours), "cancelled": False, **kw}


COLD = {"tempC": 4.0, "observedAt": iso(0.5)}
MILD = {"tempC": 18.0, "observedAt": iso(0.5)}


# ---------- scoring ----------

def test_urgent_cold_beats_routine_comparable():
    urgent = score_request(req(urgency="urgent"), COLD, NOW)
    routine = score_request(req(urgency="routine"), COLD, NOW)
    assert urgent["score"] > routine["score"]


def test_colder_zone_scores_higher():
    assert score_request(req(), COLD, NOW)["score"] > score_request(req(), MILD, NOW)["score"]


def test_older_request_gets_waiting_credit_and_is_capped():
    new = score_request(req(hours=0), COLD, NOW)
    old = score_request(req(hours=6), COLD, NOW)
    ancient = score_request(req(hours=100), COLD, NOW)
    assert old["score"] > new["score"]
    assert ancient["factors"]["waiting"] == 1.0


def test_formula_matches_proposal():
    s = score_request(req(urgency="urgent", hours=12), {"tempC": 0, "observedAt": iso(0)}, NOW)
    assert s["factors"] == {"urgency": 1.0, "exposure": 1.0, "waiting": 1.0, "unmet": 1.0}
    assert s["score"] == 100 and s["band"] == "High"


def test_missing_weather_is_not_counted_and_is_labelled():
    s = score_request(req(), None, NOW)
    assert s["factors"]["exposure"] == 0.0
    assert s["weatherStatus"] == "missing"
    assert any("unavailable" in r for r in s["reasons"])


def test_stale_weather_counts_half():
    fresh = score_request(req(), {"tempC": 0, "observedAt": iso(1)}, NOW)
    stale = score_request(req(), {"tempC": 0, "observedAt": iso(5)}, NOW)
    assert stale["weatherStatus"] == "stale"
    assert stale["factors"]["exposure"] == fresh["factors"]["exposure"] / 2


def test_unmet_factor_drops_as_allocation_grows():
    full = score_request(req(qty=10, allocated=0), COLD, NOW)
    part = score_request(req(qty=10, allocated=5), COLD, NOW)
    assert full["factors"]["unmet"] == 1.0 and part["factors"]["unmet"] == 0.5


def test_bands():
    assert band_for(0) == "Normal" and band_for(39) == "Normal"
    assert band_for(40) == "Elevated" and band_for(69) == "Elevated"
    assert band_for(70) == "High" and band_for(100) == "High"


def test_override_changes_effective_band_and_reason():
    s = score_request(req(priorityOverride={"band": "High", "reason": "Infant on site"}), MILD, NOW)
    assert s["effectiveBand"] == "High"
    assert any("Infant on site" in r for r in s["reasons"])


def test_status_from_ledger():
    assert derive_status(req()) == "Open"
    assert derive_status(req(allocated=4)) == "Partial"
    assert derive_status(req(allocated=10)) == "Allocated"
    assert derive_status({**req(allocated=10), "qtyDelivered": 10}) == "Delivered"
    assert derive_status(req(cancelled=True)) == "Cancelled"


# ---------- allocation ----------

ZONES = [{"zoneId": "Z1", "weather": COLD}, {"zoneId": "Z2", "weather": MILD}]


def plan(requests, stock):
    scored = enrich_requests(requests, ZONES, NOW)
    inv = [{"itemType": k, "availableQty": v} for k, v in stock.items()]
    return plan_allocation(scored, inv)


def test_insufficient_stock_partial_fulfilment_never_over_allocates():
    p = plan([req("a", "urgent", qty=30), req("b", "routine", qty=30)], {"blanket": 40})
    given = {l["requestId"]: l["qty"] for l in p["lines"]}
    assert given == {"a": 30, "b": 10}
    assert sum(given.values()) <= 40
    assert p["remaining"]["blanket"] == 0
    assert p["unmet"] == [{"requestId": "b", "itemType": "blanket", "unmet": 20}]


def test_higher_priority_served_first():
    p = plan([req("low", "routine", zone="Z2"), req("high", "urgent", zone="Z1")], {"blanket": 10})
    assert [l["requestId"] for l in p["lines"]] == ["high"]


def test_tie_break_oldest_first():
    # identical requests except age; with waiting capped both score the same
    p = plan([req("newer", hours=20), req("older", hours=30)], {"blanket": 10})
    assert p["lines"][0]["requestId"] == "older"


def test_override_beats_score():
    boosted = req("boost", "routine", zone="Z2", priorityOverride={"band": "High", "reason": "verified need"})
    p = plan([req("urgent", "urgent", zone="Z2"), boosted], {"blanket": 10})
    assert p["lines"][0]["requestId"] == "boost"


def test_fully_allocated_and_cancelled_are_skipped():
    p = plan([req("done", qty=10, allocated=10), req("gone", cancelled=True)], {"blanket": 50})
    assert p["lines"] == []


def test_other_item_stock_not_used():
    p = plan([req("j", item="jacket", qty=5)], {"blanket": 50})
    assert p["lines"] == [] and p["unmet"][0]["unmet"] == 5


def test_volunteers_one_task_each_same_zone_preferred():
    lines = [{"zoneId": "Z2"}, {"zoneId": "Z1"}, {"zoneId": "Z1"}]
    vols = [
        {"volunteerId": "V1", "zoneId": "Z1", "availability": "available"},
        {"volunteerId": "V2", "zoneId": "Z2", "availability": "available"},
        {"volunteerId": "V3", "zoneId": "Z1", "availability": "available", "activeTaskId": "t9"},
        {"volunteerId": "V4", "zoneId": "Z1", "availability": "off duty"},
    ]
    assign_volunteers(lines, vols)
    assert [l["volunteerId"] for l in lines] == ["V2", "V1", None]
