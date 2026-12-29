"""The built in planner: turns common business questions about the sample database into SQL without
any internet. It understands English, Urdu and Roman Urdu. Anything it cannot read with confidence is
left to the AI writer (or the user is told to add a free key)."""
import re
from datetime import date, timedelta

URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# Urdu and Roman Urdu words mapped to the English words the planner reads. Longer phrases first.
PHRASES = [
    ("سب سے زیادہ", " most "), ("سب سے کم", " least "), ("سہ ماہی", " quarter "), ("پچھلے سال", " last year "),
    ("گزشتہ سال", " last year "), ("اس سال", " this year "), ("اس مہینے", " this month "), ("پچھلے مہینے", " last month "),
    ("واشنگ مشین", " washing machines "), ("اسلام آباد", " islamabad "), ("فیصل آباد", " faisalabad "),
    ("ٹی وی", " televisions "), ("اے سی", " air conditioners "), ("کم ہوا", " dropped "), ("کم ہوئی", " dropped "),
    ("کمی", " dropped "), ("گرا", " dropped "), ("اضافہ", " grew "), ("بڑھا", " grew "), ("بڑھی", " grew "),
    ("منافع", " margin "), ("مارجن", " margin "), ("آمدنی", " revenue "), ("فروخت", " revenue "), ("سیل", " revenue "),
    ("آرڈرز", " orders "), ("آرڈر", " orders "), ("واپسی", " returns "), ("ریٹرن", " returns "), ("ڈسکاؤنٹ", " discount "),
    ("رعایت", " discount "), ("پروڈکٹس", " products "), ("پروڈکٹ", " product "), ("مصنوعات", " products "),
    ("کیٹیگری", " category "), ("زمرے", " category "), ("زمرہ", " category "), ("شہروں", " cities "), ("شہر", " city "),
    ("صوبے", " region "), ("صوبہ", " region "), ("علاقے", " region "), ("چینل", " channel "), ("گاہکوں", " customers "),
    ("گاہک", " customers "), ("کسٹمرز", " customers "), ("کسٹمر", " customer "), ("مہینہ وار", " monthly "),
    ("ماہانہ", " monthly "), ("مہینے", " month "), ("مہینہ", " month "), ("کوارٹر", " quarter "), ("پچھلی", " last "),
    ("پچھلے", " last "), ("گزشتہ", " last "), ("ٹاپ", " top "), ("اوسط", " average "), ("رجحان", " trend "),
    ("ٹرینڈ", " trend "), ("کتنے", " how many "), ("کتنی", " how much "), ("کون سا", " which "), ("کون سی", " which "),
    ("کس", " which "), ("یونٹس", " units "), ("کراچی", " karachi "), ("لاہور", " lahore "), ("پشاور", " peshawar "),
    ("کوئٹہ", " quetta "), ("ملتان", " multan "), ("حیدرآباد", " hyderabad "), ("سیالکوٹ", " sialkot "),
    ("راولپنڈی", " rawalpindi "), ("پنکھے", " fans "), ("فریج", " refrigerators "), ("ہیٹر", " heating "),
    ("آن لائن", " online "), ("ہول سیل", " wholesale "), ("اسٹور", " store "), ("پنجاب", " punjab "), ("سندھ", " sindh "),
    # Roman Urdu
    ("sab se zyada", " most "), ("sabse zyada", " most "), ("sab se ziada", " most "), ("sab se kam", " least "),
    ("sabse kam", " least "), ("pichle saal", " last year "), ("is saal", " this year "), ("pichle mahine", " last month "),
    ("is mahine", " this month "), ("kam hua", " dropped "), ("kam hui", " dropped "), ("munafa", " margin "),
    ("faida", " margin "), ("farokht", " revenue "), ("bikri", " revenue "), ("pichli", " last "), ("pichla", " last "),
    ("pichle", " last "), ("guzishta", " last "), ("konsa", " which "), ("kaunsa", " which "), ("kaun sa", " which "),
    ("konsi", " which "), ("kis", " which "), ("shehar", " city "), ("mahina", " month "), ("mahine", " month "),
    ("wapsi", " returns "), ("gahak", " customers "), ("kami", " dropped "), ("izafa", " grew "), ("barha", " grew "),
]
METRICS = {
    "revenue": ("SUM(revenue)", "revenue", "money"),
    "margin": ("SUM(margin)", "margin", "money"),
    "margin_pct": ("ROUND(100.0 * SUM(margin) / SUM(revenue), 1)", "margin percent", "percent"),
    "orders": ("COUNT(DISTINCT order_id)", "orders", "count"),
    "units": ("SUM(quantity)", "units sold", "count"),
    "aov": ("ROUND(SUM(revenue) / COUNT(DISTINCT order_id), 0)", "average order value", "money"),
    "discount": ("ROUND(100.0 * AVG(discount), 1)", "average discount percent", "percent"),
    "customers": ("COUNT(DISTINCT customer)", "customers", "count"),
    "returns": ("SUM(quantity)", "units returned", "count"),
}
DIMENSIONS = {"product": "product", "category": "category", "city": "city", "region": "region", "channel": "channel",
              "segment": "segment", "customer": "customer", "month": "month", "quarter": "quarter", "year": "year"}
VALUES = {
    "category": ["Air Conditioners", "Fans", "Refrigerators", "Televisions", "Washing Machines", "Kitchen", "Heating",
                 "Power Backup"],
    "city": ["Karachi", "Lahore", "Islamabad", "Rawalpindi", "Faisalabad", "Multan", "Hyderabad", "Peshawar", "Quetta",
             "Sialkot"],
    "region": ["Sindh", "Punjab", "Khyber Pakhtunkhwa", "Balochistan"],
    "channel": ["Store", "Online", "Wholesale"],
    "segment": ["Household", "Small Business", "Corporate"],
}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


class NotUnderstood(Exception):
    pass


def language(text):
    return "ur" if re.search(r"[\u0600-\u06FF]", text) else "en"


def normalise(text):
    t = " " + str(text).translate(URDU_DIGITS).lower() + " "
    for src, dst in PHRASES:
        t = t.replace(src, dst)
    t = re.sub(r"[؟?!,.،]", " ", t)
    return " " + re.sub(r"\s+", " ", t).strip() + " "


def has(t, *words):
    return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) for w in words)


# ------------------------------------------------------------------ periods

def quarter_bounds(year, q):
    start = date(year, 3 * (q - 1) + 1, 1)
    end = date(year + (q == 4), 1 if q == 4 else 3 * q + 1, 1) - timedelta(days=1)
    return start, end


def month_bounds(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1) - timedelta(days=1)
    return start, end


def previous(period):
    kind, start, end = period["kind"], period["start"], period["end"]
    if kind == "quarter":
        q = (start.month - 1) // 3 + 1
        y, q = (start.year - 1, 4) if q == 1 else (start.year, q - 1)
        return make_period("quarter", *quarter_bounds(y, q))
    if kind == "month":
        y, m = (start.year - 1, 12) if start.month == 1 else (start.year, start.month - 1)
        return make_period("month", *month_bounds(y, m))
    if kind == "year":
        return make_period("year", date(start.year - 1, 1, 1), date(start.year - 1, 12, 31))
    length = (end - start).days + 1
    return make_period("days", start - timedelta(days=length), start - timedelta(days=1))


def make_period(kind, start, end, partial=False):
    if kind == "quarter":
        label = f"Q{(start.month - 1) // 3 + 1} {start.year}"
    elif kind == "month":
        label = start.strftime("%B %Y")
    elif kind == "year":
        label = str(start.year)
    else:
        label = f"{start.isoformat()} to {end.isoformat()}"
    return {"kind": kind, "start": start, "end": end, "label": label + (" so far" if partial else "")}


def find_period(t, latest):
    """The time window a question asks about, measured from the latest day in the data."""
    q_now = (latest.month - 1) // 3 + 1
    m = re.search(r"\bq([1-4])\s*(20\d\d)\b|\b(20\d\d)\s*q([1-4])\b", t)
    if m:
        q, y = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(4)), int(m.group(3)))
        return make_period("quarter", *quarter_bounds(y, q))
    if has(t, "last quarter", "previous quarter"):
        y, q = (latest.year - 1, 4) if q_now == 1 else (latest.year, q_now - 1)
        return make_period("quarter", *quarter_bounds(y, q))
    if has(t, "this quarter", "current quarter"):
        return make_period("quarter", quarter_bounds(latest.year, q_now)[0], latest, partial=True)
    if has(t, "last month", "previous month"):
        y, mo = (latest.year - 1, 12) if latest.month == 1 else (latest.year, latest.month - 1)
        return make_period("month", *month_bounds(y, mo))
    if has(t, "this month", "current month"):
        return make_period("month", date(latest.year, latest.month, 1), latest, partial=True)
    if has(t, "last year", "previous year"):
        return make_period("year", date(latest.year - 1, 1, 1), date(latest.year - 1, 12, 31))
    if has(t, "this year", "current year", "year to date", "ytd"):
        return make_period("year", date(latest.year, 1, 1), latest, partial=True)
    m = re.search(r"\blast (\d{1,3}) (day|days|week|weeks|month|months)\b", t)
    if m:
        n = int(m.group(1)) * {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30}[m.group(2)]
        return make_period("days", latest - timedelta(days=n - 1), latest)
    for name, num in MONTHS.items():
        mm = re.search(rf"\b{name}(?: (20\d\d))?\b", t)
        if mm:
            y = int(mm.group(1)) if mm.group(1) else (latest.year if num <= latest.month else latest.year - 1)
            return make_period("month", *month_bounds(y, num))
    m = re.search(r"\b(?:in|for|during|of)? ?(20\d\d)\b", t)
    if m and not has(t, "since"):
        y = int(m.group(1))
        return make_period("year", date(y, 1, 1), date(y, 12, 31))
    return None


# ------------------------------------------------------------------ reading the question

def read(question, latest, first=None):
    t = normalise(question)
    intent = {"language": language(question)}
    if has(t, "return rate", "returns rate", "rate of return"):
        metric = "return_rate"
    elif has(t, "margin percent", "margin %", "margin rate", "margin percentage", "profit margin percent", "margin pct"):
        metric = "margin_pct"
    elif has(t, "margin", "profit", "profitable", "gross profit", "margins"):
        metric = "margin"
    elif has(t, "return", "returns", "returned"):
        metric = "returns"
    elif has(t, "average order", "aov", "basket size", "order value"):
        metric = "aov"
    elif has(t, "discount", "discounts"):
        metric = "discount"
    elif has(t, "orders", "order count", "number of orders"):
        metric = "orders"
    elif has(t, "units", "quantity", "how many sold", "pieces"):
        metric = "units"
    elif has(t, "customers", "buyers", "clients") and not has(t, "customer"):
        metric = "customers"
    elif has(t, "revenue", "sales", "sold", "turnover", "income", "earned", "sell", "selling", "seller", "bestseller"):
        metric = "revenue"
    else:
        raise NotUnderstood("no measure found (revenue, margin, orders, units, returns, discount or customers)")
    if "%" in t and metric == "margin":
        metric = "margin_pct"
    intent["metric"] = metric
    if has(t, "trend", "over time", "monthly", "by month", "each month", "per month", "month by month", "every month"):
        dim = "month"
    elif has(t, "quarterly", "by quarter", "each quarter", "per quarter"):
        dim = "quarter"
    elif has(t, "yearly", "by year", "each year", "per year"):
        dim = "year"
    else:
        dim = None
        for word, key in (("products", "product"), ("product", "product"), ("item", "product"), ("items", "product"),
                          ("categories", "category"), ("category", "category"), ("cities", "city"), ("city", "city"),
                          ("regions", "region"), ("region", "region"), ("province", "region"), ("provinces", "region"),
                          ("channels", "channel"), ("channel", "channel"), ("segments", "segment"),
                          ("segment", "segment"), ("customer", "customer"), ("customers", "customer"),
                          ("month", "month"), ("quarter", "quarter")):
            if has(t, word) and not (key == "customer" and metric == "customers"):
                if key in ("month", "quarter") and has(t, f"last {word}", f"this {word}", f"previous {word}"):
                    continue
                dim = key
                break
    intent["dimension"] = dim
    filters = {}
    for col, values in VALUES.items():
        for v in values:
            if has(t, v.lower()) and not (col == "segment" and v == "Corporate" and dim == "segment"):
                filters[col] = v
    for v in ("Inverter AC 1.5 Ton", "Solar Inverter 5 kW", "Smart TV 65 inch", "Air Fryer", "Microwave Oven"):
        if v.lower() in t:
            filters["product"] = v
    if dim in filters:
        filters.pop(dim)
    intent["filters"] = filters
    change = None
    if has(t, "lost", "drop", "dropped", "fell", "fall", "decline", "declined", "decrease", "decreased", "down", "shrank"):
        change = "drop"
    elif has(t, "grew", "growth", "increase", "increased", "rose", "gained", "up", "improved", "fastest growing"):
        change = "growth"
    if change and dim in ("month", "quarter", "year"):
        change = None                                      # a trend already shows the change
    intent["change"] = change
    period = find_period(t, latest)
    if change and not period:
        q_now = (latest.month - 1) // 3 + 1
        y, q = (latest.year - 1, 4) if q_now == 1 else (latest.year, q_now - 1)
        period = make_period("quarter", *quarter_bounds(y, q))
    if dim in ("month", "quarter") and not period:
        # complete periods only, so a half month at either end does not look like a collapse
        if dim == "month":
            end = date(latest.year, latest.month, 1) - timedelta(days=1)
            start = date(end.year - 1, end.month, 1) + timedelta(days=32)
            start = date(start.year, start.month, 1)
            period = make_period("days", start, end)
            period["label"] = f"the last 12 complete months"
        else:
            q_now = (latest.month - 1) // 3 + 1
            end = quarter_bounds(latest.year, q_now)[0] - timedelta(days=1)
            start = date(end.year - 2, end.month, 1) + timedelta(days=32)
            start = date(start.year, start.month, 1)
            period = make_period("days", start, end)
            period["label"] = "the last 8 complete quarters"
        if first and period["start"] < first:
            # skip a period the data only partly covers
            if dim == "month":
                nxt = date(first.year + (first.month == 12), 1 if first.month == 12 else first.month + 1, 1)
            else:
                qf = (first.month - 1) // 3 + 1
                nxt = quarter_bounds(first.year, qf)[1] + timedelta(days=1)
            period["start"] = first if first.day == 1 and (dim == "month" or first.month % 3 == 1) else nxt
            period["label"] = f"all complete {'months' if dim == 'month' else 'quarters'}"
    intent["period"] = period
    low = has(t, "least", "lowest", "worst", "smallest", "bottom", "weakest", "fewest", "minimum", "min")
    intent["order"] = "asc" if low else "desc"
    m = re.search(r"\b(?:top|bottom|best|worst|first|last)? ?(\d{1,2})\b(?! ?(?:days|day|weeks|months|q))", t)
    n = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 50 and not re.search(rf"\b20{m.group(1)}\b", t) else None
    single = has(t, "which", "what is the", "who", "best", "worst") and not n and not has(t, "products", "cities",
                                                                                           "categories", "regions")
    intent["limit"] = n or (10 if dim not in ("month", "quarter", "year") else None)
    intent["single"] = bool(single)
    return intent


# ------------------------------------------------------------------ writing SQL

def q(value):
    return "'" + str(value).replace("'", "''") + "'"


def where(intent, period, table="sales"):
    date_col = "order_date" if table == "sales" else "return_date"
    parts = [f"{col} = {q(v)}" for col, v in intent["filters"].items()]
    if period:
        parts.append(f"{date_col} BETWEEN {q(period['start'].isoformat())} AND {q(period['end'].isoformat())}")
    return ("WHERE " + " AND ".join(parts)) if parts else ""


def build_sql(intent):
    metric, dim, period = intent["metric"], intent["dimension"], intent["period"]
    if metric == "return_rate":
        return _return_rate_sql(intent)
    expr, label, _ = METRICS[metric]
    table = "returns_detail" if metric == "returns" else "sales"
    value_name = label.replace(" ", "_")
    if intent["change"] and dim:
        prev = previous(period)
        cur_name = f"{_slug(period['label'])}_{value_name}"
        prev_name = f"{_slug(prev['label'])}_{value_name}"
        order = "ASC" if intent["change"] == "drop" else "DESC"
        sql = (f"WITH cur AS (SELECT {dim} AS name, {expr} AS value FROM {table} {where(intent, period, table)} GROUP BY {dim}),\n"
               f"prev AS (SELECT {dim} AS name, {expr} AS value FROM {table} {where(intent, prev, table)} GROUP BY {dim})\n"
               f"SELECT prev.name AS {dim}, ROUND(prev.value, 1) AS {prev_name}, ROUND(COALESCE(cur.value, 0), 1) AS {cur_name},\n"
               f"       ROUND(COALESCE(cur.value, 0) - prev.value, 1) AS change,\n"
               f"       ROUND(100.0 * (COALESCE(cur.value, 0) - prev.value) / NULLIF(ABS(prev.value), 0), 1) AS change_percent\n"
               f"FROM prev LEFT JOIN cur ON cur.name = prev.name\n"
               f"ORDER BY change {order}\nLIMIT {intent['limit'] or 10}")
        return sql, {"type": "change", "previous": prev["label"], "current": period["label"]}
    if dim in ("month", "quarter", "year"):
        sql = (f"SELECT {dim}, {expr} AS {value_name}\nFROM {table} {where(intent, period, table)}\n"
               f"GROUP BY {dim}\nORDER BY {dim}")
        return sql, {"type": "trend"}
    if dim:
        order = "ASC" if intent["order"] == "asc" else "DESC"
        sql = (f"SELECT {dim}, {expr} AS {value_name}\nFROM {table} {where(intent, period, table)}\n"
               f"GROUP BY {dim}\nORDER BY {value_name} {order}\nLIMIT {intent['limit'] or 10}")
        return sql, {"type": "ranking"}
    sql = f"SELECT {expr} AS {value_name}\nFROM {table} {where(intent, period, table)}"
    return sql, {"type": "total"}


def _return_rate_sql(intent):
    dim = intent["dimension"] or "category"
    period = intent["period"]
    order = "ASC" if intent["order"] == "asc" else "DESC"
    sql = (f"WITH sold AS (SELECT {dim} AS name, SUM(quantity) AS units FROM sales {where(intent, period, 'sales')} GROUP BY {dim}),\n"
           f"back AS (SELECT {dim} AS name, SUM(quantity) AS units FROM returns_detail {where(intent, period, 'returns_detail')} GROUP BY {dim})\n"
           f"SELECT sold.name AS {dim}, sold.units AS units_sold, COALESCE(back.units, 0) AS units_returned,\n"
           f"       ROUND(100.0 * COALESCE(back.units, 0) / sold.units, 2) AS return_rate_percent\n"
           f"FROM sold LEFT JOIN back ON back.name = sold.name\nORDER BY return_rate_percent {order}\n"
           f"LIMIT {intent['limit'] or 10}")
    return sql, {"type": "ranking"}


def _slug(label):
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


def plan(question, latest, first=None):
    """(sql, intent, meta) or NotUnderstood."""
    intent = read(question, latest, first)
    sql, meta = build_sql(intent)
    meta.update(metric=intent["metric"], dimension=intent["dimension"], period=intent["period"]["label"] if intent["period"] else None)
    return sql, intent, meta
