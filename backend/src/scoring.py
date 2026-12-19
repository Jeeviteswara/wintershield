"""WinterShield priority scoring and city cold-risk levels (pure functions).

PriorityScore = 100 x (0.40*U + 0.25*E + 0.20*W + 0.15*N), each factor 0..1
  U  urgency the customer chose
  E  cold exposure: tonight's lowest feels-like temperature in the city
  W  waiting time, capped at 12 hours
  N  share of the ordered quantity not yet allocated

Weights are starting values for a workflow tool, not a validated health model.
Branch staff can override the band with a recorded reason.
"""
from datetime import datetime, timezone

URGENCY = {"week": 0.2, "soon": 0.6, "tonight": 1.0}
URGENCY_LABEL = {"week": "This week", "soon": "Within 2 days", "tonight": "Today / tonight"}
WEIGHTS = {"urgency": 0.40, "exposure": 0.25, "waiting": 0.20, "unmet": 0.15}

WAIT_CAP_HOURS = 12.0
STALE_AFTER_MINUTES = 180
WARM_C = 20.0   # feels-like at or above this -> exposure 0
COLD_C = 0.0    # feels-like at or below this -> exposure 1

BANDS = [(70, "High"), (40, "Elevated"), (0, "Normal")]
BAND_RANK = {"High": 3, "Elevated": 2, "Normal": 1}

# City risk level from tonight's lowest feels-like temperature (WinterShield's own
# workflow labels, not an official IMD classification).
RISK_LEVELS = [(2.0, "Critical"), (7.0, "High"), (12.0, "Moderate")]


def parse_iso(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def band_for(score):
    for threshold, name in BANDS:
        if score >= threshold:
            return name
    return "Normal"


def tonight_low(weather):
    if not weather:
        return None
    for key in ("minFeelsC", "feelsLikeC", "tempC"):
        if weather.get(key) is not None:
            return float(weather[key])
    return None


def weather_age_minutes(weather, now):
    if not weather or not weather.get("observedAt"):
        return None
    return max(0.0, (now - parse_iso(weather["observedAt"])).total_seconds() / 60)


def risk_level(weather, now=None):
    """Returns (level, freshness). level is None when there is no reading."""
    now = now or datetime.now(timezone.utc)
    low = tonight_low(weather)
    age = weather_age_minutes(weather, now)
    if low is None or age is None:
        return None, "missing"
    freshness = "stale" if age > STALE_AFTER_MINUTES else "fresh"
    for threshold, name in RISK_LEVELS:
        if low <= threshold:
            return name, freshness
    return "Low", freshness


def exposure_from_weather(weather, now):
    low = tonight_low(weather)
    age = weather_age_minutes(weather, now)
    if low is None or age is None:
        return 0.0, "missing", "Weather unavailable (not counted)"
    raw = clamp((WARM_C - low) / (WARM_C - COLD_C))
    if age > STALE_AFTER_MINUTES:
        return raw * 0.5, "stale", f"Tonight's low {low:.0f}°C, data {age / 60:.0f}h old (half weight)"
    return raw, "fresh", f"Tonight feels like {low:.0f}°C"


def quantities(order):
    lines = order.get("lines", [])
    ordered = sum(int(l["qty"]) for l in lines)
    allocated = sum(int(l.get("allocated", 0)) for l in lines)
    return ordered, allocated


def score_order(order, weather, now=None):
    now = now or datetime.now(timezone.utc)
    urgency = order.get("urgency", "week")
    u = URGENCY.get(urgency, URGENCY["week"])
    e, weather_status, weather_reason = exposure_from_weather(weather, now)
    hours = max(0.0, (now - parse_iso(order["createdAt"])).total_seconds() / 3600)
    w = clamp(hours / WAIT_CAP_HOURS)
    ordered, allocated = quantities(order)
    ordered = max(1, ordered)
    unmet = max(0, ordered - allocated)
    n = unmet / ordered

    score = round(100 * (WEIGHTS["urgency"] * u + WEIGHTS["exposure"] * e
                         + WEIGHTS["waiting"] * w + WEIGHTS["unmet"] * n))
    band = band_for(score)
    reasons = [URGENCY_LABEL.get(urgency, urgency), weather_reason, f"Waiting {hours:.1f}h",
               f"{unmet} of {ordered} items unmet" if unmet else "Fully allocated"]

    effective = band
    override = order.get("priorityOverride")
    if override and override.get("band") in BAND_RANK:
        effective = override["band"]
        reasons.append(f"Set to {effective} by branch: {override.get('reason', '')}")

    return {
        "score": score, "band": band, "effectiveBand": effective,
        "factors": {"urgency": round(u, 2), "exposure": round(e, 2), "waiting": round(w, 2), "unmet": round(n, 2)},
        "weatherStatus": weather_status, "reasons": reasons, "waitingHours": round(hours, 1),
    }
