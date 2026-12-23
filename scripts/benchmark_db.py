"""Time COPY loads of 10K and 100K rows and check the violations query plan. Needs DATABASE_URL.

Everything happens in a throwaway schema, so loaded runs are never touched.
"""
import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from psycopg import sql

import common
from dispersion.config import config_from_dict, load_config
from dispersion.db import connect, find_violations, init_schema, violations_query
from dispersion.load_postgres import load_run
from dispersion.orchestrate import run_local

SCHEMA = "dispersion_load_benchmark"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, nargs="+", default=[10_000, 100_000])
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    base = load_config(common.ROOT / "configs" / "high_wind.yaml").to_dict()
    name = sql.Identifier(SCHEMA)
    loads = []
    with tempfile.TemporaryDirectory() as tmp, connect() as conn:
        conn.autocommit = True
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(name))
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(name))
        conn.execute(sql.SQL("SET search_path TO {}").format(name))
        try:
            init_schema(conn)
            for rows in a.rows:
                cfg = config_from_dict({**base, "run_id": f"load_{rows}", "cases": rows, "shards": 8})
                run_dir = Path(tmp) / cfg.run_id
                run_local(run_dir, cfg)
                times = []
                for _ in range(a.repeats):
                    start = time.perf_counter()
                    copied = load_run(conn, run_dir, replace=True)
                    times.append(time.perf_counter() - start)
                    assert copied == rows
                wall = statistics.median(times)
                loads.append({"rows": rows, "load_s": wall, "all_load_s": times, "rows_per_s": rows / wall})
                print(f"{rows:>7} rows: {wall:.2f} s ({rows / wall:,.0f} rows/s)")
            run_id = f"load_{a.rows[-1]}"
            args = {"run_id": run_id, "min_miss": 0.0, "limit": 100, "offset": 0}
            plan = conn.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + violations_query(None), args).fetchone()
            report = plan["QUERY PLAN"][0]
            total, _ = find_violations(conn, run_id)
            version = conn.execute("SHOW server_version").fetchone()["server_version"]
        finally:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(name))
    common.write_result("db_load", {
        "postgres": version, "measures": "read Parquet, check, flag, COPY, commit and ANALYZE",
        "repeats": a.repeats, "loads": loads,
        "violations_query": {"rows_in_run": a.rows[-1], "flagged_rows": total,
                             "uses_partial_index": "cases_flagged" in json.dumps(report),
                             "execution_ms": report["Execution Time"]}})


if __name__ == "__main__":
    main()
