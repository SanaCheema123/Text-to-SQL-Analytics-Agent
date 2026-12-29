"""Offline self check: sample data, planner in English and Urdu, the read only guard and the dashboard."""
import shutil
import tempfile
from pathlib import Path


def run(log=print):
    from . import paths
    saved = (paths.DATA, paths.SETTINGS)
    tmp = Path(tempfile.mkdtemp(prefix="asksql_check_"))
    results = []

    def step(name, fn):
        try:
            detail = fn() or ""
            results.append(True)
            log(f"GREEN {name} {detail}")
        except Exception as error:                               # keep going and report
            results.append(False)
            log(f"RED   {name}: {error}")

    try:
        paths.DATA, paths.SETTINGS = tmp / "data", tmp / ".env"
        import os
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY"):
            os.environ.pop(k, None)
        from . import agent, guard, sampledb
        step("sample database", lambda: sampledb.build(force=True, log=lambda m: None) and "(2 years of orders)")
        db = paths.sample_db()

        def english():
            r = agent.ask("Which product lost the most margin last quarter?", db)
            assert r["rows"] and r["rows"][0][0] == "Solar Inverter 5 kW", r["rows"][:1]
            return f"({r['rows'][0][0]})"
        step("English question", english)

        def urdu():
            r = agent.ask("پچھلی سہ ماہی میں کس پروڈکٹ کا منافع سب سے زیادہ کم ہوا؟", db)
            assert r["language"] == "ur" and r["rows"][0][0] == "Solar Inverter 5 kW"
            return "(answered in Urdu)"
        step("Urdu question", urdu)

        def safety():
            for bad in ("DELETE FROM orders", "SELECT 1; DROP TABLE orders", "ATTACH DATABASE 'x' AS y"):
                try:
                    guard.run(db, bad)
                except guard.QueryError:
                    continue
                raise AssertionError(f"not refused: {bad}")
            return "(writes refused)"
        step("read only guard", safety)

        def dashboard():
            from .server import create_app
            app = create_app().test_client()
            assert app.get("/api/status").status_code == 200
            r = app.post("/api/ask", json={"question": "Top 5 cities by revenue this year"})
            assert r.status_code == 200 and len(r.get_json()["rows"]) == 5
            return "(ask and status work)"
        step("dashboard", dashboard)
    finally:
        paths.DATA, paths.SETTINGS = saved
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"{sum(results)} of {len(results)} checks passed")
    return all(results)
