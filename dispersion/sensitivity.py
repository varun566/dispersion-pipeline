"""Sobol sensitivity: how much of the spread in an output comes from each dispersed input.

  python -m dispersion.sensitivity runs/nominal

First-order index S1: share of the output variance explained by one input alone.
Total index ST: that share plus every interaction the input takes part in.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from SALib.analyze import sobol as sobol_analyze
from SALib.sample import sobol as sobol_sample

from .cases import INPUT_NAMES, inputs_from_uniform
from .config import RunConfig, config_from_dict
from .run_shard import write_atomic
from .sim import OUTPUT_NAMES, simulate_batch

TARGETS = ("miss_m", "log10_miss", "fuel_kg")
SETTLED_CONF = 0.10        # an index set counts as settled when every 95% half-width is at most this


def target_values(outputs: np.ndarray, target: str) -> np.ndarray:
    """One studied output. A few crashes dominate the variance of raw miss, so log miss is studied too."""
    if target == "log10_miss":
        return np.log10(np.maximum(outputs[:, OUTPUT_NAMES.index("miss_m")], 1e-6))
    return outputs[:, OUTPUT_NAMES.index(target)]


def sobol_indices(cfg: RunConfig, n_base: int = 32_768, seed: int = 0) -> dict:
    """First-order and total Sobol indices of miss, log miss and fuel for a run's input distributions.

    Flies n_base * 14 extra cases: SALib's design lives in the unit cube and goes through the same
    inverse CDFs as the Monte Carlo cases. The intervals are 95% bootstrap half-widths.
    """
    if cfg.guidance != "zemzev":
        raise ValueError("Sobol analysis needs hundreds of thousands of cases, so it is only offered for zemzev")
    problem = {"num_vars": len(INPUT_NAMES), "names": list(INPUT_NAMES),
               "bounds": [[0.0, 1.0]] * len(INPUT_NAMES)}
    unit = sobol_sample.sample(problem, n_base, calc_second_order=False, seed=seed)
    outputs = simulate_batch(inputs_from_uniform(unit, cfg.inputs))
    result = {"run_id": cfg.run_id, "case_hash": cfg.case_hash(), "n_base": n_base,
              "simulations": len(unit), "targets": {}}
    for target in TARGETS:
        s = sobol_analyze.analyze(problem, target_values(outputs, target), calc_second_order=False, seed=seed)
        rows = [{"input": name, "s1": float(s["S1"][i]), "s1_conf": float(s["S1_conf"][i]),
                 "st": float(s["ST"][i]), "st_conf": float(s["ST_conf"][i])}
                for i, name in enumerate(INPUT_NAMES)]
        rows.sort(key=lambda r: -r["st"])
        result["targets"][target] = {
            "indices": rows, "s1_sum": float(np.sum(s["S1"])),
            "settled": bool(max(s["S1_conf"].max(), s["ST_conf"].max()) <= SETTLED_CONF)}
    return result


def already_done(run_dir: Path, cfg: RunConfig, n_base: int) -> bool:
    """True when the run folder holds this exact study."""
    path = run_dir / "sensitivity.json"
    if not path.exists():
        return False
    old = json.loads(path.read_text())
    return old["case_hash"] == cfg.case_hash() and old["n_base"] == n_base


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dirs", nargs="+", type=Path)
    ap.add_argument("--n-base", type=int, default=32_768, help="power of two")
    a = ap.parse_args()
    for run_dir in a.run_dirs:
        cfg = config_from_dict(json.loads((run_dir / "run.json").read_text())["config"])
        if already_done(run_dir, cfg, a.n_base):
            print(f"{cfg.run_id}: sensitivity study already done")
            continue
        result = sobol_indices(cfg, a.n_base)
        write_atomic(run_dir / "sensitivity.json", json.dumps(result, indent=2).encode())
        for target, data in result["targets"].items():
            top = ", ".join(f"{r['input']} {r['st']:.2f}" for r in data["indices"][:3])
            print(f"{cfg.run_id} {target}: highest total index {top}")


if __name__ == "__main__":
    main()
