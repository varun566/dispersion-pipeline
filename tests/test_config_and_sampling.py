import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dispersion.cases import DEFAULT_INPUTS, INPUT_NAMES, sample_cases
from dispersion.config import ConfigError, config_from_dict, load_config
from dispersion.run_shard import read_cases, run_shard, shard_path

ROOT = Path(__file__).parents[1]
UNIFORM_WIND = {"wind_e_mps": {"dist": "uniform", "low": -10, "high": 10}}
TRUNCATED_MASS = {"mass_kg": {"dist": "truncated_normal", "mean": 25000, "sigma": 800,
                              "low": 24000, "high": 26500}}
MODES = {
    "normal": {},
    "uniform": {"inputs": UNIFORM_WIND},
    "truncated_normal": {"inputs": TRUNCATED_MASS},
    "latin_hypercube": {"latin_hypercube": True, "inputs": {**UNIFORM_WIND, **TRUNCATED_MASS}},
}


def fly(folder, **settings):
    cfg = config_from_dict({"run_id": "t", "cases": 120, **settings})
    for shard in range(cfg.shards):
        run_shard(folder, cfg, shard)
    return cfg


def shard_bytes(folder, shard):
    return shard_path(folder, shard).read_bytes()


@pytest.mark.parametrize("mode", MODES)
def test_shard_count_invariance_in_every_sampling_mode(tmp_path, mode):
    tables = []
    for shards in (1, 3, 32):
        fly(tmp_path / str(shards), shards=shards, **MODES[mode])
        tables.append(read_cases(tmp_path / str(shards)))
    for other in tables[1:]:
        pd.testing.assert_frame_equal(tables[0], other, check_exact=True)


@pytest.mark.parametrize("mode", MODES)
def test_same_config_and_seed_give_identical_bytes(tmp_path, mode):
    for name in ("a", "b"):
        fly(tmp_path / name, shards=3, **MODES[mode])
    for shard in range(3):
        assert shard_bytes(tmp_path / "a", shard) == shard_bytes(tmp_path / "b", shard)


def test_run_can_be_repeated_from_its_own_metadata(tmp_path):
    fly(tmp_path / "a", shards=2, **MODES["latin_hypercube"])
    stored = json.loads((tmp_path / "a" / "run.json").read_text())["config"]
    cfg = config_from_dict(stored)
    for shard in range(cfg.shards):
        run_shard(tmp_path / "b", cfg, shard)
        assert shard_bytes(tmp_path / "a", shard) == shard_bytes(tmp_path / "b", shard)


def test_a_different_seed_changes_the_cases():
    assert not np.allclose(sample_cases(1, np.arange(5)), sample_cases(2, np.arange(5)))


def test_latin_hypercube_puts_one_case_in_every_stratum():
    n = 500
    unit = {name: {"dist": "uniform", "low": 0.0, "high": 1.0} for name in INPUT_NAMES}
    u = sample_cases(7, np.arange(n), unit, latin_hypercube=True, n_cases=n)
    for column in u.T:
        assert sorted(np.floor(column * n).astype(int)) == list(range(n))
    # The shuffles must be independent, otherwise the inputs would be correlated.
    corr = np.corrcoef(u, rowvar=False) - np.eye(len(INPUT_NAMES))
    assert np.abs(corr).max() < 0.2


def test_distributions_have_the_requested_shape():
    inputs = {**DEFAULT_INPUTS, **UNIFORM_WIND, **TRUNCATED_MASS}
    x = pd.DataFrame(sample_cases(7, np.arange(20_000), inputs), columns=INPUT_NAMES)
    assert x["z0_m"].mean() == pytest.approx(1500, abs=3) and x["z0_m"].std() == pytest.approx(100, rel=0.02)
    assert x["wind_e_mps"].between(-10, 10).all()
    assert x["wind_e_mps"].std() == pytest.approx(20 / 12**0.5, rel=0.02)
    assert x["mass_kg"].between(24000, 26500).all()
    assert x["mass_kg"].quantile(0.5) == pytest.approx(25093, abs=25)   # median from the truncated CDF


@pytest.mark.parametrize("change, message", [
    ({"sede": 3}, "unknown key.*sede"),
    ({"inputs": {"gravity": {"dist": "normal", "mean": 0, "sigma": 1}}}, "unknown key.*gravity"),
    ({"inputs": {"z0_m": {"dist": "normal", "mean": 1500, "sd": 1}}}, "unknown key.*sd"),
    ({"inputs": {"z0_m": {"dist": "normal", "mean": 1500}}}, "missing key.*sigma"),
    ({"inputs": {"z0_m": {"dist": "beta"}}}, "dist must be one of"),
    ({"inputs": {"z0_m": {"dist": "uniform", "low": 5, "high": 1}}}, "low must be below"),
    ({"inputs": {"mass_kg": {"dist": "normal", "mean": 100, "sigma": 50}}}, "not physical"),
    ({"inputs": {"z0_m": {"dist": "normal", "mean": float("nan"), "sigma": 1}}}, "finite"),
    ({"limits": {"speed": 1}}, "unknown key.*speed"),
    ({"cases": 0}, "cases must be"),
    ({"cases": "many"}, "cases must be"),
    ({"cases": 3, "shards": 4}, "shards must not exceed"),
    ({"guidance": "magic"}, "guidance must be"),
    ({"run_id": "../escape"}, "run_id must be"),
])
def test_bad_configs_fail_and_name_the_problem(change, message):
    with pytest.raises(ConfigError, match=message):
        config_from_dict({"run_id": "t", **change})


@pytest.mark.parametrize("text", ["- just\n- a list", "run_id: [unclosed"])
def test_malformed_files_fail_clearly(tmp_path, text):
    path = tmp_path / "bad.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError, match="bad.yaml"):
        load_config(path)


@pytest.mark.parametrize("name", ["nominal", "high_wind"])
def test_shipped_configs_load(name):
    assert load_config(ROOT / "configs" / f"{name}.yaml").cases == 10_000


def test_a_run_folder_refuses_different_settings(tmp_path):
    fly(tmp_path / "a", seed=1)
    with pytest.raises(ConfigError, match="different settings"):
        fly(tmp_path / "a", seed=2)
