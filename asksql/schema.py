"""What the database contains, described for people (schema browser) and for the AI (prompt)."""
import sqlite3

from .guard import connect


def describe(db_path, samples=3):
    con = connect(db_path)
    try:
        objects = con.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') "
                              "AND name NOT LIKE 'sqlite_%' ORDER BY type DESC, name").fetchall()
        out = []
        for name, kind in objects:
            cols = _columns(con, name)
            try:
                count = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            except sqlite3.DatabaseError:
                count = None
            info = []
            for col, ctype in cols:
                example = []
                if ctype.upper() in ("TEXT", "") or ctype == "?":
                    try:
                        example = [r[0] for r in con.execute(
                            f'SELECT DISTINCT "{col}" FROM "{name}" WHERE "{col}" IS NOT NULL LIMIT {samples}')]
                    except sqlite3.DatabaseError:
                        pass
                info.append({"name": col, "type": ctype or "?", "examples": example})
            out.append({"name": name, "kind": kind, "rows": count, "columns": info})
        return out
    finally:
        con.close()


def _columns(con, name):
    """Column names and types without PRAGMA (the read only guard refuses PRAGMA)."""
    cur = con.execute(f'SELECT * FROM "{name}" LIMIT 1')
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    types = []
    for i in range(len(cols)):
        v = row[i] if row else None
        types.append("INTEGER" if isinstance(v, int) else "REAL" if isinstance(v, float) else "TEXT" if v is not None else "?")
    return list(zip(cols, types))


def prompt_text(db_path):
    lines = []
    for t in describe(db_path):
        cols = ", ".join(f"{c['name']} {c['type']}" + (f" (e.g. {', '.join(map(str, c['examples']))})" if c["examples"] else "")
                         for c in t["columns"])
        lines.append(f"{t['kind'].upper()} {t['name']} ({t['rows']} rows): {cols}")
    return "\n".join(lines)


def value_range(db_path, table, column):
    con = connect(db_path)
    try:
        return con.execute(f'SELECT MIN("{column}"), MAX("{column}") FROM "{table}"').fetchone()
    finally:
        con.close()
