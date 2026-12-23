"""FastAPI backend: run index, summaries, touchdown points, violations and case drill-down."""
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from dispersion.run_shard import read_cases

from .store import Store, get_store, run_dir

app = FastAPI(title="Dispersion pipeline", version="1.0")
StoreDep = Annotated[Store, Depends(get_store)]
ViolationName = Literal["miss", "touchdown_speed", "out_of_propellant", "not_landed"]


@app.exception_handler(psycopg.OperationalError)
def database_down(request: Request, err: psycopg.OperationalError) -> JSONResponse:
    """DATABASE_URL is set but the server cannot be reached. Say so instead of hiding it."""
    return JSONResponse({"detail": "the database is not reachable"}, status_code=503)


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
