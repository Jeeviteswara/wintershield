"""Run from backend/:  python -m pytest -q"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from allocation import assign_partners, plan_allocation  # noqa: E402
from scoring import band_for, risk_level, score_order  # noqa: E402

NOW = datetime(2026, 12, 18, 18, 0, tzinfo=timezone.utc)


def iso(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def weather(low, age_h=0.5):
    return {"tempC": low + 6, "feelsLikeC": low + 4, "minFeelsC": low, "observedAt": iso(age_h)}


def order(oid="o1", urgency="week", hours=0, lines=None, status="PENDING", **kw):
    return {"orderId": oid, "urgency": urgency, "createdAt": iso(hours), "status": status, "version": 1,
            "lines": lines or [{"itemType": "blanket", "qty": 10, "allocated": 0, "delivered": 0}], **kw}


def scored(o, w=None):
    return {**o, **score_order(o, w or weather(5), NOW)}


# ---------- scoring ----------

def test_formula_max():
    s = score_order(order(urgency="tonight", hours=12), weather(0), NOW)
    assert s["score"] == 100 and s["band"] == "High"


def test_tonight_beats_week():
    assert score_order(order(urgency="tonight"), weather(5), NOW)["score"] > \
        score_order(order(urgency="week"), weather(5), NOW)["score"]


def test_colder_city_scores_higher():
    assert score_order(order(), weather(1), NOW)["score"] > score_order(order(), weather(15), NOW)["score"]


def test_waiting_capped():
    assert score_order(order(hours=200), weather(5), NOW)["factors"]["waiting"] == 1.0


def test_stale_weather_half_and_missing_zero():
    fresh = score_order(order(), weather(0, 1), NOW)["factors"]["exposure"]
    stale = score_order(order(), weather(0, 5), NOW)
    assert stale["factors"]["exposure"] == fresh / 2 and stale["weatherStatus"] == "stale"
    missing = score_order(order(), None, NOW)
    assert missing["factors"]["exposure"] == 0 and missing["weatherStatus"] == "missing"


def test_unmet_uses_all_lines():
    o = order(lines=[{"itemType": "blanket", "qty": 6, "allocated": 6}, {"itemType": "foodpack", "qty": 4, "allocated": 0}])
    assert score_order(o, weather(5), NOW)["factors"]["unmet"] == 0.4


def test_override():
    s = score_order(order(priorityOverride={"band": "High", "reason": "infant"}), weather(15), NOW)
    assert s["effectiveBand"] == "High" and any("infant" in r for r in s["reasons"])


def test_bands_and_risk_levels():
    assert (band_for(39), band_for(40), band_for(70)) == ("Normal", "Elevated", "High")
    assert risk_level(weather(1), NOW)[0] == "Critical"
    assert risk_level(weather(6), NOW)[0] == "High"
    assert risk_level(weather(10), NOW)[0] == "Moderate"
    assert risk_level(weather(16), NOW)[0] == "Low"
    assert risk_level(None, NOW) == (None, "missing")
    assert risk_level(weather(1, 5), NOW) == ("Critical", "stale")


# ---------- allocation ----------

def inv(**stock):
    return [{"itemType": k, "availableQty": v} for k, v in stock.items()]


def test_shortage_partial_never_over_allocates():
    a = scored(order("a", "tonight", lines=[{"itemType": "blanket", "qty": 30, "allocated": 0}]))
    b = scored(order("b", "week", lines=[{"itemType": "blanket", "qty": 30, "allocated": 0}]))
    p = plan_allocation([b, a], inv(blanket=40))
    got = {x["orderId"]: (x["changes"][0]["qty"], x["newStatus"]) for x in p["plans"]}
    assert got == {"a": (30, "ALLOCATED"), "b": (10, "PARTIAL")}
    assert p["remaining"]["blanket"] == 0
    assert p["unmet"][0]["orderId"] == "b" and p["unmet"][0]["short"] == 20


def test_multi_line_order():
    o = scored(order(lines=[{"itemType": "blanket", "qty": 5, "allocated": 0}, {"itemType": "firstaid", "qty": 2, "allocated": 0}]))
    p = plan_allocation([o], inv(blanket=10, firstaid=1))
    assert p["plans"][0]["newStatus"] == "PARTIAL"
    assert {c["itemType"]: c["qty"] for c in p["plans"][0]["changes"]} == {"blanket": 5, "firstaid": 1}


def test_partial_order_tops_up_later():
    o = scored(order(lines=[{"itemType": "blanket", "qty": 10, "allocated": 4}], status="PARTIAL"))
    p = plan_allocation([o], inv(blanket=50))
    assert p["plans"][0]["changes"] == [{"itemType": "blanket", "qty": 6}] and p["plans"][0]["newStatus"] == "ALLOCATED"


def test_excluded_and_dispatched_orders_skipped():
    a, b = scored(order("a")), scored(order("b", status="ASSIGNED"))
    assert plan_allocation([a, b], inv(blanket=100), exclude=["a"])["plans"] == []


def test_tie_break_oldest_first():
    p = plan_allocation([scored(order("new", hours=20)), scored(order("old", hours=30))], inv(blanket=10))
    assert [x["orderId"] for x in p["plans"]] == ["old"]


def test_partners_only_for_fully_allocated_one_each():
    plans = plan_allocation([scored(order("a", "tonight")), scored(order("b", "soon")), scored(order("c"))],
                            inv(blanket=25))["plans"]
    partners = [{"partnerId": "p1", "name": "A", "availability": "available"},
                {"partnerId": "p2", "name": "B", "availability": "available", "activeOrderId": "x"},
                {"partnerId": "p3", "name": "C", "availability": "off duty"},
                {"partnerId": "p4", "name": "D", "availability": "available"}]
    assign_partners(plans, partners)
    got = {p["orderId"]: (p["newStatus"], p["partnerId"]) for p in plans}
    assert got == {"a": ("ALLOCATED", "p1"), "b": ("ALLOCATED", "p4"), "c": ("PARTIAL", None)}
