"""Fill the README tables from results/*.json.

  python scripts/make_readme_tables.py            rewrite the README
  python scripts/make_readme_tables.py --check    fail if the README is out of date
Each block sits between <!-- table:NAME --> and <!-- /table -->. Text outside the blocks holds no results.
"""
import argparse
import json
import re

import common

README = common.ROOT / "README.md"


def load(name: str) -> dict:
    return json.loads((common.RESULTS / f"{name}.json").read_text())


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def cm(metres: float) -> str:
    return f"{100 * metres:.1f} cm" if metres < 1 else f"{metres:.2f} m"


def machine(d: dict) -> str:
    e = d["environment"]
    return f"Measured on {e['cpu']}, {e['cores']} cores, {e['platform']}, Python {e['python']}."


def runs() -> str:
    r = load("run_summaries")["runs"]
    names = list(r)
    e = {n: r[n]["ellipse"] for n in names}
    rows = [
        ["Cases", *(f"{r[n]['n_cases']:,}" for n in names)],
        ["Reached the ground", *(f"{r[n]['landed_pct']:.1f}%" for n in names)],
        ["Miss, median / 95% / worst",
         *(" / ".join(cm(r[n]["miss_m"][q]) for q in ("p50", "p95", "max")) for n in names)],
        ["Touchdown speed, 95% / worst",
         *(f"{r[n]['touchdown_mps']['p95']:.2f} / {r[n]['touchdown_mps']['max']:.2f} m/s" for n in names)],
        ["3-sigma ellipse half-axes", *(f"{cm(e[n]['semi_major_m'])} x {cm(e[n]['semi_minor_m'])}" for n in names)],
        ["Inside the ellipse (Gaussian: "
         f"{100 * e[names[0]]['containment_gaussian']:.1f}%)", *(f"{100 * e[n]['containment']:.1f}%" for n in names)],
        ["Cases that broke a limit", *(str(r[n]["violating_cases"]) for n in names)],
    ]
    return table(["", *(f"`{n}`" for n in names)], rows)


def speed() -> str:
    b = load("benchmark")
    rows = [
        [f"Pure Python (extrapolated from {b['python_sample']} cases)", f"{b['python_s_extrapolated']:.1f} s", "1x"],
        ["Numba, 1 thread", f"{b['numba_1_thread_s']:.2f} s", f"{b['speedup_1_thread']:.0f}x"],
        [f"Numba, {b['threads']} threads", f"{b['numba_all_threads_s']:.3f} s", f"{b['speedup_all_threads']:.0f}x"]]
    return table([f"{b['cases']:,} cases", "Wall time", "Speedup"], rows) + f"\n\n{machine(b)}"


def slurm() -> str:
    s = load("slurm_run")
    other = s["same_run_on_another_platform"]
    text = (f"A {s['array_tasks']}-task array ({s['scheduler']}, {s['note']}) flew {s['cases']:,} cases in "
            f"{s['wall_s']:.1f} s. The merge step found {s['unique_case_ids']:,} unique case ids. "
            f"Submitting the finished run again {'did work' if s['resubmit_did_work'] else 'did no work'}.")
    if other["available"]:
        text += (f" The same run on {other['platform']} differs by at most {other['max_abs_miss_difference_m']:.0e} m "
                 "in miss distance.")
    return text


def scaling() -> str:
    s = load("scaling")
    rows = [[f"{r['cases']:,}", str(r["array_tasks"]), f"{r['wall_s']:.1f} s", f"{r['speedup']:.2f}x",
             f"{100 * r['efficiency']:.0f}%"] for r in s["rows"]]
    return (table(["Cases", "Array tasks", "Wall time", "Speedup", "Efficiency"], rows)
            + f"\n\nMedian of {s['repeats']} runs. Slurm had {s['cores_available_to_slurm']} cores, so at most that "
              "many tasks run at once.")


def reproducibility() -> str:
    rows = [[m["sampling"], f"{m['cases']:,}", ", ".join(map(str, m["shards"])), "pass" if m["identical"] else "FAIL"]
            for m in load("reproducibility")["modes"]]
    return table(["Sampling", "Cases", "Shard counts compared", "Identical results"], rows)


def convergence() -> str:
    c = load("convergence")
    keys = ("semi_major_m", "semi_minor_m", "miss_p95_m")
    rows = [[f"{r['n']:,}", *(f"{100 * r[k]['estimate']:.2f} cm ± {r[k]['half_width_pct']:.1f}%" for k in keys)]
            for r in c["rows"]]
    enough = f"{c['enough_cases']:,} cases are" if c["enough_cases"] else "No tested size is"
    return (table(["Cases", "Ellipse, long half-axis", "Ellipse, short half-axis", "95% miss"], rows)
            + f"\n\n{enough} enough to bring all three 95% intervals within {c['target_half_width_pct']:.0f}%.")


def sensitivity() -> str:
    titles = {"log10_miss": "Typical miss (log)", "fuel_kg": "Propellant", "miss_m": "Raw miss"}
    rows = []
    for run_id, run in load("sensitivity")["runs"].items():
        for key, title in titles.items():
            t = run["targets"][key]
            top = ", ".join(f"`{r['input']}` {r['st']:.2f}" for r in t["indices"][:3])
            rows.append([f"`{run_id}`", title, top, "yes" if t["settled"] else "no"])
    return table(["Run", "Output", "Highest total Sobol indices", "Settled"], rows)


def failures() -> str:
    f = load("failure_rules")
    fit, new = f["fit"], f["unseen"]
    rows = [[r["text"].capitalize().replace("isp", "Isp"), f"{r['failures']} of {r['cases']}"] for r in fit["rules"]]
    return (table(["Rule", "Failures among matching cases"], rows)
            + f"\n\nThe rules match {fit['failures_matched']} of {fit['failures']} failures "
              f"({fit['failures_matched_pct']:.0f}%) in the run they were fitted to, and {new['failures_matched']} of "
              f"{new['failures']} ({new['failures_matched_pct']:.0f}%) in a run with another seed. The overall failure "
              f"rate is {fit['failure_rate_overall_pct']:.1f}%.")


def guidance() -> str:
    g = load("guidance_comparison")
    z, p = g["laws"]["zemzev"], g["laws"]["pdg"]

    def row(label, show):
        return [label, show(z), show(p)]
    return table([f"{g['cases']} identical cases", "ZEM/ZEV", "PDG"], [
        row("Miss, median / 95%", lambda d: f"{cm(d['miss_m']['p50'])} / {cm(d['miss_m']['p95'])}"),
        row("Touchdown speed, 95% / worst",
            lambda d: f"{d['touchdown_mps']['p95']:.2f} / {d['touchdown_mps']['max']:.2f} m/s"),
        row("Propellant, median", lambda d: f"{d['fuel_kg']['p50']:,.0f} kg"),
        row("Cases that broke a limit", lambda d: str(d["violating_cases"])),
        row("Compute time per case, one core", lambda d: f"{d['wall_ms_per_case_one_core']:,.2f} ms")])


def database() -> str:
    d = load("db_load")
    q = d["violations_query"]
    rows = [[f"{r['rows']:,}", f"{r['load_s']:.2f} s", f"{r['rows_per_s']:,.0f}"] for r in d["loads"]]
    index = "uses" if q["uses_partial_index"] else "does not use"
    return (table(["Rows", "Load time", "Rows per second"], rows)
            + f"\n\nPostgreSQL {d['postgres']}. The violations query {index} the partial index and takes "
              f"{q['execution_ms']:.2f} ms in a run of {q['rows_in_run']:,} cases with {q['flagged_rows']:,} flagged.")


BLOCKS = {f.__name__: f for f in (runs, speed, slurm, scaling, reproducibility, convergence, sensitivity, failures,
                                  guidance, database)}


def render(text: str) -> str:
    def fill(match: re.Match) -> str:
        return f"<!-- table:{match[1]} -->\n{BLOCKS[match[1]]()}\n<!-- /table -->"
    return re.sub(r"<!-- table:(\w+) -->.*?<!-- /table -->", fill, text, flags=re.S)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    old = README.read_text()
    missing = [name for name in BLOCKS if f"<!-- table:{name} -->" not in old]
    if missing:
        raise SystemExit(f"README has no block for: {', '.join(missing)}")
    new = render(old)
    if a.check:
        if new != old:
            raise SystemExit("README tables are out of date. Run: python scripts/make_readme_tables.py")
        print("README tables match results/")
    else:
        README.write_text(new)
        print("README updated")


if __name__ == "__main__":
    main()
