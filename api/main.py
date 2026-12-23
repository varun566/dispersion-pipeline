"""FastAPI backend: run index, summaries, touchdowns, violations, cases, sensitivity and comparison."""
import json
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from dispersion.cases import INPUT_LABELS, INPUT_NAMES
from dispersion.run_shard import read_cases
from dispersion.sim import THRUST_MAX, THRUST_MIN, TRAJ_NAMES, simulate_paths

from .store import Store, get_store, run_dir

app = FastAPI(title="Dispersion pipeline", version="1.0")
StoreDep = Annotated[Store, Depends(get_store)]
RESULTS_DIR = Path(__file__).parents[1] / "results"
StudyName = Literal["convergence", "failure_rules", "guidance_comparison"]
ViolationName = Literal["miss", "touchdown_speed", "out_of_propellant", "not_landed"]


@app.exception_handler(psycopg.OperationalError)
def database_down(request: Request, err: psycopg.OperationalError) -> JSONResponse:
    """DATABASE_URL is set but the server cannot be reached. Say so instead of hiding it."""
    return JSONResponse({"detail": "the database is not reachable"}, status_code=503)


def require_replay(run: dict) -> None:
    """Flights are rebuilt from their stored inputs, which only the fast ZEM/ZEV kernel can do on request."""
    if run["config"]["guidance"] != "zemzev":
        raise HTTPException(409, "flight replay is only available for ZEM/ZEV runs")


def require_run(store: Store, run_id: str) -> dict:
    found = store.run(run_id)
    if found is None:
        raise HTTPException(404, f"run '{run_id}' not found")
    return found


@app.get("/health")
def health(store: StoreDep) -> dict:
    return {"status": "ok", "store": store.name, "runs": len(store.runs())}


@app.get("/runs")
def runs(store: StoreDep) -> list[dict]:
    return store.runs()


@app.get("/runs/{run_id}/summary")
def summary(run_id: str, store: StoreDep) -> dict:
    return require_run(store, run_id)


@app.get("/runs/{run_id}/touchdowns")
def touchdowns(run_id: str, store: StoreDep) -> dict:
    """Every touchdown point, read straight from Parquet as columns."""
    require_run(store, run_id)
    folder = run_dir(run_id)
    if folder is None:
        raise HTTPException(404, f"the Parquet files of run '{run_id}' are not on this machine")
    cases = read_cases(folder, ["case_id", "touch_x_m", "touch_y_m", "miss_m", "touchdown_mps", "fuel_kg"])
    return {"case_id": cases["case_id"].tolist(),
            **{name: cases[name].round(5).tolist() for name in cases.columns if name != "case_id"}}


@app.get("/runs/{run_id}/violations")
def violations(run_id: str, store: StoreDep, kind: ViolationName | None = None,
               min_miss: Annotated[float, Query(ge=0, allow_inf_nan=False)] = 0.0,
               limit: Annotated[int, Query(ge=1, le=1000)] = 100,
               offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    """Flagged cases, worst miss first."""
    require_run(store, run_id)
    total, rows = store.violations(run_id, kind, min_miss, limit, offset)
    return {"total": total, "rows": rows}


@app.get("/runs/{run_id}/cases/{case_id}")
def case(run_id: str, case_id: int, store: StoreDep) -> dict:
    require_run(store, run_id)
    found = store.case(run_id, case_id)
    if found is None:
        raise HTTPException(404, f"case {case_id} not found in run '{run_id}'")
    return found


@app.get("/runs/{run_id}/cases/{case_id}/trajectory")
def trajectory(run_id: str, case_id: int, store: StoreDep) -> dict:
    """Refly one stored case and return its time history, ten samples per second."""
    require_replay(require_run(store, run_id))
    found = case(run_id, case_id, store)
    path = simulate_paths(np.array([[found[n] for n in INPUT_NAMES]]), every_s=0.1)[0]
    return {"case_id": case_id, "thrust_limits_n": [THRUST_MIN, THRUST_MAX],
            **{name: path[:, j].round(4).tolist() for j, name in enumerate(TRAJ_NAMES)}}


@app.get("/runs/{run_id}/fan")
def fan(run_id: str, store: StoreDep, n: Annotated[int, Query(ge=1, le=300)] = 120) -> dict:
    """Paths of the first n cases, plus up to 25 of the worst flagged ones, for the flight view."""
    require_replay(require_run(store, run_id))
    folder = run_dir(run_id)
    if folder is None:
        raise HTTPException(404, f"the Parquet files of run '{run_id}' are not on this machine")
    cases = read_cases(folder, ["case_id", *INPUT_NAMES])
    _, rows = store.violations(run_id, None, 0.0, 1000, 0)
    flagged = {row["case_id"] for row in rows}
    worst = {row["case_id"] for row in rows[:25]}
    picked = cases[(cases["case_id"] < n) | cases["case_id"].isin(worst)]
    paths = simulate_paths(picked[list(INPUT_NAMES)].to_numpy())
    return {"every_s": 0.4, "first_n": min(n, len(cases)), "flights": [
        {"case_id": int(i), "flagged": int(i) in flagged, "t_end": round(float(p[-1, 0]), 2),
         "x": p[:, 1].round(1).tolist(), "y": p[:, 2].round(1).tolist(), "z": p[:, 3].round(1).tolist()}
        for i, p in zip(picked["case_id"], paths, strict=True)]}


@app.get("/runs/{run_id}/sensitivity")
def sensitivity(run_id: str, store: StoreDep) -> dict:
    require_run(store, run_id)
    folder = run_dir(run_id)
    if folder is None or not (folder / "sensitivity.json").exists():
        raise HTTPException(404, f"no sensitivity study for '{run_id}'. "
                                 f"Create it with: python -m dispersion.sensitivity runs/{run_id}")
    return json.loads((folder / "sensitivity.json").read_text())


@app.get("/compare")
def compare(a: str, b: str, store: StoreDep) -> dict:
    """Two runs side by side, the settings that differ, and B minus A for the headline numbers."""
    run_a, run_b = require_run(store, a), require_run(store, b)
    cfg_a, cfg_b = run_a["config"], run_b["config"]
    changed = [{"setting": k, "a": cfg_a[k], "b": cfg_b[k]}
               for k in ("seed", "cases", "guidance", "latin_hypercube") if cfg_a[k] != cfg_b[k]]
    changed += [{"setting": k, "a": cfg_a["inputs"][k], "b": cfg_b["inputs"][k]}
                for k in INPUT_NAMES if cfg_a["inputs"][k] != cfg_b["inputs"][k]]
    metrics = ("miss_m", "touchdown_mps", "fuel_kg", "flight_time_s", "max_tilt_deg")
    delta = {m: {q: run_b["summary"][m][q] - run_a["summary"][m][q] for q in ("p50", "p95", "p99", "max")}
             for m in metrics}
    return {"a": {"run_id": a, **run_a}, "b": {"run_id": b, **run_b}, "changed": changed, "delta": delta}


@app.get("/studies/{name}")
def study(name: StudyName) -> dict:
    """A committed study from results/."""
    path = RESULTS_DIR / f"{name}.json"
    if not path.exists():
        raise HTTPException(404, f"results/{name}.json does not exist yet")
    return json.loads(path.read_text())


@app.get("/inputs")
def inputs() -> list[dict]:
    """Plain-language name and unit of every dispersed input."""
    return [{"name": n, "label": INPUT_LABELS[n][0], "unit": INPUT_LABELS[n][1]} for n in INPUT_NAMES]
