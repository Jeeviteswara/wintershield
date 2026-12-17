# ❄ WinterShield

**WinterShield turns scattered winter relief requests into explainable priorities, fair allocation of limited supplies, and trackable volunteer deliveries.**

Built for the Winter Hackathon (theme: make winter easier for someone). See [`docs/WRITEUP.md`](docs/WRITEUP.md) for who it's for and why they'd use it this season.

> Demo video: _add link here_ · Live app: _add Amplify URL here_

---

## What it does

1. **Collect.** A requester or coordinator submits a request: zone, item, quantity, urgency, short description.
2. **Prioritise.** Each request gets a 0–100 score with visible reasons:
   `Score = 100 × (0.40 urgency + 0.25 cold exposure + 0.20 waiting time + 0.15 unmet need)`
   Cold exposure comes from **live Open-Meteo temperature** for the zone. Stale readings count at half weight, and missing readings count as zero, so a stale value is never shown as current.
3. **Allocate.** *Preview allocation* suggests who gets what, in priority order, never exceeding stock. Shortfalls are shown as unmet demand. *Confirm* reserves stock in a **DynamoDB transaction** that re-checks the stock, so two coordinators can't spend the same blankets.
4. **Deliver.** Each reservation becomes a task with at most one active volunteer: Assigned → In Progress → Delivered. Delivery moves stock from *reserved* to *delivered*. Every change is written to an activity log.

**A human decides.** Coordinators can override any priority (with a recorded reason), and nothing is reserved until they confirm.

## Architecture

```
React (Vite) on AWS Amplify Hosting
        │ HTTPS
Amazon API Gateway (HTTP API)
        │
AWS Lambda (Python 3.12, arm64)
  read_handler      GET  /dashboard
  requests_handler  POST /requests, PATCH /requests/{id}
  allocate_handler  POST /allocate          ← transactional stock reservation
  tasks_handler     GET  /tasks, PATCH /tasks/{id}
  weather_handler   POST /weather/refresh   ← also every 30 min via EventBridge Scheduler
  admin_handler     POST /admin/reset       ← reload demo data (needs x-demo-key)
        │
Amazon DynamoDB: zones · requests · inventory · volunteers · tasks · activity
        │
Open-Meteo API (external, free, no key): current temperature per zone
```

| AWS service | Used for |
|---|---|
| AWS Amplify Hosting | Builds and hosts the frontend from GitHub |
| Amazon API Gateway | HTTP API routes with CORS |
| AWS Lambda | All business logic: scoring, allocation, task state changes, weather |
| Amazon DynamoDB | All data; `TransactWriteItems` with condition checks for stock and volunteer safety |
| Amazon EventBridge Scheduler | Weather refresh every 30 minutes |
| AWS SAM | Infrastructure as code and deployment (`backend/template.yaml`) |
| IAM / CloudWatch Logs | Least-privilege role per function, plus logs |

**Cost:** DynamoDB tables use 2 RCU / 2 WCU each (12/12 total, inside the 25/25 always-free tier). Lambda and EventBridge usage is far below the free limits. API Gateway and Amplify cost cents and are covered by Free Tier credits.

## Repository layout

```
backend/
  template.yaml          SAM template (API, 6 Lambdas, 6 tables, schedule)
  src/                   Lambda code (pure logic in scoring.py / allocation.py)
  tests/                 pytest unit tests for scoring and allocation
frontend/                React + Vite app (Coordinator, Request help, Volunteer views)
amplify.yml              Amplify build settings (monorepo, appRoot = frontend)
docs/WRITEUP.md          Submission writeup
```

## Run it

### Prerequisites
Python 3.12+, Node.js 20+, Git, [AWS CLI](https://aws.amazon.com/cli/), [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html), and an AWS account with credentials configured (`aws configure` or `aws login`).

### 1. Tests
```bash
cd backend
pip install pytest
python -m pytest -q
```

### 2. Deploy the backend
```bash
cd backend
sam build
sam deploy --guided        # stack name: wintershield, region: ap-south-1, DemoKey: any secret (8+ chars)
```
Copy the **ApiUrl** output.

### 3. Load demo data
```bash
curl -X POST "<ApiUrl>/admin/reset" -H "x-demo-key: <your DemoKey>"
```
(or use **Reset demo data** in the Activity panel)

### 4. Run the frontend locally
```bash
cd frontend
cp .env.example .env       # then set VITE_API_URL=<ApiUrl>
npm install
npm run dev
```

### 5. Host it on Amplify
AWS Console → Amplify → *Create new app* → GitHub → this repo. Amplify reads `amplify.yml` from the repo root. Add the environment variable `VITE_API_URL=<ApiUrl>` and deploy.

## Test scenarios (from the proposal)

| Scenario | Expected | Where to see it |
|---|---|---|
| Urgent request in a cold zone vs routine | Higher score | Queue score + factor bars |
| Old vs new request, same urgency | Older gets a waiting bonus (capped at 12h) | `Waiting Xh` reason |
| Not enough blankets | Partial allocation; remainder shown as unmet | Allocation preview + "short" badge |
| Two allocations for the same stock | Second is rejected by the DynamoDB condition | Result = `conflict` |
| Volunteer already has a task | Not given a second one | Allocation suggests others / task stays unassigned |
| Missing or stale weather | Labelled, counted as 0 or half | Zone badge + reason text |
| Delivery marked complete | Task Delivered, stock reserved → delivered, log entry | Inventory bar + activity |

Unit tests for the scoring and allocation rules: `backend/tests/test_scoring_allocation.py`.

## Limitations (honest scope)

* Prototype priority score, not a validated public-health model. Weights are starting values.
* Zone-level weather from a public feed. It is not street-level.
* Demo data is fictional. No authentication in the MVP (role tabs instead).
* No route planning. Volunteers should follow local safety procedures.
* WinterShield is a coordination aid, **not** an emergency service.

## Clean up
```bash
cd backend && sam delete
```
Then delete the Amplify app in the console.
