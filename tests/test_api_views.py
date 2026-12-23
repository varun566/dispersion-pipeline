import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api.main import app
from dispersion.config import RunConfig, config_from_dict
from dispersion.orchestrate import merge, run_local
from dispersion.run_shard import read_cases

client = TestClient(app)


@pytest.fixture
def two_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNS_DIR", str(tmp_path))
    light = {"mass_kg": {"dist": "normal", "mean": 23000, "sigma": 400}}      # little propellant: some fail
    for cfg in (RunConfig("a", cases=60), config_from_dict({"run_id": "b", "cases": 200, "inputs": light})):
        run_local(tmp_path / cfg.run_id, cfg)
        merge(tmp_path / cfg.run_id, cfg)
    return tmp_path


def test_replayed_flight_ends_where_the_stored_case_did(two_runs):
    stored = read_cases(two_runs / "b").iloc[17]
    path = client.get("/runs/b/cases/17/trajectory").json()
    assert path["x"][-1] == pytest.approx(stored["touch_x_m"], abs=1e-4)
    assert path["y"][-1] == pytest.approx(stored["touch_y_m"], abs=1e-4)
    assert path["z"][-1] == 0.0 and path["t"][-1] == pytest.approx(stored["flight_time_s"], abs=1e-4)
    assert path["mass"][0] == pytest.approx(stored["mass_kg"], abs=1e-3)
    assert np.all(np.diff(path["t"]) > 0)


def test_fan_holds_the_first_cases_and_the_worst_flagged_ones(two_runs):
    flights = {f["case_id"]: f for f in client.get("/runs/b/fan?n=10").json()["flights"]}
    rows = client.get("/runs/b/violations?limit=1000").json()["rows"]
    flagged = {r["case_id"] for r in rows}
    assert flagged                                          # the light run must break something
    assert set(range(10)) | {r["case_id"] for r in rows[:25]} == set(flights)
    assert all(f["flagged"] == (i in flagged) for i, f in flights.items())
    assert client.get("/runs/b/fan?n=0").status_code == 422


def test_compare_lists_changed_settings_and_differences(two_runs):
    r = client.get("/compare?a=a&b=b").json()
    assert [c["setting"] for c in r["changed"]] == ["cases", "mass_kg"]
    fuel = [r[k]["summary"]["fuel_kg"]["p50"] for k in "ab"]
    assert r["delta"]["fuel_kg"]["p50"] == pytest.approx(fuel[1] - fuel[0])
    assert client.get("/compare?a=a&b=zzz").status_code == 404


def test_sensitivity_endpoint(two_runs):
    missing = client.get("/runs/a/sensitivity")
    assert missing.status_code == 404 and "dispersion.sensitivity" in missing.json()["detail"]
    (two_runs / "a" / "sensitivity.json").write_text(json.dumps({"run_id": "a"}))
    assert client.get("/runs/a/sensitivity").json() == {"run_id": "a"}


def test_replay_is_refused_for_pdg_runs(two_runs):
    path = two_runs / "a" / "run.json"
    meta = json.loads(path.read_text())
    meta["config"]["guidance"] = "pdg"
    path.write_text(json.dumps(meta))
    assert client.get("/runs/a/cases/1/trajectory").status_code == 409


def test_studies_and_input_labels():
    assert client.get("/studies/convergence").json()["rows"]
    assert client.get("/studies/secrets").status_code == 422
    assert len(client.get("/inputs").json()) == 12
