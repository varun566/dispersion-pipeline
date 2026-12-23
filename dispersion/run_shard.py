"""Run one shard of a dispersion run and write it to Parquet.

  python -m dispersion.run_shard --run-id demo --cases 1000 --shards 4 --shard 0
Inside a SLURM array the shard index comes from SLURM_ARRAY_TASK_ID.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .cases import INPUT_NAMES, sample_cases
from .sim import OUTPUT_NAMES, simulate_batch


def shard_case_ids(n_cases: int, n_shards: int, shard: int) -> np.ndarray:
    """Contiguous block of case ids for one shard. Blocks differ in size by at most one."""
    return np.array_split(np.arange(n_cases), n_shards)[shard]


def build_table(case_ids: np.ndarray, params: np.ndarray, outputs: np.ndarray) -> pd.DataFrame:
    """One row per case: id, inputs, outputs."""
    table = pd.DataFrame({"case_id": case_ids.astype(np.int64)})
    table[list(INPUT_NAMES)] = params
    table[list(OUTPUT_NAMES)] = outputs
    return table.astype({"landed": bool, "out_of_propellant": bool})


def run_shard(run_dir: Path, seed: int, n_cases: int, n_shards: int, shard: int) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    ids = shard_case_ids(n_cases, n_shards, shard)
    params = sample_cases(seed, ids)
    table = build_table(ids, params, simulate_batch(params))
    path = run_dir / f"shard-{shard:05d}.parquet"
    pq.write_table(pa.Table.from_pandas(table, preserve_index=False), path)
    (run_dir / "run.json").write_text(json.dumps(
        {"run_id": run_dir.name, "seed": seed, "n_cases": n_cases, "n_shards": n_shards}, indent=2))
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--cases", type=int, default=1000)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--shard", type=int, default=int(os.environ.get("SLURM_ARRAY_TASK_ID", 0)))
    a = ap.parse_args()
    print(run_shard(Path(a.runs_dir) / a.run_id, a.seed, a.cases, a.shards, a.shard))


if __name__ == "__main__":
    main()
