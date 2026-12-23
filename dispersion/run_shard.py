"""Run one shard of a dispersion run and write it to Parquet.

  python -m dispersion.run_shard --config configs/nominal.yaml --shard 0
Inside a SLURM array the shard index comes from SLURM_ARRAY_TASK_ID.
"""
import argparse
import io
import json
import os
import platform
from pathlib import Path

import numba
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .cases import INPUT_NAMES, sample_cases
from .config import ConfigError, RunConfig, load_config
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


def run_shard(run_dir: Path, cfg: RunConfig, shard: int) -> Path:
    """Fly the cases of one shard and write them to Parquet."""
    prepare_run(run_dir, cfg)
    ids = shard_case_ids(cfg.cases, cfg.shards, shard)
    params = sample_cases(cfg.seed, ids, cfg.inputs, cfg.latin_hypercube, cfg.cases)
    table = build_table(ids, params, simulate_batch(params))
    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(table, preserve_index=False), buffer)
    write_atomic(shard_path(run_dir, shard), buffer.getvalue())
    return shard_path(run_dir, shard)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="YAML run file")
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--shard", type=int, default=int(os.environ.get("SLURM_ARRAY_TASK_ID", 0)))
    a = ap.parse_args()
    cfg = load_config(a.config)
    print(run_shard(Path(a.runs_dir) / cfg.run_id, cfg, a.shard))


if __name__ == "__main__":
    main()
