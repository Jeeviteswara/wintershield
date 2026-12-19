"""Estimated road travel time from a region's hub to a customer's city.

There is no live routing or traffic here, so this is an estimate:
  road distance = straight-line distance x 1.25 (roads aren't straight), at least 10 km in the hub city itself
  time          = road distance / 50 km/h (a loaded relief van on Indian roads) + 20 min to load and hand over
Simulated orders don't use this: they keep a 10-15 s trip so a demo finishes in under a minute.
"""
import math

from catalog import CITY_BY_ID, REGIONS

ROAD_FACTOR = 1.25
AVG_SPEED_KMH = 50
HANDLING_MINUTES = 20
MIN_LOCAL_KM = 10
HUBS = {r["branchId"]: r for r in REGIONS}


def straight_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def estimate(city_id, region):
    """{'distanceKm': int, 'travelSeconds': int} from the region's hub to the city."""
    city, hub = CITY_BY_ID[city_id], HUBS[region]
    km = max(MIN_LOCAL_KM, straight_km(hub["lat"], hub["lon"], city["lat"], city["lon"]) * ROAD_FACTOR)
    seconds = km / AVG_SPEED_KMH * 3600 + HANDLING_MINUTES * 60
    return {"distanceKm": int(round(km)), "travelSeconds": int(round(seconds / 60) * 60)}


def describe(seconds):
    """3600*9+1800 -> '9 h 30 min'; 1500 -> '25 min'; 12 -> '12 s'."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min"
