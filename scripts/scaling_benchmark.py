"""Time the same run as Slurm arrays of 1, 8, 16 and 32 one-core tasks.

Wall time runs from sbatch to an empty queue. It includes scheduling, Python start-up,
sampling, simulation and writing Parquet, which is what a user really waits for.
"""
import argparse
import os
import shutil
import statistics
from pathlib import Path

import common
from dispersion.config import RunConfig
from dispersion.orchestrate import merge
from slurm_common import slurm_version, submit_and_wait


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", type=Path, required=True)
    ap.add_argument("--cases", type=int, nargs="+", default=[10_000, 100_000])
    ap.add_argument("--tasks", type=int, nargs="+", default=[1, 8, 16, 32])
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    cores = os.cpu_count() if not hasattr(os, "sched_getaffinity") else len(os.sched_getaffinity(0))

    def timed(cases: int, tasks: int) -> float:
        cfg = RunConfig(f"scale-{cases}-{tasks}", cases=cases, shards=tasks)
        shutil.rmtree(a.runs_dir / cfg.run_id, ignore_errors=True)   # made by this script, always refly
        wall = submit_and_wait(cfg, a.runs_dir)["wall_s"]
        merge(a.runs_dir / cfg.run_id, cfg)                          # a wrong run must not be timed
        return wall

    timed(100, 1)                                                    # compile into the shared Numba cache
    rows = []
    for cases in a.cases:
        base = None
        for tasks in a.tasks:
            walls = [timed(cases, tasks) for _ in range(a.repeats)]
            wall = statistics.median(walls)
            base = base or wall
            rows.append({"cases": cases, "array_tasks": tasks, "wall_s": wall, "all_wall_s": walls,
                         "speedup": base / wall, "efficiency": base / wall / (tasks / a.tasks[0]),
                         "efficiency_on_available_cores":
                             base / wall / (min(tasks, cores) / min(a.tasks[0], cores))})
            print(f"{cases:>7} cases, {tasks:>2} tasks: {wall:6.2f} s, speedup {base / wall:.2f}")
    common.write_result("scaling", {"scheduler": slurm_version(), "cores_available_to_slurm": cores,
                                    "repeats": a.repeats, "rows": rows})


if __name__ == "__main__":
    main()
