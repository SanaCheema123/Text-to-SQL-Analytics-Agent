"""Ask your database: questions in English or Urdu, checked SQL, a chart and a plain answer.

  python run.py dashboard  [--port 8100]
  python run.py ask "Which product lost the most margin last quarter?"
  python run.py sample     [--fresh]       build the sample company database
  python run.py check                       quick offline self test
"""
import argparse
import json
import sys

from asksql import paths


def main(argv=None):
    p = argparse.ArgumentParser(description="Ask your database")
    p.add_argument("step", choices=["dashboard", "ask", "sample", "check"])
    p.add_argument("question", nargs="?", default="")
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--fresh", action="store_true")
    a = p.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # Urdu answers on any console
    except AttributeError:
        pass
    paths.ensure_dirs()
    paths.load_settings()
    from asksql import sampledb
    if a.step == "check":
        from asksql import check
        return 0 if check.run() else 1
    sampledb.build(force=a.fresh and a.step == "sample")
    if a.step == "dashboard":
        from asksql import server
        server.serve(a.port)
    elif a.step == "ask":
        from asksql import agent, databases
        try:
            r = agent.ask(a.question, databases.active()[1])
        except Exception as error:                               # shown plainly on the command line
            print(f"RED {error}")
            return 1
        print(r["answer"])
        print(f"\n{r['sql']}\n\n{r['engine']} | {r['row_count']} rows | {r['seconds']} s")
        print(json.dumps(r["rows"][:5], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
