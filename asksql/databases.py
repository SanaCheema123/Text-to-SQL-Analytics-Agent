"""Which database the agent answers from: the sample, an uploaded SQLite file, or CSV files turned into SQLite."""
import csv
import io
import os
import re
import sqlite3
import time

from . import paths

UPLOADS = lambda: paths.DATA / "uploads"


class DatabaseError(Exception):
    pass


def active():
    choice = paths.read_json(paths.DATA / "active.json", {}) or {}
    name = choice.get("name", "sample")
    if name != "sample":
        path = UPLOADS() / name
        if path.exists():
            return name, path
    return "sample", paths.sample_db()


def use(name):
    if name != "sample" and not (UPLOADS() / name).exists():
        raise DatabaseError(f"there is no database called {name}")
    paths.write_json(paths.DATA / "active.json", {"name": name})
    return active()


def listing():
    out = [{"name": "sample", "title": "Sample company (appliances, 2 years)", "kind": "sample"}]
    if UPLOADS().exists():
        for f in sorted(UPLOADS().glob("*.db")):
            out.append({"name": f.name, "title": f.stem.replace("_", " "), "kind": "uploaded",
                        "size_mb": round(f.stat().st_size / 1e6, 1)})
    current = active()[0]
    for d in out:
        d["active"] = d["name"] == current
    return out


def _safe_name(text):
    return (re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_") or "data")[:40]


def save_sqlite(filename, data):
    if not data.startswith(b"SQLite format 3\x00"):
        raise DatabaseError("that file is not a SQLite database")
    UPLOADS().mkdir(parents=True, exist_ok=True)
    target = UPLOADS() / f"{_safe_name(os.path.splitext(filename)[0])}.db"
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    try:
        con = sqlite3.connect(tmp)
        tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type IN ('table','view')").fetchone()[0]
        con.close()
    except sqlite3.DatabaseError as error:
        tmp.unlink(missing_ok=True)
        raise DatabaseError(f"the database could not be opened: {error}") from None
    if not tables:
        tmp.unlink(missing_ok=True)
        raise DatabaseError("the database has no tables")
    os.replace(tmp, target)
    return target.name


def _type(values):
    def all_match(fn):
        seen = False
        for v in values:
            if v == "":
                continue
            seen = True
            try:
                fn(v)
            except ValueError:
                return False
        return seen
    if all_match(lambda v: int(v.replace(",", ""))):
        return "INTEGER"
    if all_match(lambda v: float(v.replace(",", ""))):
        return "REAL"
    return "TEXT"


def save_csvs(files, db_name):
    """files: list of (filename, bytes). Each CSV becomes one table."""
    if not files:
        raise DatabaseError("choose at least one CSV file")
    UPLOADS().mkdir(parents=True, exist_ok=True)
    target = UPLOADS() / f"{_safe_name(db_name or os.path.splitext(files[0][0])[0])}.db"
    tmp = target.with_suffix(".part")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        for filename, data in files:
            text = data.decode("utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(text)))
            if len(rows) < 2:
                raise DatabaseError(f"{filename} has no data rows")
            header = [_safe_name(h).lower() or f"column_{i + 1}" for i, h in enumerate(rows[0])]
            seen = set()
            for i, h in enumerate(header):
                while header[i] in seen:
                    header[i] += "_2"
                seen.add(header[i])
            body = [r + [""] * (len(header) - len(r)) for r in rows[1:] if any(c.strip() for c in r)]
            types = [_type([r[i] for r in body[:5000]]) for i in range(len(header))]
            table = _safe_name(os.path.splitext(filename)[0]).lower()
            con.execute(f'CREATE TABLE "{table}" ({", ".join(f"{h} {t}" for h, t in zip(header, types))})')

            def convert(v, t):
                if v == "":
                    return None
                if t == "INTEGER":
                    return int(v.replace(",", ""))
                if t == "REAL":
                    return float(v.replace(",", ""))
                return v
            con.executemany(f'INSERT INTO "{table}" VALUES ({", ".join("?" * len(header))})',
                            [[convert(r[i], types[i]) for i in range(len(header))] for r in body])
        con.commit()
    except (sqlite3.DatabaseError, DatabaseError) as error:
        con.close()
        tmp.unlink(missing_ok=True)
        raise DatabaseError(str(error)) from None
    con.close()
    os.replace(tmp, target)
    return target.name


def remove(name):
    if name == "sample":
        raise DatabaseError("the sample database cannot be removed")
    path = UPLOADS() / name
    if not path.exists():
        raise DatabaseError("that database no longer exists")
    path.unlink()
    if active()[0] == "sample":
        use("sample")


def history(add=None, limit=40):
    file = paths.DATA / "history.json"
    items = paths.read_json(file, []) or []
    if add:
        items = [add] + [i for i in items if i.get("question") != add.get("question")]
        items = items[:limit]
        paths.write_json(file, items)
    return items


def stamp():
    return time.strftime("%Y-%m-%d %H:%M")
