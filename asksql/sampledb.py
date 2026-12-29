"""A sample company database: an appliance and electronics seller with stores, online and wholesale sales
in ten Pakistani cities over two years. The data is invented but behaves like a real business:
seasonal demand (air conditioners in summer, heaters in winter), price rises, discount campaigns,
returns, and two margin problems in the latest quarter for the agent to find."""
import random
import sqlite3
from datetime import date, timedelta

from . import paths

REGIONS = {"Sindh": ["Karachi", "Hyderabad"], "Punjab": ["Lahore", "Faisalabad", "Multan", "Sialkot", "Rawalpindi"],
           "Khyber Pakhtunkhwa": ["Peshawar"], "Balochistan": ["Quetta"], "Islamabad": ["Islamabad"]}
CITY_WEIGHT = {"Karachi": 22, "Lahore": 20, "Islamabad": 9, "Rawalpindi": 8, "Faisalabad": 9, "Multan": 7,
               "Hyderabad": 6, "Peshawar": 8, "Quetta": 4, "Sialkot": 5}
PRODUCTS = [  # name, category, list price (PKR), cost share, season
    ("Inverter AC 1.5 Ton", "Air Conditioners", 185000, 0.74, "summer"),
    ("Inverter AC 1 Ton", "Air Conditioners", 152000, 0.75, "summer"),
    ("Window AC 1 Ton", "Air Conditioners", 98000, 0.78, "summer"),
    ("Ceiling Fan Deluxe", "Fans", 14500, 0.62, "summer"),
    ("Pedestal Fan", "Fans", 11000, 0.64, "summer"),
    ("Exhaust Fan", "Fans", 4800, 0.58, None),
    ("Refrigerator 14 cu ft", "Refrigerators", 142000, 0.77, None),
    ("Refrigerator 18 cu ft", "Refrigerators", 189000, 0.76, None),
    ("Deep Freezer", "Refrigerators", 118000, 0.79, "summer"),
    ("LED TV 43 inch", "Televisions", 89000, 0.8, None),
    ("LED TV 55 inch", "Televisions", 158000, 0.81, None),
    ("Smart TV 65 inch", "Televisions", 265000, 0.82, None),
    ("Washing Machine Automatic", "Washing Machines", 124000, 0.73, None),
    ("Washing Machine Twin Tub", "Washing Machines", 38000, 0.7, None),
    ("Microwave Oven", "Kitchen", 32000, 0.66, None),
    ("Air Fryer", "Kitchen", 24000, 0.6, None),
    ("Water Dispenser", "Kitchen", 36000, 0.68, "summer"),
    ("Juicer Blender", "Kitchen", 9500, 0.57, "ramadan"),
    ("Gas Heater", "Heating", 21000, 0.65, "winter"),
    ("Electric Heater", "Heating", 9800, 0.6, "winter"),
    ("Instant Geyser", "Heating", 42000, 0.67, "winter"),
    ("UPS 1000 VA", "Power Backup", 36000, 0.7, "summer"),
    ("Lithium Battery 100Ah", "Power Backup", 145000, 0.78, "summer"),
    ("Solar Inverter 5 kW", "Power Backup", 210000, 0.8, None),
]
SEGMENTS = [("Household", 0.72), ("Small Business", 0.2), ("Corporate", 0.08)]
CHANNELS = [("Store", 0.55), ("Online", 0.3), ("Wholesale", 0.15)]
FIRST = ["Ahmed", "Fatima", "Usman", "Ayesha", "Bilal", "Hina", "Hamza", "Sadia", "Imran", "Zainab", "Kashif", "Nadia",
         "Faisal", "Rabia", "Tariq", "Amna", "Saad", "Mehwish", "Junaid", "Saima", "Adnan", "Iqra", "Waqas", "Maryam"]
LAST = ["Khan", "Malik", "Qureshi", "Sheikh", "Butt", "Raza", "Chaudhry", "Hussain", "Siddiqui", "Abbasi", "Mirza", "Shah"]
BUSINESS = ["Traders", "Electronics", "Enterprises", "Store", "Mart", "Corporation", "Solutions", "Brothers"]

SCHEMA = """
CREATE TABLE regions(region_id INTEGER PRIMARY KEY, region_name TEXT NOT NULL);
CREATE TABLE cities(city_id INTEGER PRIMARY KEY, city_name TEXT NOT NULL, region_id INTEGER NOT NULL REFERENCES regions(region_id));
CREATE TABLE categories(category_id INTEGER PRIMARY KEY, category_name TEXT NOT NULL);
CREATE TABLE products(product_id INTEGER PRIMARY KEY, product_name TEXT NOT NULL,
  category_id INTEGER NOT NULL REFERENCES categories(category_id), list_price REAL NOT NULL);
CREATE TABLE customers(customer_id INTEGER PRIMARY KEY, customer_name TEXT NOT NULL, segment TEXT NOT NULL,
  city_id INTEGER NOT NULL REFERENCES cities(city_id), joined_date TEXT NOT NULL);
CREATE TABLE orders(order_id INTEGER PRIMARY KEY, order_date TEXT NOT NULL,
  customer_id INTEGER NOT NULL REFERENCES customers(customer_id), channel TEXT NOT NULL,
  city_id INTEGER NOT NULL REFERENCES cities(city_id));
CREATE TABLE order_items(order_id INTEGER NOT NULL REFERENCES orders(order_id),
  product_id INTEGER NOT NULL REFERENCES products(product_id), quantity INTEGER NOT NULL,
  unit_price REAL NOT NULL, unit_cost REAL NOT NULL, discount REAL NOT NULL DEFAULT 0);
CREATE TABLE returns(order_id INTEGER NOT NULL REFERENCES orders(order_id),
  product_id INTEGER NOT NULL REFERENCES products(product_id), quantity INTEGER NOT NULL,
  return_date TEXT NOT NULL, reason TEXT NOT NULL);
CREATE INDEX items_order ON order_items(order_id);
CREATE INDEX items_product ON order_items(product_id);
CREATE INDEX orders_date ON orders(order_date);
CREATE VIEW sales AS
SELECT o.order_id, o.order_date,
       substr(o.order_date, 1, 7) AS month,
       substr(o.order_date, 1, 4) || '-Q' || ((CAST(substr(o.order_date, 6, 2) AS INTEGER) + 2) / 3) AS quarter,
       CAST(substr(o.order_date, 1, 4) AS INTEGER) AS year,
       o.channel, ci.city_name AS city, r.region_name AS region,
       cu.customer_name AS customer, cu.segment,
       p.product_name AS product, ca.category_name AS category,
       i.quantity,
       ROUND(i.quantity * i.unit_price * (1 - i.discount), 2) AS revenue,
       ROUND(i.quantity * i.unit_cost, 2) AS cost,
       ROUND(i.quantity * i.unit_price * (1 - i.discount) - i.quantity * i.unit_cost, 2) AS margin,
       i.discount
FROM order_items i
JOIN orders o ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
JOIN categories ca ON ca.category_id = p.category_id
JOIN customers cu ON cu.customer_id = o.customer_id
JOIN cities ci ON ci.city_id = o.city_id
JOIN regions r ON r.region_id = ci.region_id;
CREATE VIEW returns_detail AS
SELECT rt.return_date, substr(rt.return_date, 1, 7) AS month,
       substr(rt.return_date, 1, 4) || '-Q' || ((CAST(substr(rt.return_date, 6, 2) AS INTEGER) + 2) / 3) AS quarter,
       CAST(substr(rt.return_date, 1, 4) AS INTEGER) AS year,
       o.channel, ci.city_name AS city, r.region_name AS region, cu.customer_name AS customer, cu.segment,
       p.product_name AS product, ca.category_name AS category, rt.quantity, rt.reason
FROM returns rt
JOIN orders o ON o.order_id = rt.order_id
JOIN products p ON p.product_id = rt.product_id
JOIN categories ca ON ca.category_id = p.category_id
JOIN customers cu ON cu.customer_id = o.customer_id
JOIN cities ci ON ci.city_id = o.city_id
JOIN regions r ON r.region_id = ci.region_id;
"""


def quarter_of(d):
    return (d.month - 1) // 3


def build(target=None, end=None, days=730, seed=3, force=False, log=print):
    target = target or paths.sample_db()
    if target.exists() and not force:
        return target
    paths.ensure_dirs()
    end = end or (date.today() - timedelta(days=1))
    start = end - timedelta(days=days - 1)
    # The latest finished quarter is where the planted problems are
    q_end = date(end.year, 3 * ((end.month - 1) // 3) + 1, 1) - timedelta(days=1)
    q_start = date(q_end.year, 3 * ((q_end.month - 1) // 3) + 1, 1)
    rng = random.Random(seed)
    tmp = target.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    city_ids, rid = {}, 0
    for region, cities in REGIONS.items():
        rid += 1
        con.execute("INSERT INTO regions VALUES(?,?)", (rid, region))
        for c in cities:
            city_ids[c] = len(city_ids) + 1
            con.execute("INSERT INTO cities VALUES(?,?,?)", (city_ids[c], c, rid))
    cats = sorted({p[1] for p in PRODUCTS})
    for i, c in enumerate(cats, 1):
        con.execute("INSERT INTO categories VALUES(?,?)", (i, c))
    for i, (name, cat, price, _, _) in enumerate(PRODUCTS, 1):
        con.execute("INSERT INTO products VALUES(?,?,?,?)", (i, name, cats.index(cat) + 1, price))
    customers = []
    names = list(CITY_WEIGHT)
    weights = [CITY_WEIGHT[c] for c in names]
    for cid in range(1, 2401):
        seg = rng.choices([s for s, _ in SEGMENTS], [w for _, w in SEGMENTS])[0]
        city = rng.choices(names, weights)[0]
        if seg == "Household":
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        else:
            name = f"{rng.choice(LAST)} {rng.choice(BUSINESS)}"
        joined = start - timedelta(days=rng.randint(0, 900)) + timedelta(days=rng.randint(0, days))
        customers.append((cid, name, seg, city_ids[city], min(joined, end).isoformat()))
    con.executemany("INSERT INTO customers VALUES(?,?,?,?,?)", customers)
    order_id, items, orders, rets = 0, [], [], []
    for n in range((end - start).days + 1):
        d = start + timedelta(days=n)
        growth = 1 + 0.18 * n / days
        weekend = 1.35 if d.weekday() in (5, 6) else 1.0
        sale_week = d.month == 11 and 20 <= d.day <= 30                      # yearly November sale
        count = int(rng.gauss(38, 6) * growth * weekend * (1.6 if sale_week else 1))
        for _ in range(max(5, count)):
            order_id += 1
            cust = rng.choice(customers)
            channel = rng.choices([c for c, _ in CHANNELS], [w for _, w in CHANNELS])[0]
            if cust[2] == "Corporate":
                channel = "Wholesale" if rng.random() < 0.7 else channel
            orders.append((order_id, d.isoformat(), cust[0], channel, cust[3]))
            for _ in range(1 if rng.random() < 0.75 else rng.randint(2, 3)):
                pid = _pick_product(rng, d)
                name, cat, price, cost_share, _ = PRODUCTS[pid - 1]
                years = (d - start).days / 365
                unit_price = round(price * (1 + 0.12 * years) / 100) * 100              # yearly price rises
                cost = price * cost_share * (1 + 0.12 * years)
                in_problem_q = q_start <= d <= q_end
                if name == "Solar Inverter 5 kW" and in_problem_q:
                    cost *= 1.2                                 # supplier cost rise not passed on
                discount = 0.0
                if channel == "Online":
                    discount = rng.choice([0, 0, 0.03, 0.05])
                if channel == "Wholesale":
                    discount = rng.choice([0.05, 0.08, 0.1])
                if sale_week:
                    discount = max(discount, 0.1)
                if cat == "Televisions" and in_problem_q:
                    discount = max(discount, rng.choice([0.12, 0.15, 0.18]))   # deep TV campaign
                qty = 1 if cust[2] == "Household" else rng.randint(1, 6 if cust[2] == "Corporate" else 3)
                items.append((order_id, pid, qty, unit_price, round(cost, 2), discount))
                if rng.random() < (0.035 if cat != "Washing Machines" else 0.06):
                    back = d + timedelta(days=rng.randint(2, 20))
                    if back <= end:
                        rets.append((order_id, pid, 1, back.isoformat(),
                                     rng.choice(["Damaged in delivery", "Not as described", "Changed mind",
                                                 "Technical fault"])))
    con.executemany("INSERT INTO orders VALUES(?,?,?,?,?)", orders)
    con.executemany("INSERT INTO order_items VALUES(?,?,?,?,?,?)", items)
    con.executemany("INSERT INTO returns VALUES(?,?,?,?,?)", rets)
    con.commit()
    con.close()
    import os
    target.unlink(missing_ok=True)
    os.replace(tmp, target)
    log(f"sample database: {len(orders):,} orders, {len(items):,} order lines, {start} to {end}")
    return target


def _pick_product(rng, d):
    weights = []
    for name, cat, price, _, season in PRODUCTS:
        w = 60000 / (price ** 0.55)
        if season == "summer":
            w *= 2.6 if d.month in (4, 5, 6, 7, 8, 9) else 0.35
        elif season == "winter":
            w *= 3.0 if d.month in (11, 12, 1, 2) else 0.15
        elif season == "ramadan":
            w *= 1.8 if d.month in (2, 3) else 1.0
        if name == "Solar Inverter 5 kW":
            w *= 2.5                                    # solar is a fast growing line
        weights.append(w)
    return rng.choices(range(1, len(PRODUCTS) + 1), weights)[0]
