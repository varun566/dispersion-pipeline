"""Where the API reads the run index and filtered cases from.

PostgresStore is used when DATABASE_URL is set. FileStore gives the same answers from the run
folders, so the app also works with no database. Bulk touchdown points always come from Parquet.
"""
import json
import os
from pathlib import Path
from typing import Protocol

import pandas as pd

from dispersion import db
from dispersion.analysis import VIOLATIONS, flag_violations, summarize
from dispersion.config import RUN_ID_PATTERN
from dispersion.run_shard import read_cases


def runs_root() -> Path:
    return Path(os.environ.get("RUNS_DIR", "runs"))


def run_dir(run_id: str) -> Path | None:
    """Folder of a run, or None. The id is checked first, so it can never point outside the root."""
    folder = runs_root() / run_id
    return folder if RUN_ID_PATTERN.fullmatch(run_id) and (folder / "run.json").exists() else None


class Store(Protocol):
    name: str

    def runs(self) -> list[dict]: ...
    def run(self, run_id: str) -> dict | None: ...
    def case(self, run_id: str, case_id: int) -> dict | None: ...
    def violations(self, run_id: str, kind: str | None, min_miss: float,
                   limit: int, offset: int) -> tuple[int, list[dict]]: ...


class PostgresStore:
    name = "postgres"

    def runs(self) -> list[dict]:
        with db.connect() as conn:
            return db.list_runs(conn)

    def run(self, run_id: str) -> dict | None:
        with db.connect() as conn:
            row = db.get_run(conn, run_id)
        return row and {"config": row["config"], "summary": row["summary"]}

    def case(self, run_id: str, case_id: int) -> dict | None:
        with db.connect() as conn:
            return db.get_case(conn, run_id, case_id)

    def violations(self, run_id: str, kind: str | None, min_miss: float,
                   limit: int, offset: int) -> tuple[int, list[dict]]:
        with db.connect() as conn:
            return db.find_violations(conn, run_id, kind, min_miss, limit, offset)


class FileStore:
    name = "files"

    def _config(self, run_id: str) -> dict:
        return json.loads((runs_root() / run_id / "run.json").read_text())["config"]

    def _flagged(self, run_id: str) -> pd.DataFrame:
        """All cases of a run with the same v_* columns the database has."""
        cases = read_cases(runs_root() / run_id)
        flags = flag_violations(cases, self._config(run_id)["limits"])
        return cases.join(flags.add_prefix("v_"))[list(db.CASE_FIELDS)]

    def runs(self) -> list[dict]:
        found = []
        for path in sorted(runs_root().glob("*/run_summary.json")):   # only merged, checked runs
            cfg, summary = self._config(path.parent.name), json.loads(path.read_text())
            found.append({"run_id": path.parent.name, "guidance": cfg["guidance"], "seed": cfg["seed"],
                          "n_cases": cfg["cases"], "violating_cases": summary["violating_cases"],
                          "description": cfg["description"]})
        return found

    def run(self, run_id: str) -> dict | None:
        folder = run_dir(run_id)
        if folder is None:
            return None
        config, merged = self._config(run_id), folder / "run_summary.json"
        summary = (json.loads(merged.read_text()) if merged.exists()
                   else summarize(read_cases(folder), config["limits"]))
        return {"config": config, "summary": summary}

    def case(self, run_id: str, case_id: int) -> dict | None:
        cases = self._flagged(run_id)
        rows = cases[cases["case_id"] == case_id].to_dict("records")
        return rows[0] if rows else None

    def violations(self, run_id: str, kind: str | None, min_miss: float,
                   limit: int, offset: int) -> tuple[int, list[dict]]:
        cases = self._flagged(run_id)
        flags = cases[[f"v_{v}" for v in VIOLATIONS]]
        keep = (flags[f"v_{kind}"] if kind else flags.any(axis=1)) & (cases["miss_m"] >= min_miss)
        found = cases[keep].sort_values(["miss_m", "case_id"], ascending=[False, True])
        return len(found), found.iloc[offset:offset + limit].to_dict("records")


def get_store() -> Store:
    return PostgresStore() if db.database_url() else FileStore()
