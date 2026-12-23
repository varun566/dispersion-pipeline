# Progress

## Decisions
- **Starter zip missing.** `dispersion-pipeline.zip` was not on this machine, inside any other archive in Downloads, or on GitHub. The starter was rebuilt from Section 2 of the build plan and committed as phase 0. The spec's sandbox numbers belong to the original zip, so they are never quoted as results of this repo.
- **Spec file.** The instructions name `booster-gnc-sim BUILD PLAN (1).md`, but the attached file is the dispersion-pipeline plan and `booster-gnc-sim` is already finished. This repo follows the dispersion-pipeline plan.
- **Commits.** The plan says one commit per task and the owner says one per phase named `phase N: <summary>`. The owner's instruction wins.
- **Extra dependencies.** PyYAML (YAML configs) and SALib (Sobol) are required by the plan's own tasks. `httpx` is needed by FastAPI's test client. Nothing else was added.
- **Not applicable.** The instructions mention an answer key, a seeded gap file and a minimum coverage. The plan has none of these.

## Phase 0: starter prototype
- Done: simulator, sampling, shard runner, analysis, API, benchmark script, 6 tests. The starter's PostgreSQL, SLURM and web files were never run, so they are written fresh in Phases 4, 5 and 7.
- Finding: the interpreted baseline takes about 3 ms per case on an M4 Pro, much faster than the plan's sandbox, so the speedup ratio is lower here.

## Phase 1: repo hygiene
- Done: `pyproject.toml`, ruff, Makefile, CI matrix, `docs/assumptions.md`.
- Results: `make lint test` passes (6 tests) on local Python 3.12, and in clean Linux containers on Python 3.11 and 3.12 running the CI steps.
- Open: the workflow has not run on GitHub, because the repo is not published.
- Next: Phase 2, configs and sampling.

## Phase 2: configurable runs and sampling
- Done: YAML configs with strict validation, three distributions, Latin hypercube option, full config in `run.json`.
- Results: 37 tests pass. Shard invariance (1, 3 and 32 shards) and byte-identical Parquet hold in all four sampling modes.
- Decision: normals now come from the inverse CDF of per-case uniforms, so all modes and the Sobol study share one path.
- Decision: a run folder refuses a config that would change its cases, instead of mixing two runs.
- Finding: strong wind alone (15 m/s sigma) broke 1 case in 10,000. The stress config also widens mass, thrust, drag and velocity.
- Next: Phase 3, guidance plugins.

## Phase 3: guidance plugins
- Done: plugin interface, ZEM/ZEV plugin, PDG adapter on a process pool, `--guidance` flag, `guidance` column, `scripts/compare_guidance.py`.
- Results: 42 tests pass, including 20 cases through both plugins on identical inputs. The 300-case comparison is in `results/guidance_comparison.json`.
- Decision: `--guidance` adds the law to the run id, so two laws never share a folder.
- Decision: the PDG extra is pinned to a commit of the public companion repo. CI installs it in one job.
- Finding: PDG takes seconds per case against about 0.1 ms, and it burns more propellant in closed loop. The cause was traced (drag missing from its plan) and is in `docs/assumptions.md`.
- Next: Phase 4, SLURM.

## Phase 4: execution on SLURM
- Done: idempotent shards (a file is reused only if it reads in full and holds the right cases), retries, status files, `orchestrate.py` with `submit`, `status`, `merge` and `local`, shared Numba cache, `scripts/slurm_run.py`, `scripts/scaling_benchmark.py`.
- Results: 53 tests pass. A real 32-task array on Slurm 24.11 flew 10,000 cases, `merge` found 10,000 unique ids, and a second `submit` did no work. Evidence: `results/slurm_run.json`.
- Decision: Option C, a single-node Slurm in Docker, because no cluster login or cloud VM was available. The plan calls Option C "development only", so the multi-node run stays open in `HUMAN_STEPS.md`.
- Finding: Linux and macOS agree to about 4e-11 but not bit for bit, because their math libraries differ. Byte-for-byte claims are limited to one platform.
- Next: Phase 5, storage.

## Phase 5: PostgreSQL and Parquet storage
- Done: schema, COPY loader, partial index, `docker-compose.yml` with PostgreSQL 16, API store layer, `db`-marked tests, `scripts/benchmark_db.py`.
- Results: 63 tests pass with a database, against PostgreSQL 16. Five of them are skipped when `DATABASE_URL` is not set. `EXPLAIN` shows the violations query using `cases_flagged`. Load times are in `results/db_load.json`.
- Decision: with no `DATABASE_URL` the API reads run folders and gives the same answers, and a test compares the two. With a URL set but the server down, it returns 503 and does not fall back silently.
- Decision: loading an identical run again is ignored. A different run under the same id is refused unless `--replace` is given.
- Decision: the compose password is a documented local default on a loopback port. Real values go in `.env`, which git ignores.
- Next: Phase 6, analysis.

## Phase 6: analysis
- Done: convergence study with bootstrap intervals, Sobol indices, failure rules, `docs/statistics.md`. All come from `scripts/analyze.py`.
- Results: 71 tests with a database. The stress run breaks limits in 128 of 10,000 cases. Three plain-language rules match 95% of them, and 88% of the failures in a second run with an unseen seed.
- Decision: the decision tree is about 60 lines of NumPy instead of scikit-learn, because the plan says to ask before adding dependencies.
- Finding: Sobol indices of raw miss do not settle, even with 1.8 million flights, because a few crashes hold most of the variance. The plan's raw-miss result is still reported, marked as not settled, and log miss was added. It does settle.
- Finding: the long ellipse axis needs about 100,000 cases for a 5% interval. The 95th-percentile miss needs far fewer.
- Next: Phase 7, dashboard.

## Phase 7: web dashboard
- Done: Vite, React and TypeScript app with a run picker, touchdown scatter, violation table with filters, Sobol chart, two-run comparison and case drill-down. Extra: a 3-D view of real flights, failure rules, and the convergence and guidance studies. Docker Compose starts PostgreSQL, a one-off sample job, the API and the web server.
- Results: `docker compose up` serves both sample runs at http://localhost:5173 from PostgreSQL. `npm run build`, `npx tsc --noEmit` and the linter pass. Checked in a browser in light and dark themes, at desktop and phone width, and with the keyboard alone. No console errors.
- Decision: charts are hand-written SVG and canvas, because the plan allows no extra frontend packages.
- Decision: a flight replay is computed again from the stored inputs, not stored. A test checks that it ends exactly where the stored case did. PDG runs have no replay.
- Decision: web type checking uses one `tsconfig.json`. The Vite template splits it, and then plain `npx tsc --noEmit` checks nothing.
- Next: Phase 8, benchmarks and README.
