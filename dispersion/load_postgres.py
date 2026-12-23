"""Load a finished run into PostgreSQL with COPY.

  DATABASE_URL=postgresql://... python -m dispersion.load_postgres runs/nominal
A run is loaded in one transaction, so a failure leaves nothing behind. Loading the same run
again does nothing. A different run under the same id is refused unless --replace is given.
"""
import argparse
import io
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
from psycopg import Connection
from psycopg.types.json import Jsonb

from .analysis import VIOLATIONS, flag_violations
from .config import config_from_dict
from .db import CASE_FIELDS, connect, init_schema
from .orchestrate import merge
from .run_shard import read_cases


class RunConflict(RuntimeError):
    """The database already holds a different run under this id."""


def load_run(conn: Connection, run_dir: Path, replace: bool = False) -> int:
    """Load one run and return the number of rows copied. Returns 0 if it was already loaded."""
    cfg = config_from_dict(json.loads((run_dir / "run.json").read_text())["config"])
    summary = merge(run_dir, cfg)                           # refuses incomplete runs
    cases = read_cases(run_dir)
    flags = flag_violations(cases, cfg.limits)
    for name in VIOLATIONS:
        cases[f"v_{name}"] = flags[name]
    cases.insert(0, "run_id", cfg.run_id)
    columns = ["run_id", *CASE_FIELDS]

    with conn.transaction():
        if replace:
            conn.execute("DELETE FROM runs WHERE run_id = %s", (cfg.run_id,))
        added = conn.execute(
            """INSERT INTO runs (run_id, guidance, seed, n_cases, violating_cases, case_hash, config, summary)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (run_id) DO NOTHING""",
            (cfg.run_id, cfg.guidance, cfg.seed, cfg.cases, summary["violating_cases"], cfg.case_hash(),
             Jsonb(cfg.to_dict()), Jsonb(summary))).rowcount
        if not added:
            old = conn.execute("SELECT case_hash, config->'limits' AS limits FROM runs WHERE run_id = %s",
                               (cfg.run_id,)).fetchone()
            if old["case_hash"] == cfg.case_hash() and old["limits"] == cfg.limits:
                return 0
            raise RunConflict(f"run '{cfg.run_id}' is already loaded with other settings. Use --replace.")
        buffer = io.BytesIO()
        pacsv.write_csv(pa.Table.from_pandas(cases[columns], preserve_index=False), buffer,
                        pacsv.WriteOptions(include_header=False))
        with conn.cursor().copy(f"COPY cases ({', '.join(columns)}) FROM STDIN (FORMAT csv)") as copy:
            copy.write(buffer.getvalue())
    conn.execute("ANALYZE cases")                           # fresh statistics, so the planner sees the run
    return len(cases)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dirs", nargs="+", type=Path)
    ap.add_argument("--replace", action="store_true", help="delete the stored run with this id first")
    a = ap.parse_args()
    with connect() as conn:
        init_schema(conn)
        conn.commit()
        for run_dir in a.run_dirs:
            try:
                rows = load_run(conn, run_dir, a.replace)
            except RunConflict as err:
                print(err, file=sys.stderr)
                return 1
            conn.commit()
            print(f"{run_dir.name}: loaded {rows:,} rows" if rows else f"{run_dir.name}: already loaded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
