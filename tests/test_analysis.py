import json

import numpy as np
import pytest

from dispersion import sensitivity
from dispersion.analysis import (
    convergence,
    ellipse,
    failing_rules,
    fit_tree,
    landing_metrics,
    rule_text,
    score_rules,
)
from dispersion.cases import INPUT_NAMES
from dispersion.config import RunConfig, config_from_dict
from dispersion.orchestrate import run_local


def test_fast_metrics_match_the_full_ellipse():
    rng = np.random.default_rng(1)
    x, y = rng.normal(size=500), rng.normal(size=500) * 0.4 + 0.2
    e = ellipse(x, y)
    major, minor, p95 = landing_metrics(x, y)
    assert major == pytest.approx(e["semi_major_m"]) and minor == pytest.approx(e["semi_minor_m"])
    assert p95 == pytest.approx(np.percentile(np.hypot(x, y), 95))


def test_convergence_intervals_shrink_and_cover_the_truth():
    rng = np.random.default_rng(2)
    x, y = rng.normal(size=20_000) * 2.0, rng.normal(size=20_000)
    small, large = convergence(x, y, [500, 20_000], n_boot=200)
    for name, truth in (("semi_major_m", 6.0), ("semi_minor_m", 3.0)):
        assert large[name]["half_width_pct"] < small[name]["half_width_pct"] / 3
        assert large[name]["ci_low"] < truth * 1.01 and large[name]["ci_high"] > truth * 0.99


def test_tree_recovers_a_planted_rule():
    rng = np.random.default_rng(3)
    x = rng.normal(size=(4000, len(INPUT_NAMES)))
    mass, vz = INPUT_NAMES.index("mass_kg"), INPUT_NAMES.index("vz0_mps")
    failed = (x[:, mass] <= -1.0) & (x[:, vz] > 0.5)
    rules = failing_rules(fit_tree(x, failed))
    score = score_rules(rules, x, failed)
    assert score["failures_matched_pct"] > 99 and score["failure_rate_when_matched_pct"] > 95
    limits = {(j, op): t for j, op, t in rules[0]}
    assert limits[(mass, "<=")] == pytest.approx(-1.0, abs=0.05)
    assert limits[(vz, ">")] == pytest.approx(0.5, abs=0.05)


def test_tree_needs_both_outcomes():
    with pytest.raises(ValueError, match="both failing and passing"):
        fit_tree(np.zeros((10, 12)), np.zeros(10))


def test_rule_text_merges_limits_and_adds_units():
    mass, thrust = INPUT_NAMES.index("mass_kg"), INPUT_NAMES.index("thrust_scale")
    text = rule_text([(mass, "<=", 23000.0), (mass, "<=", 22500.0), (mass, ">", 21000.0), (thrust, ">", 1.02)])
    assert text == "start mass is between 21,000 kg and 22,500 kg and thrust scale is above 1.020"


def test_sobol_matches_a_linear_model(monkeypatch):
    """For y = 3a + b with equal input spreads, the exact indices are 0.9 and 0.1."""
    def linear(params):
        out = np.zeros((len(params), len(sensitivity.OUTPUT_NAMES)))
        fuel = sensitivity.OUTPUT_NAMES.index("fuel_kg")
        out[:, fuel] = 3 * params[:, INPUT_NAMES.index("vx0_mps")] + params[:, INPUT_NAMES.index("vy0_mps")]
        out[:, sensitivity.OUTPUT_NAMES.index("miss_m")] = np.exp(params[:, INPUT_NAMES.index("vx0_mps")])
        return out

    monkeypatch.setattr(sensitivity, "simulate_batch", linear)
    fuel = sensitivity.sobol_indices(RunConfig("t"), n_base=2048)["targets"]["fuel_kg"]
    top = {r["input"]: r for r in fuel["indices"][:2]}
    assert top["vx0_mps"]["s1"] == pytest.approx(0.9, abs=0.03)
    assert top["vy0_mps"]["st"] == pytest.approx(0.1, abs=0.03)
    assert fuel["settled"] and fuel["s1_sum"] == pytest.approx(1.0, abs=0.03)


def test_sobol_refuses_the_slow_guidance_law():
    with pytest.raises(ValueError, match="only offered for zemzev"):
        sensitivity.sobol_indices(RunConfig("t", guidance="pdg"))


def test_sensitivity_command_writes_into_the_run(tmp_path, monkeypatch):
    cfg = config_from_dict({"run_id": "s", "cases": 20})
    run_local(tmp_path / "s", cfg)
    monkeypatch.setattr("sys.argv", ["sensitivity", str(tmp_path / "s"), "--n-base", "64"])
    sensitivity.main()
    saved = json.loads((tmp_path / "s" / "sensitivity.json").read_text())
    assert saved["case_hash"] == cfg.case_hash() and saved["simulations"] == 64 * 14
    monkeypatch.setattr(sensitivity, "sobol_indices", None)
    sensitivity.main()                                      # the finished study is not computed again
