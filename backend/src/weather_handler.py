"""Fetch current temperature per zone from Open-Meteo (free, no API key).

Runs every 30 minutes from EventBridge Scheduler, and on POST /weather/refresh.
Stores source + observation time so the UI can show freshness. If a fetch
fails, the zone keeps its old reading, which will then show as stale - we
never invent a current value.
"""
import json
import urllib.request

import db

SOURCE = "Open-Meteo"
URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
       "&current=temperature_2m,wind_speed_10m&timezone=GMT")


def fetch(lat, lon):
    with urllib.request.urlopen(URL.format(lat=lat, lon=lon), timeout=8) as r:
        current = json.loads(r.read())["current"]
    return {
        "tempC": float(current["temperature_2m"]),
        "windKmh": float(current.get("wind_speed_10m", 0)),
        "observedAt": current["time"] + "Z",   # Open-Meteo returns GMT without a zone suffix
        "retrievedAt": db.now_iso(),
        "source": SOURCE,
    }


def refresh_all():
    results = []
    for zone in db.scan_all("zones"):
        try:
            weather = fetch(zone["lat"], zone["lon"])
            db.table("zones").update_item(
                Key={"zoneId": zone["zoneId"]},
                UpdateExpression="SET weather = :w",
                ExpressionAttributeValues={":w": db.to_ddb(weather)})
            results.append({"zoneId": zone["zoneId"], "ok": True, "tempC": weather["tempC"]})
        except Exception as e:
            print("weather fetch failed", zone["zoneId"], repr(e))
            results.append({"zoneId": zone["zoneId"], "ok": False})
    return results


def http_refresh(_event):
    return 200, {"results": refresh_all()}


_http = db.handle({"POST /weather/refresh": http_refresh})


def handler(event, context):
    if "routeKey" in event:          # called through API Gateway
        return _http(event, context)
    return {"results": refresh_all()}  # called by EventBridge Scheduler
