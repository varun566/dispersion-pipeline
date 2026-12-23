import sys

import numpy as np
import pandas as pd
import pytest

from dispersion.cases import INPUT_NAMES, sample_cases
from dispersion.config import RunConfig
from dispersion.guidance_plugins import PdgPlugin, ZemZevPlugin, get_plugin
from dispersion.run_shard import read_cases, run_shard, with_guidance


def test_unknown_plugin_is_rejected():
    with pytest.raises(ValueError, match="unknown guidance"):
        get_plugin("magic")


def test_missing_companion_repo_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "gnc", None)
    monkeypatch.setitem(sys.modules, "gnc.landing", None)
    with pytest.raises(RuntimeError, match="pip install"):
        PdgPlugin().run(sample_cases(7, np.arange(1)))


def test_guidance_override_gets_its_own_run_id():
    cfg = RunConfig("demo", cases=5)
    assert with_guidance(cfg, "pdg").run_id == "demo_pdg"
    assert with_guidance(cfg, None) is cfg


@pytest.mark.filterwarnings("ignore:Solution may be inaccurate")
def test_both_plugins_fly_the_same_20_cases(tmp_path, record_property):
    pytest.importorskip("gnc", reason="install the companion repo with '.[pdg]'")
    tables = {}
    for law in ("zemzev", "pdg"):
        cfg = RunConfig(f"cmp_{law}", cases=20, shards=1, guidance=law)
        run_shard(tmp_path / law, cfg, 0)
        tables[law] = read_cases(tmp_path / law)
        record_property(f"{law}_miss_m", tables[law]["miss_m"].round(4).tolist())
        assert set(tables[law]["guidance"]) == {law}
        assert tables[law]["landed"].all() and (tables[law]["miss_m"] < 1.0).all()
    a, b = tables["zemzev"], tables["pdg"]
    assert list(a.columns) == list(b.columns) and list(a.dtypes) == list(b.dtypes)
    inputs = list(INPUT_NAMES)
    pd.testing.assert_frame_equal(a[inputs], b[inputs], check_exact=True)
    assert not np.allclose(a["miss_m"], b["miss_m"])        # the two laws really are different


def test_zemzev_plugin_handles_an_empty_batch():
    assert ZemZevPlugin().run(sample_cases(7, np.arange(0))).shape[0] == 0
