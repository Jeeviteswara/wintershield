# WinterShield: writeup

## Who it's for
Small relief groups that hand out blankets, jackets and warm kits during cold spells: NGO coordinators, night-shelter and community-centre staff, and the volunteers who do the deliveries.

## Why they'd use it this season
In a north-Indian cold wave, requests pour in from many neighbourhoods at once, through phone calls, WhatsApp and word of mouth. Supplies and volunteers are limited. Coordinators juggle all of this in their heads or in a spreadsheet. Requests get missed, two volunteers go to the same place, and people are promised blankets that are already gone.

WinterShield gives the coordinator one screen that:

* **ranks every request with reasons you can read**: "Marked urgent · Zone at 6.2°C · Waiting 3.0h · 20 of 20 still unmet",
* **uses live temperature** for each area (Open-Meteo), and labels old readings as stale instead of pretending they're current,
* **splits limited stock fairly**: highest priority first, never more than you have, and shortfalls shown honestly as unmet demand,
* **turns each allocation into a volunteer task** that the volunteer updates from their phone: started, then delivered.

The coordinator always has the final say. Any priority can be overridden with a reason, and nothing is reserved until they confirm.

## Where AWS fits
* **Lambda** runs all the logic: scoring, allocation, task changes, weather.
* **DynamoDB** stores everything. Its transactions with condition checks guarantee stock never goes negative and a volunteer never gets two active tasks, even if two coordinators click at the same moment.
* **API Gateway** exposes the HTTP API.
* **EventBridge Scheduler** refreshes weather every 30 minutes.
* **Amplify** hosts the web app straight from GitHub.
* **AWS SAM** defines and deploys the whole backend from one template.

All of it runs within the AWS Free Tier.

## What it is not
A prototype decision-support tool. The score is a transparent workflow rule, not a medical risk model. The demo uses fictional people and requests. It does not replace emergency services or official weather warnings.

## What's next
Real shelter capacity, sign-in for coordinators and volunteers (Cognito), multilingual request intake, route planning, and a pilot with a local NGO.
