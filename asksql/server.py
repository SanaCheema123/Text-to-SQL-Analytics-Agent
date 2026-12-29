"""Dashboard server: python run.py dashboard"""
import re
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from . import agent, databases, guard, llm, paths, sampledb, schema

WEB = Path(__file__).resolve().parent / "web"
EXAMPLES = {
    "en": ["Which product lost the most margin last quarter?", "Top 5 cities by revenue this year",
           "Show the monthly revenue trend", "Margin % by category last quarter", "What is the return rate by category?",
           "Which channel has the highest average order value?", "Which category grew the most in revenue last quarter?",
           "How many orders did Karachi place last month?"],
    "ur": ["پچھلی سہ ماہی میں کس پروڈکٹ کا منافع سب سے زیادہ کم ہوا؟", "اس سال کس شہر میں سب سے زیادہ فروخت ہوئی؟",
           "ماہانہ فروخت کا رجحان دکھائیں", "Pichli quarter mein kis category ka munafa sab se zyada kam hua?"],
}


def create_app():
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
    paths.ensure_dirs()
    paths.load_settings()
    sampledb.build(log=lambda m: None)

    def fail(message, code=400):
        return jsonify(error=message), code

    @app.errorhandler(agent.AgentError)
    @app.errorhandler(guard.QueryError)
    @app.errorhandler(databases.DatabaseError)
    def bad(error):
        return fail(str(error))

    @app.errorhandler(404)
    def missing(_):
        return fail("not found", 404)

    @app.errorhandler(405)
    def method(_):
        return fail("this address needs a different request method", 405)

    @app.errorhandler(413)
    def too_big(_):
        return fail("the file is larger than 200 MB")

    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html")

    @app.get("/static/<path:name>")
    def static_file(name):
        return send_from_directory(WEB, name)

    @app.get("/api/status")
    def status():
        name, path = databases.active()
        first, last = agent.data_range(path)
        return jsonify(database=name, databases=databases.listing(), sample=agent.is_sample(path),
                       ai={s: s in llm.available() for s in llm.SERVICES}, examples=EXAMPLES,
                       data_range=[str(first) if first else None, str(last)] if agent.is_sample(path) else None,
                       history=databases.history())

    @app.post("/api/ask")
    def ask():
        body = request.get_json(silent=True) or {}
        name, path = databases.active()
        mode = body.get("mode", "auto")
        if mode not in ("auto", "ai", "planner"):
            return fail("unknown mode")
        result = agent.ask(body.get("question", ""), path, mode)
        result["database"] = name
        databases.history({"question": result["question"], "answer": result["answer"], "when": databases.stamp(),
                           "database": name})
        return jsonify(result)

    @app.post("/api/run_sql")
    def run_sql():
        """Lets an analyst edit the SQL and run it again, with the same read only checks."""
        body = request.get_json(silent=True) or {}
        _, path = databases.active()
        result = guard.run(path, body.get("sql", ""))
        result["chart"] = agent.chart_for(result["columns"], result["rows"])
        lang = "ur" if re.search(r"[\u0600-\u06FF]", body.get("question", "")) else "en"
        from .explain import generic
        result["answer"] = generic(result["columns"], result["rows"], lang)
        result["row_count"] = len(result["rows"])
        return jsonify(result)

    @app.get("/api/schema")
    def schema_view():
        _, path = databases.active()
        return jsonify(tables=schema.describe(path))

    @app.post("/api/use")
    def use():
        name, _ = databases.use((request.get_json(silent=True) or {}).get("name", "sample"))
        return jsonify(ok=True, database=name)

    @app.post("/api/upload")
    def upload():
        files = request.files.getlist("files")
        if not files or not files[0].filename:
            return fail("choose a SQLite file or one or more CSV files")
        first = files[0].filename.lower()
        if first.endswith((".db", ".sqlite", ".sqlite3")):
            name = databases.save_sqlite(files[0].filename, files[0].read())
        elif all(f.filename.lower().endswith(".csv") for f in files):
            name = databases.save_csvs([(f.filename, f.read()) for f in files], request.form.get("name", ""))
        else:
            return fail("upload a .db or .sqlite file, or CSV files")
        databases.use(name)
        return jsonify(ok=True, database=name)

    @app.post("/api/remove_db")
    def remove_db():
        databases.remove((request.get_json(silent=True) or {}).get("name", ""))
        return jsonify(ok=True)

    @app.post("/api/settings")
    def settings():
        body = request.get_json(silent=True) or {}
        for service, info in llm.SERVICES.items():
            key = (body.get(f"{service}_key") or "").strip()
            if key:
                if not re.fullmatch(r"[A-Za-z0-9_\-.]{20,200}", key):
                    return fail(f"that does not look like a {info['title']} key")
                paths.save_setting(info["key"], key)
        if body.get("remove_keys"):
            for info in llm.SERVICES.values():
                paths.save_setting(info["key"], "")
        return jsonify(ok=True, ai={s: s in llm.available() for s in llm.SERVICES})

    @app.post("/api/test_key")
    def test_key():
        service = (request.get_json(silent=True) or {}).get("service")
        if service not in llm.SERVICES:
            return fail("unknown service")
        ok, message = llm.test_key(service)
        return jsonify(ok=ok, message=message)

    return app


def serve(port=8100, log=print):
    from waitress import serve as run
    log(f"Dashboard ready at http://127.0.0.1:{port}  (press Ctrl+C to stop)")
    run(create_app(), host="127.0.0.1", port=port, threads=6)
