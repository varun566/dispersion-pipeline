"""Fly the same dispersed cases with ZEM/ZEV and PDG and write results/guidance_comparison.json.

  python scripts/compare_guidance.py --cases 300
PDG takes a few seconds per case, so this uses a process pool. Per-case times come from a
separate single-process run, because pooled times include contention between workers.
"""
import argparse
import os
import time
import warnings

import numpy as np

import common
from dispersion.analysis import summarize
from dispersion.cases import sample_cases
from dispersion.guidance_plugins import PdgPlugin, ZemZevPlugin, fly_pdg_case
from dispersion.run_shard import build_table
from dispersion.sim import simulate_batch


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--timing-cases", type=int, default=8)
    ap.add_argument("--workers", type=int, default=max((os.cpu_count() or 2) - 4, 1))
    a = ap.parse_args()
    # The solver prints a warning for each loose solve. The companion repo handles those cases.
    os.environ["PYTHONWARNINGS"] = "ignore::UserWarning"
    warnings.simplefilter("ignore", UserWarning)

    ids = np.arange(a.cases)
    params = sample_cases(a.seed, ids)
    result = {"cases": a.cases, "seed": a.seed, "laws": {}}

    timing = params[:a.timing_cases]
    fly_pdg_case(timing[0])                                 # build the solver before timing
    start = time.perf_counter()
    for p in timing:
        fly_pdg_case(p)
    pdg_ms = 1000 * (time.perf_counter() - start) / len(timing)
    many = sample_cases(a.seed, np.arange(2000))
    simulate_batch(many[:2])                                # compile before timing
    start = time.perf_counter()
    simulate_batch(many, threads=1)
    zemzev_ms = 1000 * (time.perf_counter() - start) / len(many)

    for plugin, per_case_ms in ((ZemZevPlugin(), zemzev_ms), (PdgPlugin(a.workers), pdg_ms)):
        s = summarize(build_table(ids, params, plugin.run(params), plugin.name))
        result["laws"][plugin.name] = {
            **{k: s[k] for k in ("landed_pct", "miss_m", "touchdown_mps", "fuel_kg", "flight_time_s",
                                 "max_tilt_deg", "violating_cases", "violations")},
            "wall_ms_per_case_one_core": per_case_ms}
    laws = result["laws"]
    result["pdg_cost_ratio"] = pdg_ms / zemzev_ms
    for name, law in laws.items():
        print(f"{name}: miss p95 {law['miss_m']['p95']:.3f} m, "
              f"touchdown p95 {law['touchdown_mps']['p95']:.2f} m/s, "
              f"fuel p50 {law['fuel_kg']['p50']:.0f} kg, "
              f"{law['wall_ms_per_case_one_core']:.3f} ms per case, {law['violating_cases']} violating")
    common.write_result("guidance_comparison", result)


if __name__ == "__main__":
    main()
