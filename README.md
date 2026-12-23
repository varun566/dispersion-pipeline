# Dispersion pipeline

[![ci](https://github.com/varun566/dispersion-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/varun566/dispersion-pipeline/actions/workflows/ci.yml)

A Monte Carlo pipeline for simulated booster landings. It flies thousands of landings with dispersed thrust, drag, wind,
mass and start state, then answers the questions an engineer asks next: where do they land, which ones fail, why, and
are there enough cases to trust the answer?

![Dashboard with the flight view and the touchdown scatter](docs/images/overview.png)

The vehicle is illustrative and describes no real one. [docs/assumptions.md](docs/assumptions.md) lists every assumption.

## How it works

```mermaid
flowchart LR
    cfg[YAML config] --> orch[orchestrate.py]
    orch -->|sbatch array or local| shard[run_shard.py<br/>one shard per task]
    shard --> plug{guidance plugin}
    plug -->|default| zem[ZEM/ZEV<br/>Numba]
    plug -->|optional| pdg[Convex PDG<br/>booster-gnc-sim]
    shard --> pq[(Parquet shards<br/>and status files)]
    pq --> merge[merge<br/>every case exactly once]
    merge --> load[COPY loader] --> db[(PostgreSQL<br/>run index, flagged cases)]
    pq --> ana[convergence, Sobol,<br/>failure rules]
    db --> api[FastAPI]
    pq --> api
    ana --> api
    api --> web[React dashboard]
```

- **Reproducible cases.** Case `i` draws only from the random stream seeded by `(run seed, i)`. The number of shards,
  workers or threads cannot change any case, so one failed case can be flown again alone.
- **Safe reruns.** A shard that already has a valid file is skipped. A damaged file is flown again.
- **Checked merges.** A run counts as finished only when every case id is present exactly once.

## Quick start

With Docker. This creates two sample runs, loads them into PostgreSQL and serves the dashboard at
http://localhost:5173. The first start takes a minute or two.

```bash
docker compose up --build
```

Without Docker, on Python 3.11 or newer:

```bash
make setup
.venv/bin/python -m dispersion.orchestrate local --config configs/nominal.yaml
.venv/bin/python -m dispersion.sensitivity runs/nominal
.venv/bin/python -m uvicorn api.main:app
```

Then, in a second terminal: `cd web && npm ci && npm run dev`. With no `DATABASE_URL` set, the API reads the run folders.

## Run on SLURM

Submit from storage that every node can see:

```bash
python -m dispersion.orchestrate submit --config configs/nominal.yaml
python -m dispersion.orchestrate status --config configs/nominal.yaml
python -m dispersion.orchestrate merge  --config configs/nominal.yaml
```

`submit` sends only the missing shards. Set `PYTHON` if the job needs a certain interpreter. No cluster at hand?
`make slurm` starts a real single-node Slurm in Docker and runs the 32-task array there.

## Results

Every number below is written by `scripts/make_readme_tables.py` from the JSON files in [results/](results/). CI checks
that the two match. `make results` measures everything again.

### Landing accuracy
`nominal` uses the baseline spreads. `high_wind` is a stress run, meant to break some landings.

<!-- table:runs -->
|  | `nominal` | `high_wind` |
|---|---|---|
| Cases | 10,000 | 10,000 |
| Reached the ground | 100.0% | 100.0% |
| Miss, median / 95% / worst | 3.1 cm / 6.7 cm / 41.6 cm | 9.1 cm / 39.9 cm / 20.89 m |
| Touchdown speed, 95% / worst | 1.23 / 1.47 m/s | 1.35 / 86.81 m/s |
| 3-sigma ellipse half-axes | 6.5 cm x 4.1 cm | 95.9 cm x 37.8 cm |
| Inside the ellipse (Gaussian: 98.9%) | 96.3% | 97.3% |
| Cases that broke a limit | 0 | 128 |
<!-- /table -->

The ellipse holds fewer points than a Gaussian would, because the touchdown spread has heavy tails.
[docs/statistics.md](docs/statistics.md) explains this, and why the Gaussian figure is not 99.7%.

### Why landings fail
A depth-3 decision tree, fitted to the stress run:

<!-- table:failures -->
| Rule | Failures among matching cases |
|---|---|
| Start mass is at most 22,822 kg and start altitude is above 1,284 m | 94 of 156 |
| Start mass is above 24,738 kg and start velocity up is at most -102 m/s | 23 of 386 |
| Start mass is above 22,822 kg and start velocity up is above -102 m/s and thrust scale is at most 0.938 | 4 of 162 |

The rules match 121 of 128 failures (95%) in the run they were fitted to, and 105 of 120 (88%) in a run with another seed. The overall failure rate is 1.3%.
<!-- /table -->

Low start mass matters because the dry mass is fixed, so a light vehicle starts with less propellant.

### What drives the spread

<!-- table:sensitivity -->
| Run | Output | Highest total Sobol indices | Settled |
|---|---|---|---|
| `nominal` | Typical miss (log) | `thrust_scale` 0.34, `wind_e_mps` 0.30, `wind_n_mps` 0.25 | yes |
| `nominal` | Propellant | `z0_m` 0.40, `mass_kg` 0.18, `vz0_mps` 0.14 | yes |
| `nominal` | Raw miss | `vz0_mps` 0.43, `thrust_scale` 0.36, `z0_m` 0.34 | no |
| `high_wind` | Typical miss (log) | `wind_e_mps` 0.48, `wind_n_mps` 0.48, `vz0_mps` 0.09 | yes |
| `high_wind` | Propellant | `mass_kg` 0.37, `vx0_mps` 0.16, `vz0_mps` 0.15 | yes |
| `high_wind` | Raw miss | `mass_kg` 0.51, `wind_e_mps` 0.08, `vz0_mps` 0.07 | no |
<!-- /table -->

"Settled" means every 95% interval is within 0.10. Raw miss does not settle, because a few crashes hold most of its
variance. Use the log version to rank inputs.

![Sobol chart for the stress run](docs/images/drivers.png)

### How many cases are enough

<!-- table:convergence -->
| Cases | Ellipse, long half-axis | Ellipse, short half-axis | 95% miss |
|---|---|---|---|
| 1,000 | 6.88 cm ± 25.5% | 4.17 cm ± 6.9% | 6.60 cm ± 5.8% |
| 5,000 | 6.77 cm ± 9.3% | 4.14 cm ± 3.5% | 6.68 cm ± 3.7% |
| 10,000 | 6.47 cm ± 6.1% | 4.14 cm ± 2.5% | 6.75 cm ± 1.9% |
| 50,000 | 7.02 cm ± 8.7% | 4.12 cm ± 1.2% | 6.84 cm ± 0.8% |
| 100,000 | 6.86 cm ± 4.8% | 4.12 cm ± 0.9% | 6.82 cm ± 0.7% |

100,000 cases are enough to bring all three 95% intervals within 5%.
<!-- /table -->

### Speed

<!-- table:speed -->
| 10,000 cases | Wall time | Speedup |
|---|---|---|
| Pure Python (extrapolated from 40 cases) | 30.3 s | 1x |
| Numba, 1 thread | 1.20 s | 25x |
| Numba, 14 threads | 0.110 s | 275x |

Measured on Apple M4 Pro, 14 cores, Darwin arm64, Python 3.12.16.
<!-- /table -->

### SLURM

<!-- table:slurm -->
A 32-task array (slurm-wlm 24.11.5, single-node development Slurm in Docker, not a multi-node cluster) flew 10,000 cases in 8.0 s. The merge step found 10,000 unique case ids. Submitting the finished run again did no work. The same run on Darwin arm64 differs by at most 3e-15 m in miss distance.
<!-- /table -->

<!-- table:scaling -->
| Cases | Array tasks | Wall time | Speedup | Efficiency |
|---|---|---|---|---|
| 10,000 | 1 | 2.1 s | 1.00x | 100% |
| 10,000 | 8 | 1.0 s | 2.13x | 27% |
| 10,000 | 16 | 2.7 s | 0.77x | 5% |
| 10,000 | 32 | 3.8 s | 0.54x | 2% |
| 100,000 | 1 | 12.9 s | 1.00x | 100% |
| 100,000 | 8 | 2.7 s | 4.78x | 60% |
| 100,000 | 16 | 4.8 s | 2.71x | 17% |
| 100,000 | 32 | 6.8 s | 1.90x | 6% |

Median of 3 runs. Slurm had 10 cores, so at most that many tasks run at once.
<!-- /table -->

Every task has to start Python, and Slurm needs time to launch it. Small runs therefore gain little from
many tasks, and more tasks than cores only add start-up cost.

### Reproducibility

<!-- table:reproducibility -->
| Sampling | Cases | Shard counts compared | Identical results |
|---|---|---|---|
| plain Monte Carlo | 10,000 | 1, 3, 32 | pass |
| latin hypercube | 10,000 | 1, 3, 32 | pass |
<!-- /table -->

### ZEM/ZEV against convex guidance
PDG comes from the companion repo [booster-gnc-sim](https://github.com/varun566/booster-gnc-sim). Its planner ignores
drag, so the closed loop arrives late and burns more propellant. The assumptions page has the details.

<!-- table:guidance -->
| 300 identical cases | ZEM/ZEV | PDG |
|---|---|---|
| Miss, median / 95% | 3.1 cm / 6.3 cm | 8.0 cm / 32.0 cm |
| Touchdown speed, 95% / worst | 1.25 / 1.38 m/s | 1.18 / 4.86 m/s |
| Propellant, median | 2,778 kg | 3,498 kg |
| Cases that broke a limit | 0 | 1 |
| Compute time per case, one core | 0.12 ms | 2,769.21 ms |
<!-- /table -->

### Database load

<!-- table:database -->
| Rows | Load time | Rows per second |
|---|---|---|
| 10,000 | 0.31 s | 32,372 |
| 100,000 | 2.47 s | 40,507 |

PostgreSQL 16.16. The violations query uses the partial index and takes 0.39 ms in a run of 100,000 cases with 1,171 flagged.
<!-- /table -->

## Define your own run

Copy a file in [configs/](configs/). Each input can be `normal`, `uniform` or `truncated_normal`, and
`latin_hypercube: true` switches on stratified sampling. Unknown keys are errors. `run.json` stores the full resolved
config, so any run can be repeated exactly.

To fly the convex guidance, install the extra with `pip install -e ".[pdg]"` and add `--guidance pdg`.

## Look closer

| One case, flown again from its stored inputs | Two runs at the same scale |
|---|---|
| ![Case drill-down](docs/images/case.png) | ![Run comparison](docs/images/compare.png) |

## Develop

| Command | What it does |
|---|---|
| `make test` | Tests that need no database |
| `make test-db` | All tests, against the compose PostgreSQL |
| `make lint` | Ruff |
| `make results` | Measure everything again and update this page |

## Limits
- The SLURM results come from one machine. No multi-node cluster was available.
- Dispersions are independent, wind is constant within a flight, and navigation is perfect.
- Results are identical to the last bit only on one platform. Another operating system can change the last digits.
- The dashboard is a local tool with no login. Do not put it on a public server.
