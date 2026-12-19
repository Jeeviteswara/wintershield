"""GET /public/branches - regions, every city's live weather and risk, and the item catalog (no sign-in)."""
from datetime import datetime, timezone

import db
from catalog import BRANCHES, ITEMS, REGIONS, STATE_REGION
from orders import branch_public, cities_public
from weather_handler import get_grid


def branches(_event):
    now = datetime.now(timezone.utc)
    grid = get_grid()
    stored = {b["branchId"]: b for b in db.branches()}
    regions = [{**r, **branch_public(stored.get(r["branchId"], r), now)} for r in REGIONS]
    return 200, {"regions": regions, "cities": cities_public(grid, now), "items": ITEMS, "map": grid, "stateRegions": STATE_REGION,
                 "branches": [{k: b[k] for k in ("branchId", "region", "cityId", "name", "lat", "lon")} for b in BRANCHES],
                 "generatedAt": db.now_iso()}


handler = db.handle({"GET /public/branches": branches})
