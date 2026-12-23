import json
import os
import stat

import pandas as pd
import pytest

from dispersion import orchestrate
from dispersion import run_shard as rs
from dispersion.config import RunConfig

CFG = RunConfig("demo", cases=60, shards=4)


def test_finished_shards_are_skipped_and_untouched(tmp_path):
    assert orchestrate.run_local(tmp_path, CFG) == 4
    before = [rs.shard_path(tmp_path, s).stat().st_mtime_ns for s in range(4)]
    assert orchestrate.run_local(tmp_path, CFG) == 0
    assert before == [rs.shard_path(tmp_path, s).stat().st_mtime_ns for s in range(4)]


def test_damaged_shard_is_flown_again(tmp_path):
    orchestrate.run_local(tmp_path, CFG)
    path = rs.shard_path(tmp_path, 2)
    good = path.read_bytes()
    path.write_bytes(good[: len(good) // 2])
    assert orchestrate.pending_shards(tmp_path, CFG) == [2]
    assert orchestrate.run_local(tmp_path, CFG) == 1
    assert path.read_bytes() == good


def test_status_file_records_times_and_cases(tmp_path):
    orchestrate.run_local(tmp_path, CFG)
    record = json.loads(rs.status_path(tmp_path, 0).read_text())
    assert record["state"] == "done" and record["cases"] == 15 and record["errors"] == []
    assert record["started_at"] <= record["ended_at"]


def test_a_failure_is_retried_then_reported(tmp_path, monkeypatch):
    real, calls = rs.simulate_shard, []

    def flaky(cfg, shard):
        calls.append(shard)
        if len(calls) == 1:
            raise OSError("disk hiccup")
        return real(cfg, shard)

    monkeypatch.setattr(rs, "simulate_shard", flaky)
    assert rs.run_shard(tmp_path, CFG, 0, retries=1)
    record = json.loads(rs.status_path(tmp_path, 0).read_text())
    assert record["attempts"] == 2 and "disk hiccup" in record["errors"][0]

    monkeypatch.setattr(rs, "simulate_shard", lambda cfg, shard: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        rs.run_shard(tmp_path, CFG, 1, retries=1)
    report = orchestrate.status(tmp_path, CFG)
    assert (report["done"], report["failed"], report["not_started"]) == (1, 1, 2)
    assert len(report["errors"][1]) == 2


def test_merge_requires_every_case_exactly_once(tmp_path):
    orchestrate.run_local(tmp_path, CFG)
    assert orchestrate.merge(tmp_path, CFG)["unique_case_ids"] == 60
    assert (tmp_path / "run_summary.json").exists()

    # A stray file with repeated case ids must stop the merge.
    pd.read_parquet(rs.shard_path(tmp_path, 0)).to_parquet(rs.shard_path(tmp_path, 9))
    with pytest.raises(orchestrate.MergeError, match="more than once"):
        orchestrate.merge(tmp_path, CFG)
    rs.shard_path(tmp_path, 9).unlink()

    rs.shard_path(tmp_path, 3).unlink()
    with pytest.raises(orchestrate.MergeError, match="missing or damaged: 3"):
        orchestrate.merge(tmp_path, CFG)


@pytest.mark.parametrize("shards, expected", [
    ([0], "0"), ([0, 1, 2, 3], "0-3"), ([0, 2, 3, 7], "0,2-3,7"), ([], "")])
def test_array_spec(shards, expected):
    assert orchestrate.array_spec(shards) == expected


def test_submit_sends_only_missing_shards(tmp_path, monkeypatch):
    """A stand-in sbatch records its arguments. The real scheduler is exercised by scripts/slurm_run.sh."""
    fake, log = tmp_path / "bin" / "sbatch", tmp_path / "args.txt"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "$@" > "{log}"\necho 42\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    run_dir = tmp_path / "runs" / "demo"
    rs.run_shard(run_dir, CFG, 1)
    assert orchestrate.submit("c.yaml", run_dir, CFG) == "42"
    assert "--array=0,2-3 " in log.read_text()

    orchestrate.run_local(run_dir, CFG)
    log.unlink()
    assert orchestrate.submit("c.yaml", run_dir, CFG) is None
    assert not log.exists()                                 # a finished run never calls sbatch


def test_shard_index_out_of_range(tmp_path):
    with pytest.raises(ValueError, match="outside"):
        rs.run_shard(tmp_path, CFG, 4)
