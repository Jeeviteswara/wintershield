"""Builds scored, status-annotated views of the data (shared by handlers)."""
from datetime import datetime, timezone

from scoring import derive_status, parse_iso, score_request, STALE_AFTER_MINUTES


def enrich_requests(requests, zones, now=None):
    now = now or datetime.now(timezone.utc)
    weather = {z["zoneId"]: z.get("weather") for z in zones}
    out = []
    for r in requests:
        status = derive_status(r)
        scored = score_request(r, weather.get(r["zoneId"]), now)
        out.append({**r, **scored, "status": status})
    return out


def enrich_zones(zones, now=None):
    now = now or datetime.now(timezone.utc)
    out = []
    for z in zones:
        w = z.get("weather")
        if w and w.get("observedAt"):
            age = (now - parse_iso(w["observedAt"])).total_seconds() / 60
            freshness = "stale" if age > STALE_AFTER_MINUTES else "fresh"
            out.append({**z, "weatherAgeMinutes": round(age), "weatherFreshness": freshness})
        else:
            out.append({**z, "weatherAgeMinutes": None, "weatherFreshness": "missing"})
    return sorted(out, key=lambda z: z["zoneId"])
