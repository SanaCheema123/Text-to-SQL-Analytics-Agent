"""Checks every query before it runs and runs it with no way to change the data.

1. one statement only, starting with SELECT or WITH
2. the database is opened read only, and an authorizer refuses anything but reading
3. SQLite must be able to plan the query (EXPLAIN), which catches wrong table or column names
4. a time limit and a row limit protect the computer from runaway queries
"""
import re
import sqlite3
import time
from pathlib import Path

MAX_ROWS = 1000
TIME_LIMIT = 8.0
ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
BLOCKED_WORDS = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex|"
                           r"analyze|begin|commit|rollback|savepoint|release|load_extension)\b", re.I)


class QueryError(Exception):
    """The query was refused or failed; the message says why in plain words."""


def strip_comments(sql):
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def clean(sql):
    """The query without fences, comments and the final semicolon, or a QueryError."""
    text = str(sql or "").strip()
    text = re.sub(r"^```(?:sql)?|```$", "", text, flags=re.I | re.M).strip()
    text = strip_comments(text).strip().rstrip(";").strip()
    if not text:
        raise QueryError("the query is empty")
    outside = re.sub(r"'(?:[^']|'')*'", "''", text)                 # ignore text inside quotes
    if ";" in outside:
        raise QueryError("only one statement is allowed")
    if not re.match(r"(?is)^\s*(select|with)\b", outside):
        raise QueryError("only SELECT queries are allowed")
    word = BLOCKED_WORDS.search(outside)
    if word:
        raise QueryError(f"'{word.group(0).upper()}' is not allowed, the agent can only read data")
    return text


def _authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in ALLOWED else sqlite3.SQLITE_DENY


def connect(db_path):
    path = Path(db_path).resolve()
    if not path.exists():
        raise QueryError(f"the database file {path.name} was not found")
    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, check_same_thread=False)
    con.set_authorizer(_authorizer)
    return con


def run(db_path, sql, max_rows=MAX_ROWS, time_limit=TIME_LIMIT):
    """Returns {sql, columns, rows, truncated, ms, checks}."""
    text = clean(sql)
    checks = ["One read only SELECT statement"]
    con = connect(db_path)
    try:
        try:
            con.execute(f"EXPLAIN {text}")
        except sqlite3.DatabaseError as error:
            raise QueryError(_plain(error)) from None
        checks.append("Tables and columns exist (SQLite planned the query)")
        started = time.perf_counter()
        con.set_progress_handler(lambda: 1 if time.perf_counter() - started > time_limit else 0, 20000)
        try:
            cur = con.execute(text)
            rows = cur.fetchmany(max_rows + 1)
        except sqlite3.OperationalError as error:
            if "interrupted" in str(error):
                raise QueryError(f"the query took longer than {time_limit:g} seconds and was stopped") from None
            raise QueryError(_plain(error)) from None
        except sqlite3.DatabaseError as error:
            raise QueryError(_plain(error)) from None
        ms = round((time.perf_counter() - started) * 1000, 1)
        columns = [d[0] for d in cur.description or []]
        truncated = len(rows) > max_rows
        checks.append(f"Ran read only in {ms:g} ms")
        return {"sql": text, "columns": columns, "rows": [list(r) for r in rows[:max_rows]], "truncated": truncated,
                "ms": ms, "checks": checks}
    finally:
        con.close()


def _plain(error):
    text = str(error)
    if "not authorized" in text:
        return "the query tried to do something other than reading data"
    return text
