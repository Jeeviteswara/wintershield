"""Regions (branches), the cities each one serves, items and opening stock.

India is split into 4 regional branches. A customer picks their city, and the order
goes to that city's regional branch. Orders are prioritised only against other orders
in the same region, using the live weather of each order's own city.
"""

REGIONS = [
    {"branchId": "north", "name": "North", "hub": "Delhi", "lat": 28.61, "lon": 77.21, "color": "#2563eb"},
    {"branchId": "east", "name": "East", "hub": "Kolkata", "lat": 22.57, "lon": 88.36, "color": "#7c3aed"},
    {"branchId": "west", "name": "West", "hub": "Mumbai", "lat": 19.08, "lon": 72.88, "color": "#d97706"},
    {"branchId": "south", "name": "South", "hub": "Bengaluru", "lat": 12.97, "lon": 77.59, "color": "#059669"},
]
REGION_IDS = {r["branchId"] for r in REGIONS}
REGION_NAMES = {r["branchId"]: r["name"] for r in REGIONS}

_C = {
    "north": [("delhi", "Delhi", "Delhi", 28.61, 77.21), ("chandigarh", "Chandigarh", "Chandigarh", 30.73, 76.78),
              ("shimla", "Shimla", "Himachal Pradesh", 31.10, 77.17), ("srinagar", "Srinagar", "Jammu & Kashmir", 34.08, 74.80),
              ("leh", "Leh", "Ladakh", 34.16, 77.58), ("jammu", "Jammu", "Jammu & Kashmir", 32.73, 74.86),
              ("dehradun", "Dehradun", "Uttarakhand", 30.32, 78.03), ("amritsar", "Amritsar", "Punjab", 31.63, 74.87),
              ("ludhiana", "Ludhiana", "Punjab", 30.90, 75.85), ("jaipur", "Jaipur", "Rajasthan", 26.91, 75.79),
              ("jodhpur", "Jodhpur", "Rajasthan", 26.24, 73.02), ("bikaner", "Bikaner", "Rajasthan", 28.02, 73.31),
              ("udaipur", "Udaipur", "Rajasthan", 24.58, 73.71), ("lucknow", "Lucknow", "Uttar Pradesh", 26.85, 80.95),
              ("kanpur", "Kanpur", "Uttar Pradesh", 26.45, 80.33), ("agra", "Agra", "Uttar Pradesh", 27.18, 78.01),
              ("varanasi", "Varanasi", "Uttar Pradesh", 25.32, 82.97), ("gorakhpur", "Gorakhpur", "Uttar Pradesh", 26.76, 83.37)],
    "east": [("kolkata", "Kolkata", "West Bengal", 22.57, 88.36), ("darjeeling", "Darjeeling", "West Bengal", 27.04, 88.26),
             ("patna", "Patna", "Bihar", 25.59, 85.14), ("gaya", "Gaya", "Bihar", 24.79, 85.00),
             ("ranchi", "Ranchi", "Jharkhand", 23.34, 85.31), ("bhubaneswar", "Bhubaneswar", "Odisha", 20.30, 85.82),
             ("guwahati", "Guwahati", "Assam", 26.14, 91.74), ("shillong", "Shillong", "Meghalaya", 25.57, 91.88),
             ("gangtok", "Gangtok", "Sikkim", 27.33, 88.61), ("itanagar", "Itanagar", "Arunachal Pradesh", 27.08, 93.60),
             ("kohima", "Kohima", "Nagaland", 25.67, 94.11), ("imphal", "Imphal", "Manipur", 24.82, 93.94),
             ("aizawl", "Aizawl", "Mizoram", 23.73, 92.72), ("agartala", "Agartala", "Tripura", 23.83, 91.29),
             ("portblair", "Port Blair", "Andaman & Nicobar", 11.62, 92.73)],
    "west": [("mumbai", "Mumbai", "Maharashtra", 19.08, 72.88), ("pune", "Pune", "Maharashtra", 18.52, 73.86),
             ("nagpur", "Nagpur", "Maharashtra", 21.15, 79.09), ("aurangabad", "Aurangabad", "Maharashtra", 19.88, 75.34),
             ("ahmedabad", "Ahmedabad", "Gujarat", 23.02, 72.57), ("bhuj", "Bhuj", "Gujarat", 23.25, 69.67),
             ("panaji", "Panaji", "Goa", 15.49, 73.83), ("bhopal", "Bhopal", "Madhya Pradesh", 23.26, 77.41),
             ("indore", "Indore", "Madhya Pradesh", 22.72, 75.86), ("gwalior", "Gwalior", "Madhya Pradesh", 26.22, 78.18),
             ("jabalpur", "Jabalpur", "Madhya Pradesh", 23.18, 79.99), ("raipur", "Raipur", "Chhattisgarh", 21.25, 81.63)],
    "south": [("bengaluru", "Bengaluru", "Karnataka", 12.97, 77.59), ("hubballi", "Hubballi", "Karnataka", 15.36, 75.12),
              ("chennai", "Chennai", "Tamil Nadu", 13.08, 80.27), ("madurai", "Madurai", "Tamil Nadu", 9.93, 78.12),
              ("hyderabad", "Hyderabad", "Telangana", 17.39, 78.49), ("visakhapatnam", "Visakhapatnam", "Andhra Pradesh", 17.69, 83.22),
              ("vijayawada", "Vijayawada", "Andhra Pradesh", 16.51, 80.65), ("kochi", "Kochi", "Kerala", 9.93, 76.27),
              ("thiruvananthapuram", "Thiruvananthapuram", "Kerala", 8.52, 76.94)],
}
CITIES = [{"cityId": cid, "name": n, "state": s, "lat": la, "lon": lo, "region": r}
          for r, rows in _C.items() for cid, n, s, la, lo in rows]
CITY_BY_ID = {c["cityId"]: c for c in CITIES}

ITEMS = [
    {"itemType": "blanket", "label": "Blankets", "group": "Warmth"},
    {"itemType": "warmclothes", "label": "Warm clothes", "group": "Warmth"},
    {"itemType": "foodpack", "label": "Food packs", "group": "Food"},
    {"itemType": "firstaid", "label": "First-aid kits", "group": "Health"},
]
ITEM_TYPES = {i["itemType"] for i in ITEMS}
ITEM_LABELS = {i["itemType"]: i["label"] for i in ITEMS}

OPENING_STOCK = {"blanket": 400, "warmclothes": 250, "foodpack": 300, "firstaid": 150}

# Fixed delivery partners. They belong permanently to their region; the system assigns them.
REAL_PARTNERS = {
    "north": ["Rajesh Kumar", "Priya Sharma", "Gurpreet Singh"],
    "east": ["Subhash Das", "Ananya Bose", "Ravi Prasad"],
    "west": ["Sachin Patil", "Neha Joshi", "Imran Shaikh"],
    "south": ["Karthik Reddy", "Lakshmi Iyer", "Joseph Mathew"],
}
SIM_PARTNERS = {
    "north": ["Vikram Chauhan", "Pooja Rawat", "Harjeet Gill"],
    "east": ["Sourav Ghosh", "Rupa Mahato", "Biswajit Roy"],
    "west": ["Aditya Kulkarni", "Sneha Desai", "Faisal Khan"],
    "south": ["Arun Kumar", "Divya Nair", "Suresh Babu"],
}

GRID_ID = "_map"
