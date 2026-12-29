from datetime import date

import pytest

from asksql import agent, explain, guard, llm, planner

LATEST = date(2026, 12, 26)


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders", "UPDATE products SET list_price = 0", "DROP TABLE orders", "SELECT 1; DELETE FROM orders",
    "ATTACH DATABASE 'x.db' AS x", "PRAGMA writable_schema = 1", "SELECT * FROM no_such_table",
    "SELECT load_extension('evil')", "INSERT INTO regions VALUES (9, 'x')",
])
def test_guard_refuses_anything_but_reading(sample, sql):
    with pytest.raises(guard.QueryError):
        guard.run(sample, sql)


def test_guard_runs_reads_and_limits_rows(sample):
    r = guard.run(sample, "-- comment\nSELECT order_id FROM orders;", max_rows=10)
    assert len(r["rows"]) == 10 and r["truncated"] and r["columns"] == ["order_id"]
    assert guard.run(sample, "SELECT 'a;b' AS x")["rows"] == [["a;b"]]
    with pytest.raises(guard.QueryError, match="longer than"):
        guard.run(sample, "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT count(*) FROM c",
                  time_limit=0.5)


def test_periods_follow_the_data():
    assert planner.find_period(" last quarter ", LATEST)["label"] == "Q3 2026"
    assert planner.find_period(" this year ", LATEST)["label"] == "2026 so far"
    assert planner.find_period(" q1 2025 ", LATEST)["start"] == date(2025, 1, 1)
    assert planner.find_period(" last month ", LATEST)["label"] == "November 2026"
    assert planner.previous(planner.find_period(" q1 2026 ", LATEST))["label"] == "Q4 2025"


@pytest.mark.parametrize("question, metric, dim, change", [
    ("Which product lost the most margin last quarter?", "margin", "product", "drop"),
    ("پچھلی سہ ماہی میں کس پروڈکٹ کا منافع سب سے زیادہ کم ہوا؟", "margin", "product", "drop"),
    ("Pichli quarter mein kis category ka munafa sab se zyada kam hua?", "margin", "category", "drop"),
    ("Top 5 cities by revenue this year", "revenue", "city", None),
    ("Show the monthly revenue trend", "revenue", "month", None),
    ("Margin % by category last quarter", "margin_pct", "category", None),
    ("What is the return rate by category?", "return_rate", "category", None),
    ("How many orders in Karachi last month?", "orders", None, None),
])
def test_planner_reads_questions(question, metric, dim, change):
    i = planner.read(question, LATEST)
    assert (i["metric"], i["dimension"], i["change"]) == (metric, dim, change)


def test_planted_margin_problem_is_found_in_both_languages(sample, no_keys):
    for q in ("Which product lost the most margin last quarter?", "پچھلی سہ ماہی میں کس پروڈکٹ کا منافع سب سے زیادہ کم ہوا؟"):
        r = agent.ask(q, sample)
        assert r["rows"][0][0] == "Solar Inverter 5 kW" and r["chart"]["type"] == "bar" and r["chart"]["diverging"]
        assert "Solar Inverter 5 kW" in r["answer"]
    assert "کروڑ" in r["answer"] or "لاکھ" in r["answer"]


def test_trend_uses_complete_months_and_draws_a_line(sample, no_keys):
    r = agent.ask("Show the monthly revenue trend", sample)
    assert r["chart"]["type"] == "line" and len(r["rows"]) == 12 and r["rows"][-1][0] == "2026-11"


def test_unknown_question_without_key_explains_what_to_do(sample, no_keys):
    with pytest.raises(agent.AgentError, match="key"):
        agent.ask("tell me a joke", sample)


def test_ai_writes_sql_fixes_errors_and_answer_is_checked(sample, no_keys, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g" * 30)
    replies = iter([{"sql": "SELECT city, SUM(revnue) FROM sales GROUP BY city"},          # typo, refused
                    {"sql": "SELECT city, SUM(revenue) AS revenue FROM sales GROUP BY city ORDER BY revenue DESC LIMIT 3"},
                    {"answer": "Karachi sold the most, PKR 999 billion."}])                  # made up number
    monkeypatch.setattr(llm.Chat, "model", lambda self: "test-model")
    monkeypatch.setattr(llm.Chat, "ask_json", lambda self, messages, **kw: next(replies))
    r = agent.ask("Which city sells the most?", sample)
    assert r["engine"] == "Groq test-model" and r["rows"][0][0] == "Karachi"
    assert r["attempts"] and "no such column" in r["attempts"][0]["error"]
    assert r["answer_by"] == "fixed sentence" and "Karachi" in r["answer"]


def test_ai_answer_with_true_numbers_is_kept(sample, no_keys, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g" * 30)
    top = guard.run(sample, "SELECT city, SUM(revenue) AS revenue FROM sales GROUP BY city ORDER BY revenue DESC LIMIT 1")
    millions = round(top["rows"][0][1] / 1e6, 1)
    replies = iter([{"sql": "SELECT city, SUM(revenue) AS revenue FROM sales GROUP BY city ORDER BY revenue DESC LIMIT 3"},
                    {"answer": f"Karachi leads with about PKR {millions} million in sales."}])
    monkeypatch.setattr(llm.Chat, "model", lambda self: "test-model")
    monkeypatch.setattr(llm.Chat, "ask_json", lambda self, messages, **kw: next(replies))
    r = agent.ask("Which city sells the most?", sample)
    assert r["answer_by"] == "Groq test-model" and str(millions) in r["answer"]


def test_number_check():
    rows = [["Karachi", 461915318.0], ["Lahore", 408000000.0]]
    assert explain.numbers_ok("Karachi made PKR 461.9M, Lahore 408M in 2026.", rows, "")[0]
    assert not explain.numbers_ok("Karachi made PKR 512M.", rows, "")[0]


def test_dashboard_and_csv_upload(sample, no_keys, monkeypatch):
    import shutil
    from asksql import paths
    from asksql.server import create_app
    paths.DATA.mkdir(parents=True, exist_ok=True)
    shutil.copy(sample, paths.sample_db())
    app = create_app().test_client()
    assert app.get("/api/status").get_json()["sample"] is True
    r = app.post("/api/ask", json={"question": "Top 3 categories by margin last quarter"}).get_json()
    assert len(r["rows"]) == 3
    assert app.post("/api/run_sql", json={"sql": "DELETE FROM orders"}).status_code == 400
    import io
    data = {"files": (io.BytesIO(b"shop,day,amount\nA,2026-01-01,100\nB,2026-01-02,250\n"), "shop_sales.csv"), "name": "shop"}
    up = app.post("/api/upload", data=data, content_type="multipart/form-data").get_json()
    assert up["database"] == "shop.db"
    tables = app.get("/api/schema").get_json()["tables"]
    assert tables[0]["name"] == "shop_sales" and [c["type"] for c in tables[0]["columns"]] == ["TEXT", "TEXT", "INTEGER"]
    assert "key" in app.post("/api/ask", json={"question": "total amount"}).get_json()["error"]
    assert app.post("/api/use", json={"name": "sample"}).status_code == 200
