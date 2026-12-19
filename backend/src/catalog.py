"""Regions, branches, the cities each region serves, items and opening stock.

India is split into 4 regions. Each region has several branches in its major cities; a branch has
its own stock, 3 delivery partners and its own priority queue. A customer's order goes to the
branch of their region that is nearest to them, using the live weather of the customer's city.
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
# 96 more towns (temperature points and places to order from), mostly in the cold north and north-east.
_MORE = {
    "north": [("gurugram", "Gurugram", "Haryana", 28.46, 77.03), ("faridabad", "Faridabad", "Haryana", 28.41, 77.32),
              ("hisar", "Hisar", "Haryana", 29.15, 75.72), ("panipat", "Panipat", "Haryana", 29.39, 76.97),
              ("ambala", "Ambala", "Haryana", 30.38, 76.78), ("jalandhar", "Jalandhar", "Punjab", 31.33, 75.58),
              ("patiala", "Patiala", "Punjab", 30.34, 76.39), ("bathinda", "Bathinda", "Punjab", 30.21, 74.95),
              ("pathankot", "Pathankot", "Punjab", 32.27, 75.65), ("manali", "Manali", "Himachal Pradesh", 32.24, 77.19),
              ("dharamshala", "Dharamshala", "Himachal Pradesh", 32.22, 76.32), ("kullu", "Kullu", "Himachal Pradesh", 31.96, 77.11),
              ("mandi", "Mandi", "Himachal Pradesh", 31.71, 76.93), ("keylong", "Keylong", "Himachal Pradesh", 32.57, 77.03),
              ("reckongpeo", "Reckong Peo", "Himachal Pradesh", 31.54, 78.27), ("gulmarg", "Gulmarg", "Jammu & Kashmir", 34.05, 74.38),
              ("anantnag", "Anantnag", "Jammu & Kashmir", 33.73, 75.15), ("baramulla", "Baramulla", "Jammu & Kashmir", 34.20, 74.34),
              ("kupwara", "Kupwara", "Jammu & Kashmir", 34.53, 74.26), ("udhampur", "Udhampur", "Jammu & Kashmir", 32.92, 75.14),
              ("kargil", "Kargil", "Ladakh", 34.56, 76.13), ("mussoorie", "Mussoorie", "Uttarakhand", 30.46, 78.07),
              ("nainital", "Nainital", "Uttarakhand", 29.38, 79.46), ("almora", "Almora", "Uttarakhand", 29.60, 79.66),
              ("haridwar", "Haridwar", "Uttarakhand", 29.95, 78.16), ("pithoragarh", "Pithoragarh", "Uttarakhand", 29.58, 80.22),
              ("joshimath", "Joshimath", "Uttarakhand", 30.56, 79.56), ("uttarkashi", "Uttarkashi", "Uttarakhand", 30.73, 78.45),
              ("meerut", "Meerut", "Uttar Pradesh", 28.98, 77.71), ("bareilly", "Bareilly", "Uttar Pradesh", 28.37, 79.43),
              ("prayagraj", "Prayagraj", "Uttar Pradesh", 25.44, 81.85), ("aligarh", "Aligarh", "Uttar Pradesh", 27.88, 78.08),
              ("jhansi", "Jhansi", "Uttar Pradesh", 25.45, 78.57), ("ajmer", "Ajmer", "Rajasthan", 26.45, 74.64),
              ("kota", "Kota", "Rajasthan", 25.18, 75.83), ("churu", "Churu", "Rajasthan", 28.30, 74.95)],
    "east": [("siliguri", "Siliguri", "West Bengal", 26.73, 88.40), ("asansol", "Asansol", "West Bengal", 23.68, 86.98),
             ("kalimpong", "Kalimpong", "West Bengal", 27.06, 88.47), ("malda", "Malda", "West Bengal", 25.01, 88.14),
             ("muzaffarpur", "Muzaffarpur", "Bihar", 26.12, 85.39), ("bhagalpur", "Bhagalpur", "Bihar", 25.24, 86.98),
             ("darbhanga", "Darbhanga", "Bihar", 26.15, 85.90), ("purnia", "Purnia", "Bihar", 25.78, 87.47),
             ("jamshedpur", "Jamshedpur", "Jharkhand", 22.80, 86.20), ("dhanbad", "Dhanbad", "Jharkhand", 23.80, 86.43),
             ("hazaribagh", "Hazaribagh", "Jharkhand", 23.99, 85.36), ("cuttack", "Cuttack", "Odisha", 20.46, 85.88),
             ("rourkela", "Rourkela", "Odisha", 22.26, 84.85), ("sambalpur", "Sambalpur", "Odisha", 21.47, 83.97),
             ("koraput", "Koraput", "Odisha", 18.81, 82.71), ("dibrugarh", "Dibrugarh", "Assam", 27.47, 94.91),
             ("silchar", "Silchar", "Assam", 24.83, 92.78), ("jorhat", "Jorhat", "Assam", 26.75, 94.20),
             ("tezpur", "Tezpur", "Assam", 26.63, 92.80), ("tawang", "Tawang", "Arunachal Pradesh", 27.59, 91.86),
             ("ziro", "Ziro", "Arunachal Pradesh", 27.55, 93.83), ("dimapur", "Dimapur", "Nagaland", 25.91, 93.73)],
    "west": [("nashik", "Nashik", "Maharashtra", 20.00, 73.79), ("kolhapur", "Kolhapur", "Maharashtra", 16.70, 74.24),
             ("solapur", "Solapur", "Maharashtra", 17.66, 75.91), ("amravati", "Amravati", "Maharashtra", 20.93, 77.75),
             ("mahabaleshwar", "Mahabaleshwar", "Maharashtra", 17.92, 73.66), ("surat", "Surat", "Gujarat", 21.17, 72.83),
             ("vadodara", "Vadodara", "Gujarat", 22.31, 73.18), ("rajkot", "Rajkot", "Gujarat", 22.30, 70.80),
             ("jamnagar", "Jamnagar", "Gujarat", 22.47, 70.06), ("bhavnagar", "Bhavnagar", "Gujarat", 21.76, 72.15),
             ("ujjain", "Ujjain", "Madhya Pradesh", 23.18, 75.78), ("sagar", "Sagar", "Madhya Pradesh", 23.84, 78.74),
             ("rewa", "Rewa", "Madhya Pradesh", 24.53, 81.30), ("pachmarhi", "Pachmarhi", "Madhya Pradesh", 22.47, 78.43),
             ("bilaspur", "Bilaspur", "Chhattisgarh", 22.08, 82.15), ("ambikapur", "Ambikapur", "Chhattisgarh", 23.12, 83.20),
             ("jagdalpur", "Jagdalpur", "Chhattisgarh", 19.07, 82.03), ("margao", "Margao", "Goa", 15.27, 73.96)],
    "south": [("mysuru", "Mysuru", "Karnataka", 12.30, 76.64), ("mangaluru", "Mangaluru", "Karnataka", 12.91, 74.86),
              ("belagavi", "Belagavi", "Karnataka", 15.85, 74.50), ("kalaburagi", "Kalaburagi", "Karnataka", 17.33, 76.83),
              ("madikeri", "Madikeri", "Karnataka", 12.42, 75.74), ("coimbatore", "Coimbatore", "Tamil Nadu", 11.02, 76.96),
              ("ooty", "Ooty", "Tamil Nadu", 11.41, 76.70), ("tiruchirappalli", "Tiruchirappalli", "Tamil Nadu", 10.79, 78.70),
              ("salem", "Salem", "Tamil Nadu", 11.66, 78.15), ("kodaikanal", "Kodaikanal", "Tamil Nadu", 10.24, 77.49),
              ("vellore", "Vellore", "Tamil Nadu", 12.92, 79.13), ("warangal", "Warangal", "Telangana", 17.97, 79.59),
              ("adilabad", "Adilabad", "Telangana", 19.66, 78.53), ("tirupati", "Tirupati", "Andhra Pradesh", 13.63, 79.42),
              ("kurnool", "Kurnool", "Andhra Pradesh", 15.83, 78.04), ("araku", "Araku Valley", "Andhra Pradesh", 18.33, 82.88),
              ("kozhikode", "Kozhikode", "Kerala", 11.25, 75.78), ("munnar", "Munnar", "Kerala", 10.09, 77.06),
              ("kalpetta", "Kalpetta (Wayanad)", "Kerala", 11.61, 76.08), ("puducherry", "Puducherry", "Puducherry", 11.94, 79.81)],
}
for _r, _rows in _MORE.items():
    _C[_r] = _C[_r] + _rows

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

GRID_ID = "_map"


# Every Indian state / union territory -> region. Used when a customer's location is in a town we don't list,
# so the order still goes to the right region (a Goa order always goes West).
STATE_REGION = {
    "delhi": "north", "haryana": "north", "punjab": "north", "chandigarh": "north", "himachal pradesh": "north",
    "jammu and kashmir": "north", "ladakh": "north", "uttarakhand": "north", "uttar pradesh": "north", "rajasthan": "north",
    "west bengal": "east", "bihar": "east", "jharkhand": "east", "odisha": "east", "assam": "east", "meghalaya": "east",
    "sikkim": "east", "arunachal pradesh": "east", "nagaland": "east", "manipur": "east", "mizoram": "east", "tripura": "east",
    "andaman and nicobar islands": "east", "andaman and nicobar": "east",
    "maharashtra": "west", "gujarat": "west", "goa": "west", "madhya pradesh": "west", "chhattisgarh": "west",
    "dadra and nagar haveli and daman and diu": "west", "dadra and nagar haveli": "west", "daman and diu": "west",
    "karnataka": "south", "tamil nadu": "south", "kerala": "south", "telangana": "south", "andhra pradesh": "south",
    "puducherry": "south", "pondicherry": "south", "lakshadweep": "south",
}
_STATE_PREFIXES = ("national capital territory of ", "nct of ", "state of ", "union territory of ")


def norm_state(name):
    s = " ".join(str(name or "").lower().replace("&", " and ").split())
    for p in _STATE_PREFIXES:
        if s.startswith(p):
            s = s[len(p):]
    return s


def region_for_state(name):
    return STATE_REGION.get(norm_state(name))


# ---------------------------------------------------------------------------------------------
# Branches. Each region has several branches in its major cities. A branch has its own stock,
# its own 3 delivery partners and its own priority queue. A customer's order goes to the branch
# nearest to them inside their region. Each branch sits at a fixed spot inside its city
# (a generated point 2-6 km from the city centre), not at the centre itself.
# ---------------------------------------------------------------------------------------------
import math as _math
import random as _random

BRANCH_CITIES = {  # the first ones in each list are the original 18 branches; the rest were added later
    "north": ["delhi", "chandigarh", "jaipur", "lucknow", "srinagar",
              "shimla", "dehradun", "jammu", "leh", "amritsar", "varanasi", "agra"],
    "east": ["kolkata", "patna", "bhubaneswar", "guwahati",
             "ranchi", "siliguri", "shillong", "imphal", "gangtok", "agartala"],
    "west": ["mumbai", "ahmedabad", "pune", "bhopal", "nagpur",
             "indore", "surat", "raipur", "jabalpur", "panaji"],
    "south": ["bengaluru", "chennai", "hyderabad", "kochi",
              "coimbatore", "madurai", "visakhapatnam", "vijayawada", "mysuru", "thiruvananthapuram"],
}
# Delivery partners: realistic full names, 6 per branch (3 real, 3 used only by the simulation).
_PEOPLE = {
    "north": ["Rajesh Kumar", "Priya Sharma", "Gurpreet Singh", "Vikram Chauhan", "Pooja Rawat", "Harjeet Gill",
              "Amit Verma", "Sunita Yadav", "Harpreet Kaur", "Manish Saxena", "Neelam Rana", "Jaspreet Sandhu",
              "Rakesh Meena", "Kavita Rathore", "Arvind Joshi", "Mahendra Singh Shekhawat", "Seema Choudhary", "Deepak Agarwal",
              "Sanjay Mishra", "Shabnam Bano", "Alok Srivastava", "Rahul Tripathi", "Farah Naqvi", "Vinod Pandey",
              "Bilal Ahmad", "Shazia Mir", "Tariq Lone", "Mushtaq Wani", "Insha Bhat", "Javid Dar"],
    "east": ["Subhash Das", "Ananya Bose", "Partha Ghosh", "Sourav Ghosh", "Rupa Mahato", "Biswajit Roy",
             "Ravi Prasad", "Sunita Kumari", "Manoj Sinha", "Ranjit Yadav", "Priyanka Jha", "Amarnath Paswan",
             "Bijay Mohanty", "Sasmita Nayak", "Pradeep Behera", "Lipika Sahu", "Debasish Panda", "Rashmi Mishra",
             "Bhaskar Barua", "Nilima Saikia", "Dipankar Kalita", "Mridul Bora", "Jonali Deka", "Hemanta Gogoi"],
    "west": ["Sachin Patil", "Neha Joshi", "Imran Shaikh", "Aditya Kulkarni", "Sneha Desai", "Faisal Khan",
             "Hitesh Patel", "Sonal Shah", "Jignesh Mehta", "Bhavna Trivedi", "Rakesh Parmar", "Hetal Chauhan",
             "Ganesh Jadhav", "Rupali Pawar", "Tushar Gaikwad", "Swati Deshpande", "Nilesh Shinde", "Asha More",
             "Rajendra Tiwari", "Komal Raghuwanshi", "Arif Qureshi", "Pradeep Thakur", "Shweta Dubey", "Manoj Malviya",
             "Prashant Wankhede", "Vaishali Bhoyar", "Sameer Sheikh", "Rohini Deshmukh", "Amol Kale", "Pallavi Meshram"],
    "south": ["Karthik Reddy", "Lakshmi Iyer", "Joseph Mathew", "Arun Kumar", "Divya Nair", "Suresh Babu",
              "Senthil Murugan", "Anitha Raman", "Venkatesh Subramanian", "Kavitha Selvam", "Rajesh Pandian", "Meena Sundaram",
              "Srinivas Rao", "Swapna Reddy", "Mohammed Ghouse", "Ramya Goud", "Naresh Yadav", "Sravani Chowdary",
              "Biju Varghese", "Anjali Menon", "Shaji Thomas", "Reshma Pillai", "Vinod Kurian", "Sreeja Nambiar"],
}


# Partners for the branches added later: 6 local names each (3 real, 3 used only by the simulation)
_BRANCH_PEOPLE = {
    "shimla": ["Rakesh Thakur", "Anita Negi", "Sunil Chauhan", "Meena Kanwar", "Vijay Rana", "Kamla Sharma"],
    "dehradun": ["Rohit Bisht", "Kavita Rawat", "Deepak Negi", "Sarita Bhandari", "Prakash Joshi", "Geeta Panwar"],
    "jammu": ["Vikas Gupta", "Sonia Sharma", "Raman Dogra", "Neha Jamwal", "Ashok Manhas", "Ruchi Kotwal"],
    "leh": ["Tsering Dorje", "Padma Angmo", "Stanzin Namgyal", "Dolma Lhamo", "Rigzin Wangchuk", "Skalzang Chosdol"],
    "amritsar": ["Harjinder Singh", "Manpreet Kaur", "Kuldeep Sandhu", "Simranjit Kaur", "Balwinder Dhillon", "Navdeep Gill"],
    "varanasi": ["Ramesh Pandey", "Sushma Tiwari", "Ajay Upadhyay", "Pooja Dubey", "Shailesh Maurya", "Nasreen Ansari"],
    "agra": ["Sanjeev Agarwal", "Reena Jain", "Mukesh Kushwaha", "Asif Qureshi", "Lalit Baghel", "Poonam Chahar"],
    "ranchi": ["Sanjay Oraon", "Sunita Munda", "Ajit Mahto", "Rekha Tirkey", "Pankaj Lakra", "Anjali Kujur"],
    "siliguri": ["Pradip Sarkar", "Mitali Roy", "Sandip Barman", "Tumpa Saha", "Bimal Thapa", "Rina Lama"],
    "shillong": ["Banteilang Kharkongor", "Ibashisha Lyngdoh", "Wanshan Marbaniang", "Daphimon Syiem", "Kyrsoibor Nongrum",
                 "Iaishah Kharbuli"],
    "imphal": ["Thoiba Singh", "Bembem Devi", "Ibomcha Meitei", "Sanatombi Chanu", "Romen Ningthoujam", "Linthoi Chanu"],
    "gangtok": ["Pema Bhutia", "Karma Lepcha", "Sonam Tamang", "Dichen Bhutia", "Nima Sherpa", "Tshering Lepcha"],
    "agartala": ["Sujit Debbarma", "Rupa Das", "Biplab Saha", "Mampi Debnath", "Ratan Jamatia", "Sumita Chakraborty"],
    "indore": ["Rahul Malviya", "Priyanka Jain", "Ankit Verma", "Shraddha Tiwari", "Rizwan Khan", "Megha Patidar"],
    "surat": ["Bhavesh Patel", "Krupa Desai", "Nikunj Shah", "Dhara Modi", "Imtiyaz Memon", "Jinal Mistry"],
    "raipur": ["Ravindra Sahu", "Kiran Verma", "Dinesh Sinha", "Lata Dewangan", "Tarun Chandrakar", "Seema Yadav"],
    "jabalpur": ["Ashish Choubey", "Nidhi Shrivastava", "Rajesh Patel", "Archana Tiwari", "Vivek Jain", "Shabana Bano"],
    "panaji": ["Ryan Fernandes", "Sneha Naik", "Anil Kamat", "Maria D'Souza", "Prasad Gaonkar", "Shilpa Sawant"],
    "coimbatore": ["Ganesh Kumar", "Revathi Natarajan", "Prakash Gounder", "Sangeetha Mani", "Arul Selvan", "Nandhini Ravi"],
    "madurai": ["Muthu Pandi", "Lakshmi Priya", "Saravanan Raja", "Valli Murugan", "Karuppasamy Raja", "Jeyanthi Arumugam"],
    "visakhapatnam": ["Ravi Teja", "Bhavani Rao", "Satish Varma", "Lavanya Naidu", "Prasad Patnaik", "Kalyani Devi"],
    "vijayawada": ["Kiran Chowdary", "Padma Latha", "Naveen Babu", "Sirisha Reddy", "Rambabu Kolli", "Aruna Kumari"],
    "mysuru": ["Manjunath Gowda", "Sowmya Rao", "Prashanth Hegde", "Chaitra Shetty", "Basavaraj Patil", "Rekha Urs"],
    "thiruvananthapuram": ["Anil Kumar", "Sreelakshmi Nair", "Rajeev Pillai", "Divya Mohan", "Shibu Joseph", "Asha Thampi"],
}


def _spot(city, branch_id):
    rnd = _random.Random(branch_id)                       # fixed: same spot on every deploy
    km, ang = rnd.uniform(2, 6), rnd.uniform(0, 2 * _math.pi)
    lat = city["lat"] + km * _math.cos(ang) / 111.0
    lon = city["lon"] + km * _math.sin(ang) / (111.0 * _math.cos(_math.radians(city["lat"])))
    return round(lat, 4), round(lon, 4)


BRANCHES = []
for _region, _cities in BRANCH_CITIES.items():
    _people = _PEOPLE[_region]
    for _i, _cid in enumerate(_cities):
        _city = CITY_BY_ID[_cid]
        _bid = f"{_region}-{_cid}"
        _lat, _lon = _spot(_city, _bid)
        _six = _BRANCH_PEOPLE.get(_cid) or _people[_i * 6:_i * 6 + 6]
        BRANCHES.append({"branchId": _bid, "region": _region, "cityId": _cid, "name": _city["name"], "state": _city["state"],
                         "lat": _lat, "lon": _lon, "partners": _six[:3], "simPartners": _six[3:6]})
BRANCH_BY_ID = {b["branchId"]: b for b in BRANCHES}
BRANCH_IDS = [b["branchId"] for b in BRANCHES]
BRANCHES_IN = {r: [b for b in BRANCHES if b["region"] == r] for r in BRANCH_CITIES}


def region_of(branch_id):
    """Region id for a branch id. Orders placed before branches existed used the region id itself."""
    b = BRANCH_BY_ID.get(branch_id)
    return b["region"] if b else branch_id


def branch_label(branch_id):
    b = BRANCH_BY_ID.get(branch_id)
    return f"{b['name']} branch" if b else f"{REGION_NAMES.get(branch_id, branch_id)} region"


def _km(lat1, lon1, lat2, lon2):
    p1, p2 = _math.radians(lat1), _math.radians(lat2)
    a = _math.sin((p2 - p1) / 2) ** 2 + _math.cos(p1) * _math.cos(p2) * _math.sin(_math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371 * _math.asin(_math.sqrt(a))


def nearest_branch(region, lat, lon):
    """The branch of `region` closest to a point."""
    return min(BRANCHES_IN[region], key=lambda b: _km(b["lat"], b["lon"], lat, lon))
