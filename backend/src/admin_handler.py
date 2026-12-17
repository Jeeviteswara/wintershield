"""POST /admin/reset  (header x-demo-key) - wipe all tables and load fresh demo data.

Use it before recording the demo video so every take starts from the same state.
"""
import hmac
import os

import db
import seed_data
from weather_handler import refresh_all


def reset(event):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    expected = os.environ.get("DEMO_KEY", "")
    if not expected or not hmac.compare_digest(headers.get("x-demo-key", ""), expected):
        return 403, {"error": "Wrong demo key"}

    for name, key in db.TABLE_KEYS.items():
        t = db.table(name)
        with t.batch_writer() as batch:
            for item in db.scan_all(name):
                batch.delete_item(Key={key: item[key]})

    data = seed_data.build()
    for name in ("zones", "inventory", "volunteers", "requests"):
        with db.table(name).batch_writer() as batch:
            for item in data[name]:
                batch.put_item(Item=db.to_ddb(item))
    db.table("activity").put_item(Item=db.to_ddb(db.activity_item(
        "demo_reset", "all", "Demo data loaded (fictional requests and volunteers)", actor="admin")))

    weather = refresh_all()
    return 200, {"seeded": {k: len(v) for k, v in data.items()}, "weather": weather}


handler = db.handle({"POST /admin/reset": reset})
