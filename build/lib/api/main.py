"""FastAPI backend over the run directory."""
import json
import os
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException

from dispersion.analysis import flag_violations, summarize
from dispersion.run_shard import read_cases

app = FastAPI(title="Dispersion pipeline")


def load_cases(run_id: str) -> pd.DataFrame:
    folder = Path(os.environ.get("RUNS_DIR", "runs")) / run_id
    try:
        return read_cases(folder)
    except FileNotFoundError as err:
        raise HTTPException(404, f"run '{run_id}' not found") from err


@app.get("/runs")
def runs() -> list[dict]:
    root = Path(os.environ.get("RUNS_DIR", "runs"))
    return [json.loads(p.read_text())["config"] for p in sorted(root.glob("*/run.json"))]


@app.get("/runs/{run_id}/summary")
def summary(run_id: str) -> dict:
    return summarize(load_cases(run_id))


@app.get("/runs/{run_id}/touchdowns")
def touchdowns(run_id: str) -> dict:
    cases = load_cases(run_id)
    return {"case_id": cases.case_id.tolist(), "x": cases.touch_x_m.tolist(),
            "y": cases.touch_y_m.tolist()}


@app.get("/runs/{run_id}/violations")
def violations(run_id: str) -> list[dict]:
    cases = load_cases(run_id)
    return cases[flag_violations(cases).any(axis=1)].to_dict("records")
