"""Fictional demo data. Zone names are broad areas of Delhi NCR with approximate
coordinates (used only to fetch weather). All people and requests are made up."""
from datetime import datetime, timedelta, timezone


def _ago(now, hours):
    return (now - timedelta(hours=hours)).isoformat(timespec="seconds").replace("+00:00", "Z")


def build(now=None):
    now = now or datetime.now(timezone.utc)
    zones = [
        {"zoneId": "Z1", "name": "North Delhi", "lat": 28.70, "lon": 77.20, "active": True},
        {"zoneId": "Z2", "name": "Old Delhi", "lat": 28.65, "lon": 77.23, "active": True},
        {"zoneId": "Z3", "name": "East Delhi", "lat": 28.63, "lon": 77.30, "active": True},
        {"zoneId": "Z4", "name": "South Delhi", "lat": 28.52, "lon": 77.21, "active": True},
        {"zoneId": "Z5", "name": "Gurugram", "lat": 28.46, "lon": 77.03, "active": True},
    ]
    stamp = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    inventory = [
        {"itemType": "blanket", "label": "Blankets", "availableQty": 40, "reservedQty": 0, "deliveredQty": 0, "updatedAt": stamp},
        {"itemType": "jacket", "label": "Jackets", "availableQty": 15, "reservedQty": 0, "deliveredQty": 0, "updatedAt": stamp},
        {"itemType": "warmkit", "label": "Socks & gloves kits", "availableQty": 30, "reservedQty": 0, "deliveredQty": 0, "updatedAt": stamp},
    ]
    volunteers = [
        {"volunteerId": "V1", "displayName": "Aarav (demo)", "zoneId": "Z1", "availability": "available"},
        {"volunteerId": "V2", "displayName": "Meera (demo)", "zoneId": "Z2", "availability": "available"},
        {"volunteerId": "V3", "displayName": "Kabir (demo)", "zoneId": "Z3", "availability": "available"},
        {"volunteerId": "V4", "displayName": "Ishita (demo)", "zoneId": "Z4", "availability": "available"},
        {"volunteerId": "V5", "displayName": "Rohan (demo)", "zoneId": "Z5", "availability": "off duty"},
    ]
    raw = [
        # (id, zone, item, qty, urgency, hours ago, description)
        ("req-demo01", "Z2", "blanket", 20, "urgent", 3.0, "Night shelter near the railway station is over capacity"),
        ("req-demo02", "Z1", "blanket", 15, "soon", 6.0, "Families sleeping under the flyover"),
        ("req-demo03", "Z3", "jacket", 8, "urgent", 1.0, "Children at a community school have no winter jackets"),
        ("req-demo04", "Z4", "warmkit", 12, "routine", 9.0, "Older residents at a day-care centre"),
        ("req-demo05", "Z5", "blanket", 10, "routine", 2.0, "Construction workers' camp"),
        ("req-demo06", "Z2", "warmkit", 10, "soon", 4.0, "Rickshaw pullers who work through the night"),
        ("req-demo07", "Z3", "blanket", 12, "soon", 0.5, "Street vendors' cluster by the market"),
    ]
    requests = [
        {"requestId": rid, "zoneId": z, "itemType": item, "qtyRequested": qty, "qtyAllocated": 0,
         "qtyDelivered": 0, "urgency": urg, "description": desc, "requesterName": "Demo requester",
         "createdAt": _ago(now, h), "cancelled": False}
        for rid, z, item, qty, urg, h, desc in raw
    ]
    return {"zones": zones, "inventory": inventory, "volunteers": volunteers, "requests": requests}
