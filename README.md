# ❄ WinterShield

**A winter relief network for India. People order blankets, warm clothes, food packs and first-aid kits, and their order is handled only by their own region (North, East, West or South). Each region ranks its orders by a priority score that uses each city's live cold, and the system gives every free delivery partner the highest-priority order automatically.**

> Live app: _add Amplify URL_ · Demo video: _add link_ · Writeup: [`docs/WRITEUP.md`](docs/WRITEUP.md)

## Who uses it

There are only two kinds of account.

| Role | Signs in with | Can do |
|---|---|---|
| **Customer** | Self sign-up (email + code) | Pick a city, order items, follow live delivery progress, tap **I Received My Order**, **cancel within 1 hour** of placing (until delivered: stock goes back, the partner moves on), see **Active orders** and **Order history**. Sees **only their own** orders. |
| **Main admin** | Invited by email (`role: admin`) | Overall stats; a page per region (priority stack, partners, active deliveries, stock, activity); delivery partners; completed-orders history (kept permanently); activity by region; India map; the live simulation. |

**Delivery partners don't sign in.** Each region has 3 fixed partners (created by `/admin/setup`) that the system manages: a partner has at most one active delivery, and as soon as it is free it is given the highest-priority order in its own region that has stock reserved.

Roles are Cognito groups. The API Gateway JWT authorizer verifies every token, and each Lambda checks the role on the server. Regional limits are enforced in the backend: an order's region comes from its city, and only that region's partners can take it.

## How an order flows

```
Customer places order ─▶ scored (0–100) ─▶ stock reserved by priority (DynamoDB transaction)
   ├─ partner free in the region ─▶ ASSIGNED ─▶ ON_THE_WAY (after loading) ─▶ DELIVERED
   └─ all partners busy ─▶ waits; next free partner takes the highest-priority order
Customer: "I Received My Order" ─▶ COMPLETED (leaves the active lists, moves to history, kept forever)
```

The delivery engine (`delivery.py`) moves deliveries along whenever the app is open and also runs every minute on EventBridge Scheduler.

**Trip time for real orders** is estimated in `travel.py` from the distance between the region's hub and the customer's city: straight-line distance × 1.25 for roads (at least 10 km inside the hub city), at 50 km/h, plus 20 minutes to load and hand over. Examples: Bengaluru → Chennai about 7½ h, Delhi → Shimla about 7 h, inside Delhi about 30 min. It's an estimate; there's no live traffic or routing. The customer sees the estimate, a countdown and the expected arrival time. Simulated orders keep a time-compressed 10–15 s trip for the demo.

**Priority score** = 100 × (0.40 urgency + 0.25 cold exposure + 0.20 waiting time + 0.15 unmet share). Bands: 0–39 Normal, 40–69 Elevated, 70–100 High.

**Cold exposure / city risk** uses **tonight's lowest feels-like temperature** (next 12 h) from Open-Meteo, refreshed every 30 minutes: ≤2 °C Critical, ≤7 °C High, ≤12 °C Moderate, otherwise Low. Readings older than 3 h count at half weight. These are WinterShield workflow labels, not official IMD warnings.

**Regions and hubs:** North (Delhi, 18 cities), East (Kolkata, 15), West (Mumbai, 12), South (Bengaluru, 9). That's 54 cities, each in exactly one region.

**Items:** Blankets, Warm clothes, Food packs, First-aid kits.

## Live simulation (for judges)

On the main admin's **All regions** page, **Start simulation** creates 5 simulated customers per region (20 orders, different cities, urgencies, items and waiting times) and 3 simulated partners per region (12). The **real backend** scores, reserves stock, assigns, and delivers them: loading about 1.5 s, trip 10–15 s, then simulated receipt is confirmed automatically. Every order and partner is marked **SIM**. All 20 orders finish in about 35–45 seconds, and you can run it again.

**Clear** removes only simulated orders, simulated partners and simulation log entries, and puts their stock back. Simulated orders only ever go to simulated partners, so real customer orders, histories and partners are never touched.

## Architecture

| AWS service | Used for |
|---|---|
| **Amazon Cognito** | Customer sign-up, email verification, sign-in; `admin` group; admin invite |
| **Amazon API Gateway** (HTTP API) | REST routes with a Cognito JWT authorizer |
| **AWS Lambda** (Python 3.12, arm64) | `public`, `customer`, `hq` (overview, history, simulation, delivery engine), `weather`, `admin` |
| **Amazon DynamoDB** | regions, inventory, orders (indexes by customer and by region), partners, activity; `TransactWriteItems` with conditions so stock never goes negative and a partner never has two active deliveries |
| **Amazon EventBridge Scheduler** | Weather refresh every 30 min; delivery engine every minute |
| **AWS Amplify Hosting** | Builds and hosts the React app from GitHub |
| **AWS SAM** | Everything above in `backend/template.yaml` |

External: **Open-Meteo** (weather for all 54 cities in one call, no key) and **Leaflet** drawing India's district boundaries from [india-maps-data](https://github.com/udit-001/india-maps-data). There are no basemap tiles and no API keys.

**Cost:** DynamoDB runs on-demand. Cognito Lite, Lambda and EventBridge are well inside their free tiers; API Gateway and Amplify cost cents.

## Run it

Prerequisites: Python 3.12, Node 20+, AWS CLI, SAM CLI, an AWS account (`aws configure`).

```bash
# 1. tests (no AWS needed: an in-memory DynamoDB stand-in runs the real handlers)
cd backend && pip install pytest && python -m pytest -q

# 2. deploy
sam build && sam deploy            # first time: sam deploy --guided  (DemoKey = an admin secret)

# 3. create the 4 regions, stock and fixed partners, fetch weather (safe to re-run; never deletes orders)
curl -X POST "<ApiUrl>/admin/setup" -H "x-demo-key: <DemoKey>" -H "content-type: application/json" -d "{}"

# 4. invite the main admin (they get an email with a temporary password)
curl -X POST "<ApiUrl>/admin/staff" -H "x-demo-key: <DemoKey>" -H "content-type: application/json" \
     -d '{"email":"you@example.com","name":"Your Name"}'

# 5. frontend
cd ../frontend
#   .env:  VITE_API_URL=<ApiUrl>  VITE_COGNITO_REGION=ap-south-1  VITE_COGNITO_CLIENT_ID=<UserPoolClientId>
npm install && npm run dev
```

Customers sign up in the app.

## What the tests cover

`backend/tests/test_flow.py` runs the real Lambda handlers against an in-memory DynamoDB (`tests/fakes/boto3`), with a fake clock instead of waiting:
order placement and validation · city → region routing · score 0–100 and bands · automatic assignment of a same-region partner · regional restriction · highest-priority order dispatched first · delivery stages · real orders wait for the customer · "I Received My Order" → COMPLETED with timestamp · customer and admin history · customers only see their own orders · stock never negative · 20 simulated orders and 12 partners · no partner double-booked · clear removes only simulated data and restores stock · setup never deletes orders.
`test_logic.py` covers scoring, risk levels and allocation. Cognito sign-up and sign-in happen in the browser against Cognito and are tested by hand.

## Repository layout

```
backend/template.yaml     SAM: Cognito, HTTP API, 5 Lambdas, 5 tables, schedules
backend/src/              handlers + logic (scoring, allocation, dispatch, delivery, regions, catalog)
backend/tests/            pytest: pure logic + full workflows on an in-memory DynamoDB
frontend/                 React + Vite + Leaflet (sign-in, customer app, main admin app)
amplify.yml               Amplify build settings
docs/WRITEUP.md           submission writeup
```

## Limitations

* The priority score and risk levels are transparent workflow rules, not a validated health model.
* Weather is city-level, not street-level.
* Delivery partners and trip times are simulated by the system; there is no route planning or GPS. The customer confirms receipt.
* WinterShield is a coordination tool, **not** an emergency service. In an emergency, call 112.

## Clean up
`cd backend && sam delete`, then delete the Amplify app.
