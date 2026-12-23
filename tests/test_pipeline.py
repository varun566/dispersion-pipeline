import math

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from api.main import app
from dispersion.analysis import GAUSSIAN_3SIGMA_2D, ellipse, flag_violations
from dispersion.cases import MEANS, sample_cases
from dispersion.config import RunConfig
from dispersion.orchestrate import merge, run_local
from dispersion.run_shard import build_table, read_cases, run_shard
from dispersion.sim import OUTPUT_NAMES, simulate_batch, simulate_batch_python


def test_shard_count_does_not_change_any_case(tmp_path):
    tables = []
    for shards in (1, 3, 32):
        folder = tmp_path / str(shards)
        for s in range(shards):
            run_shard(folder, RunConfig("x", cases=200, shards=shards), s)
        tables.append(read_cases(folder))
    pd.testing.assert_frame_equal(tables[0], tables[1], check_exact=True)
    pd.testing.assert_frame_equal(tables[0], tables[2], check_exact=True)


def test_numba_matches_pure_python():
    params = sample_cases(3, np.arange(8))
    np.testing.assert_allclose(simulate_batch(params), simulate_batch_python(params), rtol=1e-9, atol=1e-9)


def test_nominal_case_lands_softly_on_the_pad():
    out = dict(zip(OUTPUT_NAMES, simulate_batch(MEANS[None])[0], strict=True))
    assert out["landed"] == 1.0 and out["out_of_propellant"] == 0.0
    assert out["miss_m"] < 0.1 and out["touchdown_mps"] < 1.5


def test_1k_dispersed_cases_stay_inside_limits():
    ids = np.arange(1000)
    params = sample_cases(7, ids)
    cases = build_table(ids, params, simulate_batch(params))
    assert not flag_violations(cases).to_numpy().any()


def test_ellipse_recovers_a_known_gaussian():
    rng = np.random.default_rng(0)
    angle = math.radians(30)
    turn = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
    pts = (rng.normal(size=(200_000, 2)) * [2.0, 0.5]) @ turn.T + [1.0, -2.0]
    e = ellipse(pts[:, 0], pts[:, 1])
    assert math.isclose(e["semi_major_m"], 6.0, rel_tol=0.01)
    assert math.isclose(e["semi_minor_m"], 1.5, rel_tol=0.01)
    assert math.isclose(e["angle_deg"], 30.0, abs_tol=0.5)
    assert abs(e["containment"] - GAUSSIAN_3SIGMA_2D) < 0.001


def test_run_to_api_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNS_DIR", str(tmp_path))
    cfg = RunConfig("demo", cases=100, shards=2)
    run_local(tmp_path / "demo", cfg)
    merge(tmp_path / "demo", cfg)
    client = TestClient(app)
    assert client.get("/runs").json()[0]["run_id"] == "demo"
    assert client.get("/runs/demo/summary").json()["summary"]["n_cases"] == 100
    assert len(client.get("/runs/demo/touchdowns").json()["touch_x_m"]) == 100
    assert client.get("/runs/demo/violations").json() == {"total": 0, "rows": []}
    assert client.get("/runs/nope/summary").status_code == 404
