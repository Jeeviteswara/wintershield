"""Live weather for every branch city from Open-Meteo (free, no API key).

Stores the current reading plus the next 12 hours, so risk uses tonight's
lowest feels-like temperature. Runs every 30 minutes (EventBridge Scheduler).
A failed fetch keeps the old reading, which then shows as stale.
"""
import json
import urllib.request

import db
from catalog import CITIES, GRID_ID, REGION_IDS

SOURCE = "Open-Meteo"
URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
       "&current=temperature_2m,apparent_temperature,wind_speed_10m"
       "&hourly=temperature_2m,apparent_temperature&forecast_days=2&timezone=GMT")


def fetch(lat, lon):
    with urllib.request.urlopen(URL.format(lat=lat, lon=lon), timeout=8) as r:
        data = json.loads(r.read())
    cur, hourly = data["current"], data["hourly"]
    now_hour = cur["time"][:13]  # "2026-12-17T15"
    start = next((i for i, t in enumerate(hourly["time"]) if t[:13] >= now_hour), 0)
    idx = range(start, min(start + 13, len(hourly["time"])))
    forecast = [{"time": hourly["time"][i] + "Z", "tempC": hourly["temperature_2m"][i],
                 "feelsC": hourly["apparent_temperature"][i]} for i in idx]
    return {
        "tempC": float(cur["temperature_2m"]),
        "feelsLikeC": float(cur["apparent_temperature"]),
        "windKmh": float(cur.get("wind_speed_10m", 0)),
        "minTempC": float(min(f["tempC"] for f in forecast)),
        "minFeelsC": float(min(f["feelsC"] for f in forecast)),
        "forecast": [{k: (float(v) if isinstance(v, (int, float)) else v) for k, v in f.items()} for f in forecast],
        "observedAt": cur["time"] + "Z",
        "retrievedAt": db.now_iso(),
        "source": SOURCE,
    }


GRID_URL = ("https://api.open-meteo.com/v1/forecast?latitude={lats}&longitude={lons}"
            "&current=temperature_2m,apparent_temperature&hourly=apparent_temperature&forecast_days=2&timezone=GMT")


def refresh_grid():
    """One multi-location call for every city we serve (also colours the India map)."""
    pts = CITIES
    url = GRID_URL.format(lats=",".join(f"{c['lat']:.2f}" for c in pts), lons=",".join(f"{c['lon']:.2f}" for c in pts))
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.loads(r.read())
    if isinstance(data, dict):
        data = [data]
    out = []
    for c, d in zip(pts, data):
        cur, hourly = d["current"], d["hourly"]
        start = next((i for i, t in enumerate(hourly["time"]) if t[:13] >= cur["time"][:13]), 0)
        nxt = [v for v in hourly["apparent_temperature"][start:start + 13] if v is not None]
        out.append({"cityId": c["cityId"], "name": c["name"], "state": c["state"], "region": c["region"],
                    "lat": c["lat"], "lon": c["lon"], "tempC": float(cur["temperature_2m"]),
                    "minFeelsC": float(min(nxt)) if nxt else float(cur["apparent_temperature"])})
    db.put("branches", {"branchId": GRID_ID, "points": out, "observedAt": data[0]["current"]["time"] + "Z",
                        "retrievedAt": db.now_iso(), "source": SOURCE})
    return len(out)


def get_grid():
    return db.get("branches", branchId=GRID_ID)


def refresh_all():
    results = []
    # Hub weather for the 4 region records; branches use their city's reading from the map grid.
    branches = [b for b in db.branches() if b["branchId"] in REGION_IDS]
    try:
        results.append({"map": refresh_grid()})
    except Exception as e:
        print("map grid fetch failed", repr(e))
        results.append({"map": 0})
    for b in branches:
        try:
            w = fetch(b["lat"], b["lon"])
            db.table("branches").update_item(Key={"branchId": b["branchId"]}, UpdateExpression="SET weather = :w",
                                             ExpressionAttributeValues={":w": db.to_ddb(w)})
            results.append({"branchId": b["branchId"], "ok": True, "minFeelsC": w["minFeelsC"]})
        except Exception as e:
            print("weather fetch failed", b["branchId"], repr(e))
            results.append({"branchId": b["branchId"], "ok": False})
    return results


def handler(event, _context):
    return {"results": refresh_all()}
