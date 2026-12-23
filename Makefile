PY ?= .venv/bin/python
RUN ?= baseline

.PHONY: setup test test-db lint bench run up down web

setup:
	python3 -m venv .venv
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

# Same tests plus the PostgreSQL ones, against the compose database
DB_URL ?= postgresql://dispersion:$(or $(POSTGRES_PASSWORD),dispersion)@127.0.0.1:$(or $(POSTGRES_PORT),5435)/dispersion
test-db:
	docker compose up -d --wait postgres
	DATABASE_URL=$(DB_URL) $(PY) -m pytest -q

lint:
	$(PY) -m ruff check .

bench:
	$(PY) scripts/benchmark.py --cases 10000 --python-sample 40

run:
	$(PY) -m dispersion.run_shard --config configs/nominal.yaml

up:
	docker compose up --build

down:
	docker compose down

# Real 32-task array and scaling study on the single-node development Slurm (needs Docker)
.PHONY: slurm scaling
slurm:
	scripts/dev_slurm.sh python3 scripts/slurm_run.py --runs-dir /shared

scaling:
	scripts/dev_slurm.sh python3 scripts/scaling_benchmark.py --runs-dir /shared

# Measure everything again, then rebuild the README tables. Needs Docker and the pdg extra.
.PHONY: results tables
results:
	$(PY) -m dispersion.orchestrate local --config configs/nominal.yaml
	$(PY) scripts/analyze.py
	$(PY) scripts/check_reproducibility.py
	$(PY) scripts/compare_guidance.py
	$(MAKE) bench
	docker compose up -d --wait postgres
	DATABASE_URL=$(DB_URL) $(PY) scripts/benchmark_db.py
	$(MAKE) slurm scaling tables

tables:
	$(PY) scripts/make_readme_tables.py
