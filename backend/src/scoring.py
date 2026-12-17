"""WinterShield priority scoring (prototype).

PriorityScore = 100 x (0.40*U + 0.25*E + 0.20*W + 0.15*N), each factor in 0..1.

These weights are starting values for a software workflow, not a validated
public-health model. Coordinators can override the band with a reason.
Pure functions only - no AWS calls - so this module is unit-tested directly.
"""
from datetime import datetime, timezone

URGENCY = {"routine": 0.2, "soon": 0.6, "urgent": 1.0}
WEIGHTS = {"urgency": 0.40, "exposure": 0.25, "waiting": 0.20, "unmet": 0.15}

WAIT_CAP_HOURS = 12.0       # waiting factor reaches 1.0 after 12 hours
STALE_AFTER_MINUTES = 180   # weather older than 3h counts at half weight
WARM_C = 20.0               # at or above this temperature, exposure = 0
COLD_C = 0.0                # at or below this temperature, exposure = 1

BANDS = [(70, "High"), (40, "Elevated"), (0, "Normal")]
BAND_RANK = {"High": 3, "Elevated": 2, "Normal": 1}


def parse_iso(value):
    """Parse ISO-8601; a value without a zone is treated as UTC."""
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def band_for(score):
    for threshold, name in BANDS:
        if score >= threshold:
            return name
    return "Normal"


def exposure_from_weather(weather, now):
    """Return (factor, status, reason). Never treats stale data as current."""
    if not weather or weather.get("tempC") is None or not weather.get("observedAt"):
        return 0.0, "missing", "Weather unavailable (not counted)"
    temp = float(weather["tempC"])
    raw = clamp((WARM_C - temp) / (WARM_C - COLD_C))
    age_min = max(0.0, (now - parse_iso(weather["observedAt"])).total_seconds() / 60)
    if age_min > STALE_AFTER_MINUTES:
        return raw * 0.5, "stale", f"Weather {temp:.1f}°C is {age_min / 60:.0f}h old (half weight)"
    return raw, "fresh", f"Zone at {temp:.1f}°C"


def score_request(req, weather, now=None):
    """Score one request. `req` needs urgency, createdAt, qtyRequested, qtyAllocated."""
    now = now or datetime.now(timezone.utc)
    urgency = req.get("urgency", "routine")
    u = URGENCY.get(urgency, URGENCY["routine"])
    e, weather_status, weather_reason = exposure_from_weather(weather, now)
    hours = max(0.0, (now - parse_iso(req["createdAt"])).total_seconds() / 3600)
    w = clamp(hours / WAIT_CAP_HOURS)
    requested = max(1, int(req.get("qtyRequested", 1)))
    allocated = int(req.get("qtyAllocated", 0))
    unmet_qty = max(0, requested - allocated)
    n = unmet_qty / requested

    score = round(100 * (WEIGHTS["urgency"] * u + WEIGHTS["exposure"] * e
                         + WEIGHTS["waiting"] * w + WEIGHTS["unmet"] * n))
    band = band_for(score)

    reasons = [f"Marked {urgency}", weather_reason, f"Waiting {hours:.1f}h"]
    if unmet_qty:
        reasons.append(f"{unmet_qty} of {requested} still unmet")
    else:
        reasons.append("Fully allocated")

    override = req.get("priorityOverride")
    effective_band = band
    if override and override.get("band") in BAND_RANK:
        effective_band = override["band"]
        reasons.append(f"Coordinator set {effective_band}: {override.get('reason', '')}")

    return {
        "score": score,
        "band": band,
        "effectiveBand": effective_band,
        "factors": {"urgency": round(u, 2), "exposure": round(e, 2),
                    "waiting": round(w, 2), "unmet": round(n, 2)},
        "weatherStatus": weather_status,
        "reasons": reasons,
        "waitingHours": round(hours, 1),
    }


def derive_status(req):
    """Status comes from the quantity ledger, so it can't drift out of sync."""
    if req.get("cancelled"):
        return "Cancelled"
    requested = int(req.get("qtyRequested", 0))
    allocated = int(req.get("qtyAllocated", 0))
    delivered = int(req.get("qtyDelivered", 0))
    if requested and delivered >= requested:
        return "Delivered"
    if allocated >= requested:
        return "Allocated"
    if allocated > 0:
        return "Partial"
    return "Open"
