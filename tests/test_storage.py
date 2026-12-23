import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from dispersion import db
from dispersion.config import config_from_dict, load_config
from dispersion.load_postgres import RunConflict, load_run
from dispersion.orchestrate import MergeError, merge, run_local
from dispersion.run_shard import read_cases, run_shard, shard_path

STRESS = load_config(Path(__file__).parents[1] / "configs" / "high_wind.yaml").to_dict()
client = TestClient(app)


def make_run(root, run_id="stress", cases=1000, **changes):
    cfg = config_from_dict({**STRESS, "run_id": run_id, "cases": cases, "shards": 4, **changes})
    run_local(root / run_id, cfg)
    merge(root / run_id, cfg)
    return root / run_id


@pytest.mark.db
def test_load_1k_run_and_query_violations(tmp_path, database):
    folder = make_run(tmp_path)
    assert load_run(database, folder) == 1000
    assert database.execute("SELECT count(*) AS n FROM cases").fetchone()["n"] == 1000
    summary = json.loads((folder / "run_summary.json").read_text())
    total, rows = db.find_violations(database, "stress")
    assert total == summary["violating_cases"] == len(rows) > 0
    assert [r["miss_m"] for r in rows] == sorted((r["miss_m"] for r in rows), reverse=True)
    assert all(r["v_miss"] for r in db.find_violations(database, "stress", kind="miss")[1])


@pytest.mark.db
def test_values_survive_the_copy_exactly(tmp_path, database):
    folder = make_run(tmp_path, cases=50)
    load_run(database, folder)
    stored = database.execute("SELECT * FROM cases ORDER BY case_id").fetchall()
    for want, got in zip(read_cases(folder).to_dict("records"), stored, strict=True):
        assert all(got[k] == v for k, v in want.items() if k != "guidance")


@pytest.mark.db
def test_reload_is_ignored_and_a_conflict_is_refused(tmp_path, database):
    load_run(database, make_run(tmp_path / "a", cases=40))
    assert load_run(database, tmp_path / "a" / "stress") == 0
    other = make_run(tmp_path / "b", cases=40, seed=99)
    with pytest.raises(RunConflict):
        load_run(database, other)
    assert database.execute("SELECT seed FROM runs").fetchone()["seed"] == STRESS["seed"]
    assert load_run(database, other, replace=True) == 40
    assert database.execute("SELECT count(*) AS n FROM cases").fetchone()["n"] == 40


@pytest.mark.db
def test_violations_query_uses_the_partial_index(tmp_path, database):
    load_run(database, make_run(tmp_path, cases=10_000))
    args = {"run_id": "stress", "min_miss": 0.0, "limit": 100, "offset": 0}
    plan = database.execute("EXPLAIN (FORMAT JSON) " + db.violations_query(None), args).fetchone()
    assert "cases_flagged" in json.dumps(plan)


@pytest.mark.db
def test_api_gives_the_same_answers_from_both_stores(tmp_path, database, monkeypatch):
    monkeypatch.setenv("RUNS_DIR", str(tmp_path))
    load_run(database, make_run(tmp_path))
    database.commit()
    paths = ["/runs", "/runs/stress/summary", "/runs/stress/violations?kind=miss&limit=5&offset=1",
             "/runs/stress/violations?min_miss=2", "/runs/stress/cases/17"]
    assert client.get("/health").json()["store"] == "postgres"
    from_db = [client.get(p).json() for p in paths]
    monkeypatch.delenv("DATABASE_URL")
    assert client.get("/health").json()["store"] == "files"
    assert from_db == [client.get(p).json() for p in paths]


def test_incomplete_run_is_never_loaded(tmp_path):
    folder = make_run(tmp_path, cases=40)
    shard_path(folder, 1).unlink()
    with pytest.raises(MergeError):
        load_run(None, folder)                              # fails before the database is touched


def test_unreachable_database_gives_503(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    assert client.get("/runs").status_code == 503


def test_api_filters_pages_and_bad_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNS_DIR", str(tmp_path))
    make_run(tmp_path)
    everything = client.get("/runs/stress/violations").json()
    page = client.get("/runs/stress/violations?limit=2&offset=1").json()
    assert page["total"] == everything["total"] and page["rows"] == everything["rows"][1:3]
    assert client.get("/runs/stress/violations?kind=bogus").status_code == 422
    assert client.get("/runs/stress/violations?min_miss=-1").status_code == 422
    assert client.get("/runs/stress/cases/999999").status_code == 404
    assert client.get("/runs/..%2F..%2Fetc/summary").status_code == 404


def test_unknown_violation_never_reaches_sql():
    with pytest.raises(ValueError, match="unknown violation"):
        db.violations_query("miss; DROP TABLE runs")


def test_unmerged_run_still_has_a_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNS_DIR", str(tmp_path))
    run_shard(tmp_path / "solo", config_from_dict({"run_id": "solo", "cases": 30}), 0)
    assert client.get("/runs").json() == []                 # not listed until it is merged
    assert client.get("/runs/solo/summary").json()["summary"]["n_cases"] == 30
