# WinterShield: writeup

## Who it's for
- **People who need winter help**: families without heating, people sleeping outdoors, night shelters, community schools, and the volunteers who ask on their behalf.
- **A relief organisation** with 42 branches across 4 regions (North, East, West, South) that hand out blankets, warm clothes, food packs and first-aid kits, and the **main admin** who runs it.

## Why they'd use it this season
December and January bring cold waves across North India. Shimla and Srinagar drop below freezing, and Delhi, Amritsar and Lucknow can feel close to 3–5 °C at night. Demand spikes in many cities at once, but each branch has limited stock and a few delivery partners. Requests usually arrive through calls and WhatsApp, so the most urgent ones get lost, stock is promised twice, and nobody knows whether help actually arrived.

**With WinterShield:**
- **A customer** orders in under a minute: city (or their location, down to their area such as Kolathur in Chennai), name, items, number of people, how soon they need it, and a landmark. They see their priority score and follow live progress (*placed → reserved → partner assigned → on the way → delivered*) with a countdown, then tap **I Received My Order**. The order moves to their history with the confirmation time.
- **The system** sends each order to the branch nearest the customer, ranks every branch's queue by a score anyone can read (urgency 40 %, tonight's cold 25 %, waiting time 20 %, unmet share 15 %), reserves that branch's stock in that order, and gives each free partner the highest-priority order in its own branch. Trips are short because the nearest branch serves each area.
- **The main admin** sees all of India: total active, high-priority, waiting, being delivered, completed and available partners; one page per region with a dropdown of its branches, each with its own queue, partners, live deliveries and stock; a permanent completed-orders history; and an activity log per region.
- **Judges** can press **Start simulation** to watch 20 simulated orders across the 4 regions go to their nearest branches and get scored, ranked, assigned and delivered by simulated partners in under a minute, using the same backend logic as real orders. **Clear** removes only the simulated data.

## Where AWS fits
- **Cognito**: customer sign-up and verification; the main admin is invited by email. Only two account types.
- **API Gateway**: HTTP API with a Cognito JWT authorizer.
- **Lambda**: scoring, allocation, dispatch, the delivery engine, history and weather.
- **DynamoDB**: every stock reservation and status change is a conditional transaction. Stock can't go negative and a partner can't hold two deliveries. Completed orders are never deleted.
- **EventBridge Scheduler**: refreshes Open-Meteo weather for all 150 places every 30 minutes and runs the delivery engine every minute.
- **Amplify**: hosts the web app from GitHub.
- **AWS SAM**: deploys it all from one template.

Everything runs within the AWS Free Tier.

## Honest scope
Prototype rules, not a medical risk model. City-level weather. Delivery partners and trip times are simulated by the system; no GPS tracking. A customer's phone number and address are stored only for their own delivery and shown only to the main admin. Not an emergency service.

## Next
Partner mobile app with real GPS, route planning, SMS updates, multilingual ordering, shelter-bed availability, donor intake for restocking, and a pilot with a real NGO.
