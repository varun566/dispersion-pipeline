"""Run every shard of a config, on SLURM or on this machine, then check and merge the result.

  python -m dispersion.orchestrate submit --config configs/nominal.yaml
  python -m dispersion.orchestrate status --config configs/nominal.yaml
  python -m dispersion.orchestrate merge  --config configs/nominal.yaml
  python -m dispersion.orchestrate local  --config configs/nominal.yaml
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from .analysis import summarize
from .config import GUIDANCE_NAMES, RunConfig, load_config
from .run_shard import (
    CASE_COLUMNS,
    prepare_run,
    read_cases,
    run_shard,
    shard_is_done,
    shard_path,
    status_path,
    with_guidance,
    write_atomic,
)

SBATCH_FILE = Path(__file__).parents[1] / "slurm" / "run_array.sbatch"


class MergeError(RuntimeError):
    """The shards do not add up to exactly one row per case."""


def pending_shards(run_dir: Path, cfg: RunConfig) -> list[int]:
    return [s for s in range(cfg.shards) if not shard_is_done(run_dir, cfg, s)]


def array_spec(shards: list[int]) -> str:
    """Compact SLURM array range: [0, 1, 2, 5] becomes '0-2,5'."""
    parts, start = [], None
    for i, s in enumerate(shards):
        start = s if start is None else start
        if i + 1 == len(shards) or shards[i + 1] != s + 1:
            parts.append(str(start) if start == s else f"{start}-{s}")
            start = None
    return ",".join(parts)


def submit(config_path: str, run_dir: Path, cfg: RunConfig, max_parallel: int | None = None) -> str | None:
    """Send the missing shards to SLURM as one array. Returns the job id, or None if nothing is missing."""
    prepare_run(run_dir, cfg)
    todo = pending_shards(run_dir, cfg)
    if not todo:
        return None
    log_dir = run_dir / "logs"
    log_dir.mkdir(exist_ok=True)
    spec = array_spec(todo) + (f"%{max_parallel}" if max_parallel else "")
    command = ["sbatch", "--parsable", f"--array={spec}", f"--job-name=disp-{cfg.run_id}",
               f"--output={log_dir.resolve()}/%a.log", str(SBATCH_FILE), str(Path(config_path).resolve()),
               str(run_dir.parent.resolve()), cfg.guidance]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"sbatch failed: {done.stderr.strip()}")
    return done.stdout.strip().split(";")[0]


def status(run_dir: Path, cfg: RunConfig) -> dict:
    """Count shards by state and list the errors of the failed ones."""
    counts = {"done": 0, "running": 0, "failed": 0, "not_started": 0}
    errors = {}
    for s in range(cfg.shards):
        path = status_path(run_dir, s)
        record = json.loads(path.read_text()) if path.exists() else {"state": "not_started"}
        state = record["state"]
        if state == "done" and not shard_path(run_dir, s).exists():
            state = "not_started"                           # the data was deleted after the run
        counts[state] += 1
        if state == "failed":
            errors[s] = record["errors"]
    return {"run_id": cfg.run_id, "shards": cfg.shards, **counts, "errors": errors}


def merge(run_dir: Path, cfg: RunConfig) -> dict:
    """Check that every case id is present exactly once, then write run_summary.json."""
    missing = pending_shards(run_dir, cfg)
    if missing:
        raise MergeError(f"{len(missing)} shard(s) missing or damaged: {array_spec(missing)}")
    files = sorted(run_dir.glob("shard-*.parquet"))
    ids = np.concatenate([pq.read_table(f, columns=["case_id"])["case_id"].to_numpy() for f in files])
    unique, counts = np.unique(ids, return_counts=True)
    if (counts > 1).any():
        raise MergeError(f"{int((counts > 1).sum())} case id(s) appear more than once")
    if not np.array_equal(unique, np.arange(cfg.cases)):
        raise MergeError(f"expected case ids 0 to {cfg.cases - 1}, found {unique.size} different ids")
    summary = {"run_id": cfg.run_id, "guidance": cfg.guidance, "case_hash": cfg.case_hash(),
               "shards": cfg.shards, "unique_case_ids": int(unique.size),
               **summarize(read_cases(run_dir, list(CASE_COLUMNS)), cfg.limits)}
    write_atomic(run_dir / "run_summary.json", json.dumps(summary, indent=2).encode())
    return summary


def run_local(run_dir: Path, cfg: RunConfig, retries: int = 1) -> int:
    """Fly all missing shards one after another. Each shard already uses every core. Returns shards run."""
    return sum(run_shard(run_dir, cfg, s, retries) for s in range(cfg.shards))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("submit", "status", "merge", "local"))
    ap.add_argument("--config", required=True)
    ap.add_argument("--runs-dir", default=os.environ.get("RUNS_DIR", "runs"))
    ap.add_argument("--guidance", choices=GUIDANCE_NAMES)
    ap.add_argument("--max-parallel", type=int, help="limit on array tasks running at once (submit only)")
    a = ap.parse_args()
    cfg = with_guidance(load_config(a.config), a.guidance)
    run_dir = Path(a.runs_dir) / cfg.run_id
    if a.command == "submit":
        job = submit(a.config, run_dir, cfg, a.max_parallel)
        print(f"submitted array job {job}" if job else f"{cfg.run_id}: all {cfg.shards} shards done, no work")
    elif a.command == "status":
        report = status(run_dir, cfg)
        print(json.dumps(report, indent=2))
        return 1 if report["failed"] else 0
    else:
        if a.command == "local":
            print(f"{cfg.run_id}: ran {run_local(run_dir, cfg)} of {cfg.shards} shards")
        try:
            summary = merge(run_dir, cfg)
        except MergeError as err:
            print(f"merge failed: {err}", file=sys.stderr)
            return 1
        print(f"{cfg.run_id}: {summary['unique_case_ids']:,} unique case ids, "
              f"{summary['violating_cases']} violating, miss p95 {summary['miss_m']['p95']:.3f} m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
