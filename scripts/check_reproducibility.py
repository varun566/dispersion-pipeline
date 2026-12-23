"""Fly one config as 1, 3 and 32 shards and compare every value. Writes results/reproducibility.json."""
import tempfile
from dataclasses import replace
from pathlib import Path

import common
from dispersion.config import load_config
from dispersion.orchestrate import merge, run_local
from dispersion.run_shard import read_cases

SHARDS = (1, 3, 32)


def main() -> None:
    base = load_config(common.ROOT / "configs" / "nominal.yaml")
    modes = []
    for latin in (False, True):
        tables = []
        for shards in SHARDS:
            cfg = replace(base, shards=shards, latin_hypercube=latin)
            with tempfile.TemporaryDirectory() as tmp:
                run_dir = Path(tmp) / cfg.run_id
                run_local(run_dir, cfg)
                merge(run_dir, cfg)
                tables.append(read_cases(run_dir))
        modes.append({"sampling": "latin hypercube" if latin else "plain Monte Carlo", "cases": base.cases,
                      "shards": list(SHARDS), "identical": all(t.equals(tables[0]) for t in tables[1:])})
        print(modes[-1])
    common.write_result("reproducibility", {"modes": modes})
    if not all(m["identical"] for m in modes):
        raise SystemExit("case results depend on the shard count")


if __name__ == "__main__":
    main()
