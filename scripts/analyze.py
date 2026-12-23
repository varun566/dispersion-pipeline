"""Studies behind the README: results/run_summaries, convergence, sensitivity and failure_rules (.json).

  python scripts/analyze.py                 all of them
  python scripts/analyze.py convergence     just one
"""
import argparse
import time
from dataclasses import replace

import numpy as np

import common
from dispersion.analysis import (
    CONVERGENCE_METRICS,
    convergence,
    failing_rules,
    fit_tree,
    flag_violations,
    score_rules,
    summarize,
)
from dispersion.cases import INPUT_NAMES, sample_cases
from dispersion.config import RunConfig, load_config
from dispersion.run_shard import build_table
from dispersion.sensitivity import sobol_indices
from dispersion.sim import simulate_batch

SIZES = [1_000, 5_000, 10_000, 50_000, 100_000]
TARGET_PCT = 5.0                                 # "enough" = every 95% interval within 5% of its estimate


def fly(cfg: RunConfig):
    ids = np.arange(cfg.cases)
    params = sample_cases(cfg.seed, ids, cfg.inputs, cfg.latin_hypercube, cfg.cases)
    return build_table(ids, params, simulate_batch(params))


def run_summaries(*configs: RunConfig) -> None:
    runs = {cfg.run_id: summarize(fly(cfg), cfg.limits) for cfg in configs}
    common.write_result("run_summaries", {"runs": runs})
    for run_id, s in runs.items():
        print(run_id, f"containment {s['ellipse']['containment']:.4f}, violating {s['violating_cases']}")


def run_convergence(nominal: RunConfig) -> None:
    cases = fly(replace(nominal, cases=max(SIZES)))
    rows = convergence(cases["touch_x_m"].to_numpy(), cases["touch_y_m"].to_numpy(), SIZES)
    enough = next((r["n"] for r in rows
                   if all(r[m]["half_width_pct"] <= TARGET_PCT for m in CONVERGENCE_METRICS)), None)
    common.write_result("convergence", {"config": nominal.run_id, "seed": nominal.seed, "bootstrap": 500,
                                        "target_half_width_pct": TARGET_PCT, "enough_cases": enough,
                                        "rows": rows})
    for r in rows:
        print(r["n"], *(f"{m}={r[m]['estimate']:.4f} +-{r[m]['half_width_pct']:.1f}%" for m in CONVERGENCE_METRICS))
    print("enough:", enough)


def run_sensitivity(*configs: RunConfig) -> None:
    runs = {cfg.run_id: sobol_indices(cfg) for cfg in configs}
    common.write_result("sensitivity", {"runs": runs})
    for run_id, run in runs.items():
        for target, data in run["targets"].items():
            print(run_id, target, f"S1 sum {data['s1_sum']:.2f}", "settled" if data["settled"] else "NOT settled",
                  [(r["input"], round(r["s1"], 3), round(r["st"], 3), round(r["st_conf"], 3))
                   for r in data["indices"][:5]])


def run_failure_rules(stress: RunConfig) -> None:
    """Learn the rules on one run and score them on a second run with another seed."""
    fit_cases, new_cases = fly(stress), fly(replace(stress, seed=stress.seed + 1000))
    x_fit, x_new = (c[list(INPUT_NAMES)].to_numpy() for c in (fit_cases, new_cases))
    f_fit, f_new = (flag_violations(c, stress.limits).any(axis=1).to_numpy() for c in (fit_cases, new_cases))
    rules = failing_rules(fit_tree(x_fit, f_fit, depth=3))
    by_type = flag_violations(fit_cases, stress.limits).sum()
    result = {"config": stress.run_id, "tree_depth": 3, "violations": {k: int(v) for k, v in by_type.items()},
              "fit": {"seed": stress.seed, **score_rules(rules, x_fit, f_fit)},
              "unseen": {"seed": stress.seed + 1000, **score_rules(rules, x_new, f_new)}}
    common.write_result("failure_rules", result)
    for part in ("fit", "unseen"):
        r = result[part]
        print(f"{part}: rules match {r['failures_matched']} of {r['failures']} failures "
              f"({r['failures_matched_pct']:.0f}%), {r['cases_matched']} cases matched")
    for rule in result["fit"]["rules"]:
        print(" -", rule)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("study", nargs="?", choices=("summaries", "convergence", "sensitivity", "failures"))
    a = ap.parse_args()
    nominal, stress = (load_config(common.ROOT / "configs" / f"{n}.yaml") for n in ("nominal", "high_wind"))
    studies = {"summaries": lambda: run_summaries(nominal, stress),
               "convergence": lambda: run_convergence(nominal),
               "sensitivity": lambda: run_sensitivity(nominal, stress),
               "failures": lambda: run_failure_rules(stress)}
    for name in [a.study] if a.study else studies:
        start = time.perf_counter()
        studies[name]()
        print(f"{name}: {time.perf_counter() - start:.1f} s\n")


if __name__ == "__main__":
    main()
