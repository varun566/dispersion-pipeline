"""Run one shard of a dispersion run and write it to Parquet.

  python -m dispersion.run_shard --config configs/nominal.yaml --shard 0
Inside a SLURM array the shard index comes from SLURM_ARRAY_TASK_ID.
A shard that already has a valid file is skipped, so any task can be rerun safely.
"""
import argparse
import io
import json
import os
import platform
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numba
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .cases import INPUT_NAMES, sample_cases
from .config import GUIDANCE_NAMES, ConfigError, RunConfig, load_config
from .guidance_plugins import get_plugin
from .sim import OUTPUT_NAMES

CASE_COLUMNS = ("case_id", "guidance", *INPUT_NAMES, *OUTPUT_NAMES)


def shard_case_ids(n_cases: int, n_shards: int, shard: int) -> np.ndarray:
    """Contiguous block of case ids for one shard. Blocks differ in size by at most one."""
    return np.array_split(np.arange(n_cases), n_shards)[shard]


def build_table(case_ids: np.ndarray, params: np.ndarray, outputs: np.ndarray,
                guidance: str = "zemzev") -> pd.DataFrame:
    """One row per case: id, guidance law, inputs, outputs."""
    table = pd.DataFrame({"case_id": case_ids.astype(np.int64), "guidance": guidance})
    table[list(INPUT_NAMES)] = params
    table[list(OUTPUT_NAMES)] = outputs
    return table.astype({"landed": bool, "out_of_propellant": bool})


def prepare_run(run_dir: Path, cfg: RunConfig) -> None:
    """Create the run folder and store the full resolved config, so the run can be repeated exactly."""
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {"config": cfg.to_dict(), "case_hash": cfg.case_hash(),
            "versions": {"python": platform.python_version(), "numpy": np.__version__,
                         "numba": numba.__version__, "pyarrow": pa.__version__},
            "platform": f"{platform.system()} {platform.machine()}"}
    path = run_dir / "run.json"
    if path.exists():
        old = json.loads(path.read_text())
        if old["case_hash"] != cfg.case_hash() or old["config"]["shards"] != cfg.shards:
            raise ConfigError(f"{run_dir} already holds a run with different settings. "
                              "Use another run_id or delete the folder.")
        return                                              # keep the metadata of the first writer
    write_atomic(path, json.dumps(meta, indent=2).encode())


def write_atomic(path: Path, data: bytes) -> None:
    """Write through a temporary file, so a killed job never leaves a half-written result."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def shard_path(run_dir: Path, shard: int) -> Path:
    return run_dir / f"shard-{shard:05d}.parquet"


def read_cases(run_dir: Path, columns: list[str] | None = None) -> pd.DataFrame:
    """All finished cases of a run, in case order."""
    files = sorted(run_dir.glob("shard-*.parquet"))
    if not files:
        raise FileNotFoundError(f"no shards in {run_dir}")
    return pd.concat([pq.read_table(f, columns=columns).to_pandas() for f in files], ignore_index=True)


def status_path(run_dir: Path, shard: int) -> Path:
    return run_dir / "status" / f"shard-{shard:05d}.json"


def shard_is_done(run_dir: Path, cfg: RunConfig, shard: int) -> bool:
    """True when the shard file exists, can be read in full, and holds exactly the expected cases."""
    path = shard_path(run_dir, shard)
    if not path.exists():
        return False
    try:
        table = pq.read_table(path)                         # reads every column, so truncation is caught
    except (OSError, pa.ArrowException):
        return False
    return (table.column_names == list(CASE_COLUMNS)
            and table.schema.metadata is not None
            and table.schema.metadata.get(b"case_hash") == cfg.case_hash().encode()
            and np.array_equal(table["case_id"].to_numpy(), shard_case_ids(cfg.cases, cfg.shards, shard)))


def simulate_shard(cfg: RunConfig, shard: int) -> bytes:
    """Fly the cases of one shard and return the Parquet file as bytes."""
    ids = shard_case_ids(cfg.cases, cfg.shards, shard)
    params = sample_cases(cfg.seed, ids, cfg.inputs, cfg.latin_hypercube, cfg.cases)
    frame = build_table(ids, params, get_plugin(cfg.guidance).run(params), cfg.guidance)
    table = pa.Table.from_pandas(frame, preserve_index=False)
    table = table.replace_schema_metadata({"case_hash": cfg.case_hash()})
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def run_shard(run_dir: Path, cfg: RunConfig, shard: int, retries: int = 0) -> bool:
    """Make sure one shard exists. Returns False when a valid file was already there.

    A failed attempt is retried `retries` times. The status file records every error, and the
    last one is raised again so SLURM marks the task as failed.
    """
    if not 0 <= shard < cfg.shards:
        raise ValueError(f"shard {shard} is outside 0..{cfg.shards - 1}")
    prepare_run(run_dir, cfg)
    if shard_is_done(run_dir, cfg, shard):
        return False
    started, clock, errors = _now(), time.perf_counter(), []
    status = {"shard": shard, "state": "running", "started_at": started, "host": platform.node(),
              "slurm_job_id": os.environ.get("SLURM_ARRAY_JOB_ID"),
              "cases": len(shard_case_ids(cfg.cases, cfg.shards, shard))}

    def save(**changes) -> None:
        write_atomic(status_path(run_dir, shard),
                     json.dumps({**status, "errors": errors, **changes}, indent=2).encode())

    save()
    for attempt in range(1, retries + 2):
        try:
            write_atomic(shard_path(run_dir, shard), simulate_shard(cfg, shard))
        except Exception as err:
            errors.append(f"attempt {attempt}: {type(err).__name__}: {err}")
            if attempt > retries:
                save(state="failed", ended_at=_now(), attempts=attempt)
                raise
        else:
            save(state="done", ended_at=_now(), attempts=attempt, wall_s=time.perf_counter() - clock)
            return True
    raise AssertionError("unreachable")


def with_guidance(cfg: RunConfig, guidance: str | None) -> RunConfig:
    """Same run with another guidance law, stored under its own run id."""
    if guidance is None or guidance == cfg.guidance:
        return cfg
    return replace(cfg, guidance=guidance, run_id=f"{cfg.run_id}_{guidance}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="YAML run file")
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--shard", type=int, default=int(os.environ.get("SLURM_ARRAY_TASK_ID", 0)))
    ap.add_argument("--guidance", choices=GUIDANCE_NAMES,
                    help="override the config. The law is added to the run id, because the results differ")
    ap.add_argument("--retries", type=int, default=1)
    a = ap.parse_args()
    cfg = with_guidance(load_config(a.config), a.guidance)
    ran = run_shard(Path(a.runs_dir) / cfg.run_id, cfg, a.shard, a.retries)
    print(f"{cfg.run_id} shard {a.shard}: {'done' if ran else 'already complete, skipped'}")


if __name__ == "__main__":
    main()
