"""PostgreSQL connection helpers and the queries used by the API."""
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .analysis import VIOLATIONS
from .cases import INPUT_NAMES
from .sim import OUTPUT_NAMES

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
CASE_FIELDS = ("case_id", *INPUT_NAMES, *OUTPUT_NAMES, *(f"v_{v}" for v in VIOLATIONS))

# `flagged` appears word for word so the planner can match the partial index.
VIOLATIONS_SQL = f"""
    SELECT {", ".join(CASE_FIELDS)} FROM cases
    WHERE run_id = %(run_id)s AND flagged AND miss_m >= %(min_miss)s {{kind}}
    ORDER BY miss_m DESC, case_id LIMIT %(limit)s OFFSET %(offset)s"""


def database_url() -> str | None:
    """Connection string from the environment. None means the app runs from files alone."""
    return os.environ.get("DATABASE_URL") or None


def connect(url: str | None = None) -> psycopg.Connection:
    """Open a connection that returns rows as dictionaries."""
    url = url or database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text())


def list_runs(conn: psycopg.Connection) -> list[dict]:
    return conn.execute("""SELECT run_id, guidance, seed, n_cases, violating_cases,
                                  config->>'description' AS description
                           FROM runs ORDER BY run_id""").fetchall()


def get_run(conn: psycopg.Connection, run_id: str) -> dict | None:
    return conn.execute("SELECT * FROM runs WHERE run_id = %s", (run_id,)).fetchone()


def get_case(conn: psycopg.Connection, run_id: str, case_id: int) -> dict | None:
    return conn.execute(f"SELECT {', '.join(CASE_FIELDS)} FROM cases WHERE run_id = %s AND case_id = %s",
                        (run_id, case_id)).fetchone()


def violations_query(kind: str | None) -> str:
    """SQL for the violations list. `kind` is checked against a fixed list before it enters the SQL."""
    if kind is not None and kind not in VIOLATIONS:
        raise ValueError(f"unknown violation '{kind}'. Choose from: {', '.join(VIOLATIONS)}")
    return VIOLATIONS_SQL.format(kind=f"AND v_{kind}" if kind else "")


def find_violations(conn: psycopg.Connection, run_id: str, kind: str | None = None, min_miss: float = 0.0,
                    limit: int = 100, offset: int = 0) -> tuple[int, list[dict]]:
    """Flagged cases, worst miss first. Returns (number of matches, one page of rows)."""
    args = {"run_id": run_id, "min_miss": min_miss, "limit": limit, "offset": offset}
    sql = violations_query(kind)
    rows = conn.execute(sql, args).fetchall()
    where = sql[sql.index("FROM cases"):sql.index("ORDER BY")]
    total = conn.execute(f"SELECT count(*) AS n {where}", args).fetchone()["n"]
    return total, rows
