"""Fly the nominal 10K-case config as a real 32-task Slurm array and record the evidence.

Run it where sbatch works. `make slurm` starts the single-node development Slurm for you.
"""
import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

import common
from dispersion.config import load_config
from dispersion.orchestrate import merge, status
from dispersion.run_shard import read_cases, status_path
from dispersion.sim import OUTPUT_NAMES
from slurm_common import slurm_version, submit_and_wait


def compare_with(reference: Path, cases) -> dict:
    """Largest difference from the same run flown on another machine, if that run is available."""
    if not (reference / "run.json").exists():
        return {"available": False}
    other = read_cases(reference)
    numbers = [c for c in cases.columns if c != "guidance"]
    gap = np.abs(cases[numbers].to_numpy(float) - other[numbers].to_numpy(float))
    return {"available": True, "platform": json.loads((reference / "run.json").read_text())["platform"],
            "bitwise_equal": bool(cases.equals(other)), "max_abs_difference": float(gap.max()),
            "max_abs_miss_difference_m": float(gap[:, numbers.index(OUTPUT_NAMES[2])].max())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/nominal.yaml")
    ap.add_argument("--runs-dir", type=Path, required=True)
    ap.add_argument("--reference", type=Path, default=Path("runs/nominal"))
    ap.add_argument("--note", default="single-node development Slurm in Docker, not a multi-node cluster",
                    help="one line that says what kind of Slurm this is")
    a = ap.parse_args()
    cfg = load_config(a.config)
    run_dir = a.runs_dir / cfg.run_id
    if run_dir.exists():
        raise SystemExit(f"{run_dir} already exists. Use an empty runs directory for a clean measurement.")
    first = submit_and_wait(cfg, a.runs_dir)
    report = status(run_dir, cfg)
    if report["done"] != cfg.shards:
        raise SystemExit(f"array did not finish: {json.dumps(report)}")
    summary = merge(run_dir, cfg)
    again = submit_and_wait(cfg, a.runs_dir)
    records = [json.loads(status_path(run_dir, s).read_text()) for s in range(cfg.shards)]
    nodes = subprocess.run(["sinfo", "-h", "-o", "%D"], capture_output=True, text=True).stdout.strip()
    result = {"scheduler": slurm_version(), "nodes": int(nodes),
              "note": a.note,
              "job_id": first["job_id"], "array_tasks": len({r["shard"] for r in records}),
              "tasks_from_this_job": sum(r["slurm_job_id"] == first["job_id"] for r in records),
              "cases": cfg.cases, "unique_case_ids": summary["unique_case_ids"], "wall_s": first["wall_s"],
              "resubmit_did_work": again["job_id"] is not None,
              "violating_cases": summary["violating_cases"], "miss_p95_m": summary["miss_m"]["p95"],
              "same_run_on_another_platform": compare_with(a.reference, read_cases(run_dir))}
    print(json.dumps(result, indent=2))
    common.write_result("slurm_run", result)


if __name__ == "__main__":
    main()
