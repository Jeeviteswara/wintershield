"""Estimated travel time from a branch to the customer.

There is no live routing or traffic here, so this is an estimate:
  road distance = straight-line distance x 1.25 (roads aren't straight), at least 2 km
  speed         = 25 km/h for the first 40 km (city roads), 50 km/h after that (highway)
  time          = driving time + 20 min to load at the branch and hand over
The origin is the customer's branch: a fixed spot inside a major city of their region.
Orders placed before branches existed start from their region's hub.
Simulated orders don't use this: they keep a 10-15 s trip so a demo finishes in under a minute.
"""
import math

from catalog import BRANCH_BY_ID, CITY_BY_ID, REGIONS

ROAD_FACTOR = 1.25
CITY_KM, CITY_KMH, HIGHWAY_KMH = 40, 25, 50
HANDLING_MINUTES = 20
MIN_KM = 2
_HUBS = {r["branchId"]: r for r in REGIONS}


def straight_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def origin(branch_id):
    b = BRANCH_BY_ID.get(branch_id) or _HUBS[branch_id]
    return b["lat"], b["lon"]


def estimate(branch_id, lat, lon):
    """{'distanceKm': int, 'travelSeconds': int} from the branch to a point."""
    olat, olon = origin(branch_id)
    km = max(MIN_KM, straight_km(olat, olon, lat, lon) * ROAD_FACTOR)
    hours = min(km, CITY_KM) / CITY_KMH + max(0, km - CITY_KM) / HIGHWAY_KMH
    return {"distanceKm": int(round(km)), "travelSeconds": int(round((hours * 60 + HANDLING_MINUTES)) * 60)}


def estimate_for_order(order):
    if order.get("localityLat") is not None and order.get("localityLon") is not None:
        lat, lon = float(order["localityLat"]), float(order["localityLon"])
    else:
        c = CITY_BY_ID[order["cityId"]]
        lat, lon = c["lat"], c["lon"]
    return estimate(order["branchId"], lat, lon)


def describe(seconds):
    """3600*9+1800 -> '9 h 30 min'; 1500 -> '25 min'; 12 -> '12 s'."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min"
