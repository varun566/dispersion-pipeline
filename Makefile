PY ?= .venv/bin/python
RUN ?= baseline

.PHONY: setup test lint bench run up down web

setup:
	python3 -m venv .venv
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .

bench:
	$(PY) scripts/benchmark.py --cases 10000 --python-sample 40

run:
	$(PY) -m dispersion.run_shard --run-id $(RUN) --cases 10000

up:
	docker compose up --build

down:
	docker compose down
