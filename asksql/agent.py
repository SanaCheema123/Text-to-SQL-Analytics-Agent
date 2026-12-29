"""The agent: question in, checked SQL, result, chart and a plain answer out.

Order of work
  1. If a Groq or Gemini key is saved, the AI writes the SQL from the database description. When SQLite refuses
     the query, the error goes back to the AI to fix it (up to two times).
  2. Otherwise, or when the AI fails, the built in planner answers common questions about the sample database.
  3. Every query goes through guard.run: read only, one SELECT, checked by SQLite before it runs, time and row limits.
  4. The answer is worded by the AI and checked: each number in it must appear in the result. If not, a fixed
     sentence built from the result is used instead.
"""
import re
import time
from datetime import date

from . import explain, guard, llm, planner, schema

SQL_PROMPT = """You turn business questions into one SQLite query.
Database (SQLite). Tables, views and columns with example values:
{schema}

Data runs from {first} to {last}. Treat "last quarter" as the most recent complete calendar quarter before the
quarter that contains {last}, "this year" as {year} up to {last}, and so on. Quarters are calendar quarters.
{hints}
Rules:
- Return JSON: {{"sql": "...", "note": "one short sentence on how the query answers the question"}}.
- Exactly one SELECT (WITH is fine). Never change data. SQLite syntax only (strftime, substr; no DATE_TRUNC, no ILIKE).
- Give columns short readable English names with underscores, like revenue or margin_percent.
- Order results in the way that answers the question and use LIMIT 20 or less unless a time trend is asked.
- For time trends put the time column first and order by it.
- The question may be in English, Urdu or Roman Urdu."""

SAMPLE_HINTS = """Prefer the view `sales` (one row per order line with revenue, cost, margin, discount, month, quarter
like '2026-Q3', year, product, category, city, region, channel, segment, customer). For returns use the view
`returns_detail`. Revenue, cost and margin are in Pakistani rupees."""

ANSWER_PROMPT = """Question: {question}
SQL result (columns and up to 30 rows): {result}
Write a short, direct answer of one to three sentences for a busy manager, in {language}.
Use only numbers that appear in the result; you may round them or write large rupee amounts as millions
{ur_hint}. Do not invent causes. Return JSON: {{"answer": "..."}}"""


class AgentError(Exception):
    pass


def data_range(db):
    try:
        lo, hi = schema.value_range(db, "sales", "order_date")
        return date.fromisoformat(lo), date.fromisoformat(hi)
    except Exception:                                   # not the sample layout
        return None, date.today()


def is_sample(db):
    try:
        return any(t["name"] == "sales" and {"order_date", "margin", "revenue"} <= {c["name"] for c in t["columns"]}
                   for t in schema.describe(db, samples=0))
    except Exception:
        return False


def chart_for(columns, rows, meta=None):
    if not rows or not columns:
        return {"type": "none"}
    nums = explain.numeric_columns(columns, rows)
    if len(rows) == 1 and len(nums) == 1 and len(columns) == 1:
        return {"type": "number", "y": columns[0], "format": explain.kind_of(columns[0])}
    if not nums:
        return {"type": "table"}
    first = rows[0][0]
    if 0 not in nums or re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?|-Q[1-4])?", str(first)):
        x = 0
        ys = [i for i in nums if i != 0]
        if not ys:
            return {"type": "table"}
        is_time = bool(re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?|-Q[1-4])?", str(first)))
        if meta and meta.get("type") == "change" and "change" in columns:
            y = columns.index("change")
        elif meta and meta.get("type") in ("ranking", "trend"):
            y = ys[-1]
        else:
            y = ys[0]
        return {"type": "line" if is_time and len(rows) > 2 else "bar", "x": columns[x], "y": columns[y],
                "format": explain.kind_of(columns[y]), "diverging": any((r[y] or 0) < 0 for r in rows)}
    return {"type": "table"}


def _llm_sql(chat, question, db, first, last, log):
    hints = SAMPLE_HINTS if is_sample(db) else ""
    messages = [{"role": "system", "content": SQL_PROMPT.format(schema=schema.prompt_text(db), first=first or "?",
                                                                last=last, year=last.year, hints=hints)},
                {"role": "user", "content": question}]
    attempts = []
    for _ in range(3):
        reply = chat.ask_json(messages)
        sql = str(reply.get("sql", "")).strip()
        try:
            result = guard.run(db, sql)
            return result, attempts, reply.get("note", "")
        except guard.QueryError as error:
            attempts.append({"sql": sql, "error": str(error)})
            log(f"query refused: {error}")
            messages += [{"role": "assistant", "content": f'{{"sql": {sql!r}}}'},
                         {"role": "user", "content": f"That query failed: {error}. Fix it and return JSON again."}]
    raise AgentError("the AI could not write a working query: " + attempts[-1]["error"])


def _llm_answer(chat, question, result, lang):
    import json
    rows = result["rows"][:30]
    prompt = ANSWER_PROMPT.format(question=question, result=json.dumps({"columns": result["columns"], "rows": rows},
                                                                       ensure_ascii=False, default=str),
                                  language="Urdu (Urdu script)" if lang == "ur" else "the same language as the question",
                                  ur_hint="or lakh and crore rupees" if lang == "ur" else "")
    text = str(chat.ask_json([{"role": "user", "content": prompt}], temperature=0.3).get("answer", "")).strip()
    ok, bad = explain.numbers_ok(text, result["rows"], question)
    if not text or not ok:
        raise AgentError(f"the AI answer used a number that is not in the result ({bad})")
    return text


def ask(question, db, mode="auto", log=lambda m: None):
    question = " ".join(str(question or "").split())
    if len(question) < 3:
        raise AgentError("type a question first")
    if len(question) > 500:
        raise AgentError("the question is too long, keep it under 500 characters")
    started = time.perf_counter()
    lang = planner.language(question)
    first, last = data_range(db)
    services = llm.available() if mode in ("auto", "ai") else []
    result = meta = None
    engine, attempts, note, problems = "", [], "", []
    for service in services:
        try:
            chat = llm.Chat(service)
            result, attempts, note = _llm_sql(chat, question, db, first, last, log)
            engine = chat.name
            break
        except (llm.LLMError, AgentError) as error:
            problems.append(str(error))
            log(f"{service}: {error}")
    if result is None:
        if not is_sample(db):
            raise AgentError("This database needs the AI writer. Add a free Groq or Gemini key in Settings."
                             + (f" ({problems[-1]})" if problems else ""))
        try:
            sql, intent, meta = planner.plan(question, last, first)
        except planner.NotUnderstood:
            hint = ("The built in planner did not understand this question. Try one of the examples, or add a free "
                    "Groq or Gemini key in Settings so the AI can answer any question.")
            if problems:
                hint += f" (AI: {problems[-1]})"
            raise AgentError(hint) from None
        meta["order"] = intent["order"]
        result = guard.run(db, sql)
        engine = "Built in planner"
        note = "Read the question with the built in planner (no internet needed)."
    chart = chart_for(result["columns"], result["rows"], meta)
    answer, worded_by = None, "fixed sentence"
    if services and engine != "Built in planner":
        try:
            answer = _llm_answer(llm.Chat(engine.split()[0].lower()), question, result, lang)
            worded_by = engine
        except (llm.LLMError, AgentError) as error:
            log(f"answer: {error}")
    if answer is None:
        answer = explain.planned(meta, result["columns"], result["rows"], lang) if meta else \
            explain.generic(result["columns"], result["rows"], lang)
    checks = list(result["checks"])
    if attempts:
        checks.insert(0, f"Fixed after {len(attempts)} refused attempt{'s' if len(attempts) > 1 else ''}")
    if worded_by != "fixed sentence":
        checks.append("Every number in the answer appears in the result")
    return {"question": question, "language": lang, "engine": engine, "note": note, "sql": result["sql"],
            "columns": result["columns"], "rows": result["rows"][:500], "row_count": len(result["rows"]),
            "truncated": result["truncated"], "chart": chart, "answer": answer, "answer_by": worded_by,
            "checks": checks, "attempts": attempts, "seconds": round(time.perf_counter() - started, 2),
            "data_range": [str(first) if first else None, str(last)]}
