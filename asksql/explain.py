"""Plain answers in English or Urdu, built only from the query result."""
import math
import re

UR_METRIC = {"revenue": "فروخت", "margin": "منافع", "margin percent": "منافع کی شرح", "orders": "آرڈرز",
             "units sold": "فروخت شدہ یونٹس", "average order value": "اوسط آرڈر ویلیو",
             "average discount percent": "اوسط رعایت", "customers": "گاہک", "units returned": "واپس شدہ یونٹس",
             "return rate": "واپسی کی شرح"}


def kind_of(column):
    c = column.lower()
    if any(w in c for w in ("percent", "pct", "rate", "share", "ratio")):
        return "percent"
    if any(w in c for w in ("revenue", "margin", "cost", "value", "price", "sales", "profit", "amount", "change", "spend")):
        return "money"
    return "count"


def money(v, lang="en"):
    if v is None:
        return "-"
    sign = "-" if v < 0 else ""
    a = abs(v)
    if lang == "ur":
        if a >= 1e7:
            return f"{sign}{a / 1e7:.2f} کروڑ روپے"
        if a >= 1e5:
            return f"{sign}{a / 1e5:.1f} لاکھ روپے"
        return f"{sign}{a:,.0f} روپے"
    if a >= 1e9:
        return f"{sign}PKR {a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}PKR {a / 1e6:.1f}M"
    if a >= 1e4:
        return f"{sign}PKR {a / 1e3:.0f}K"
    return f"{sign}PKR {a:,.0f}"


def fmt(v, kind, lang="en"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    if not isinstance(v, (int, float)):
        return str(v)
    if kind == "money":
        return money(v, lang)
    if kind == "percent":
        return f"{v:.1f}%"
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"


def numeric_columns(columns, rows):
    return [i for i, c in enumerate(columns) if rows and all(isinstance(r[i], (int, float)) or r[i] is None for r in rows)
            and any(isinstance(r[i], (int, float)) for r in rows)]


def ur_period(label):
    if not label:
        return label
    return (label.replace(" so far", " (اب تک)").replace("the last 12 complete months", "پچھلے 12 مکمل مہینوں")
            .replace("the last 8 complete quarters", "پچھلی 8 مکمل سہ ماہیوں")
            .replace("all complete months", "تمام مکمل مہینوں").replace("all complete quarters", "تمام مکمل سہ ماہیوں"))


def planned(meta, columns, rows, lang):
    """Answer for the built in planner, which knows what it asked."""
    if not rows:
        return "لیکن اس سوال کے لیے کوئی ڈیٹا نہیں ملا۔" if lang == "ur" else "There is no data for this question."
    metric = meta["metric"].replace("_", " ")
    label = {"margin pct": "margin percent", "aov": "average order value", "discount": "average discount percent",
             "units": "units sold", "returns": "units returned", "return rate": "return rate"}.get(metric, metric)
    kind = "percent" if meta["metric"] in ("margin_pct", "discount", "return_rate") else \
        "money" if meta["metric"] in ("revenue", "margin", "aov") else "count"
    period = meta.get("period")
    if lang == "ur":
        period = ur_period(period)
    ur_label = UR_METRIC.get(label, label)
    if meta["type"] == "change":
        name, prev, cur, chg, pct = rows[0][:5]
        dropped = chg < 0
        if lang == "ur":
            text = (f"{meta['current']} میں {name} کا {ur_label} سب سے زیادہ {'کم' if dropped else 'بڑھا'} ہوا: "
                    f"{meta['previous']} میں {fmt(prev, kind, 'ur')} سے {'کم ہو کر' if dropped else 'بڑھ کر'} "
                    f"{fmt(cur, kind, 'ur')} ({abs(pct or 0):.1f}%)۔")
            if len(rows) > 1:
                text += f" دوسرے نمبر پر {rows[1][0]} رہا ({fmt(rows[1][3], kind, 'ur')})۔"
            return text
        verb = "lost the most" if dropped else "gained the most"
        text = (f"{name} {verb} {label} in {meta['current']}: {fmt(cur, kind)} against {fmt(prev, kind)} in "
                f"{meta['previous']}, a change of {fmt(chg, kind)} ({pct:+.1f}%).") if pct is not None else \
            f"{name} {verb} {label} in {meta['current']}: {fmt(cur, kind)} against {fmt(prev, kind)} in {meta['previous']}."
        if len(rows) > 1:
            text += f" Next was {rows[1][0]} ({fmt(rows[1][3], kind)})."
        return text
    if meta["type"] == "trend":
        vals = [(r[0], r[-1]) for r in rows if r[-1] is not None]
        hi, lo = max(vals, key=lambda x: x[1]), min(vals, key=lambda x: x[1])
        last = vals[-1]
        if lang == "ur":
            return (f"{ur_label} سب سے زیادہ {hi[0]} میں رہا ({fmt(hi[1], kind, 'ur')}) اور سب سے کم {lo[0]} میں "
                    f"({fmt(lo[1], kind, 'ur')})۔ تازہ ترین: {last[0]} میں {fmt(last[1], kind, 'ur')}۔")
        return (f"{label.capitalize()} peaked in {hi[0]} at {fmt(hi[1], kind)} and was lowest in {lo[0]} at "
                f"{fmt(lo[1], kind)}. The latest value, {last[0]}, is {fmt(last[1], kind)}.")
    if meta["type"] == "total":
        v = rows[0][0]
        if lang == "ur":
            return f"{period or 'تمام عرصے'} میں کل {ur_label}: {fmt(v, kind, 'ur')}۔"
        return f"{label.capitalize()} {'in ' + period if period else 'across all data'}: {fmt(v, kind)}."
    # ranking
    vi = numeric_columns(columns, rows)[-1]
    top = rows[0]
    word_en = "lowest" if meta.get("order") == "asc" else "highest"
    word_ur = "سب سے کم" if meta.get("order") == "asc" else "سب سے زیادہ"
    rest = rows[1:3]
    if lang == "ur":
        text = f"{period + ' میں ' if period else ''}{top[0]} کا {ur_label} {word_ur} رہا: {fmt(top[vi], kind, 'ur')}۔"
        if rest:
            text += " اس کے بعد " + "، ".join(f"{r[0]} ({fmt(r[vi], kind, 'ur')})" for r in rest) + "۔"
        return text
    text = f"{top[0]} has the {word_en} {label}{' in ' + period if period else ''}: {fmt(top[vi], kind)}."
    if rest:
        text += " Then " + " and ".join(f"{r[0]} ({fmt(r[vi], kind)})" for r in rest) + "."
    return text


def generic(columns, rows, lang):
    """Answer for any query result, when there is no AI to word it."""
    if not rows:
        return "اس سوال کے لیے کوئی ڈیٹا نہیں ملا۔" if lang == "ur" else "The query returned no rows."
    nums = numeric_columns(columns, rows)
    if len(rows) == 1 and len(columns) == 1:
        v = rows[0][0]
        return (f"{columns[0]}: {fmt(v, kind_of(columns[0]), lang)}۔" if lang == "ur"
                else f"{columns[0].replace('_', ' ').capitalize()}: {fmt(v, kind_of(columns[0]))}.")
    if nums and nums[0] > 0:
        vi = nums[0]
        top = rows[0]
        k = kind_of(columns[vi])
        if lang == "ur":
            return f"{len(rows)} نتائج۔ پہلا: {top[0]}، {columns[vi]} {fmt(top[vi], k, 'ur')}۔"
        return (f"{len(rows)} rows. First: {top[0]} with {columns[vi].replace('_', ' ')} {fmt(top[vi], k)}"
                + (f", then {rows[1][0]} ({fmt(rows[1][vi], k)})." if len(rows) > 1 else "."))
    return f"{len(rows)} نتائج ملے۔" if lang == "ur" else f"The query returned {len(rows)} rows."


def allowed_numbers(rows, question):
    out = set()
    for r in rows[:200]:
        for v in r:
            if isinstance(v, (int, float)) and v is not None:
                for scale in (1, 1e3, 1e5, 1e6, 1e7, 1e9):
                    out.add(v / scale)
                    out.add(abs(v) / scale)
    for x in re.findall(r"\d+(?:\.\d+)?", question):
        out.add(float(x))
    out.update({len(rows), 1, 2, 3, 100})
    return out


def numbers_ok(text, rows, question):
    """True when every number in the text can be found in the result (after rounding or scaling)."""
    allowed = allowed_numbers(rows, question)
    t = text.replace(",", "")
    t = re.sub(r"\b(?:19|20)\d\d(?:-\d\d)?(?:-Q[1-4])?\b", " ", t)       # years and periods
    t = re.sub(r"\bQ[1-4]\b", " ", t)
    for found in re.findall(r"\d+(?:\.\d+)?", t):
        x = float(found)
        if not any(abs(x - v) <= 0.051 or (v and abs(x - abs(v)) / abs(v) < 0.006) for v in allowed):
            return False, found
    return True, None
