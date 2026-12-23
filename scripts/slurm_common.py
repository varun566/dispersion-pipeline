"""Submit a run to the Slurm that this machine belongs to and wait for it."""
import subprocess
import tempfile
import time
from pathlib import Path

import yaml

import common  # noqa: F401  (puts the repo root on sys.path)
from dispersion.config import RunConfig
from dispersion.orchestrate import submit


def slurm_version() -> str:
    return subprocess.run(["sinfo", "-V"], capture_output=True, text=True, check=True).stdout.strip()


def submit_and_wait(cfg: RunConfig, runs_dir: Path, timeout_s: float = 600) -> dict:
    """Run every missing shard as one array job. `wall_s` runs from sbatch until the queue is empty."""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", dir=runs_dir) as fh:
        yaml.safe_dump(cfg.to_dict(), fh)
        fh.flush()
        start = time.perf_counter()
        job = submit(fh.name, runs_dir / cfg.run_id, cfg)
        if job is None:
            return {"job_id": None, "wall_s": 0.0}
        while time.perf_counter() - start < timeout_s:
            queue = subprocess.run(["squeue", "--noheader", "--jobs", job], capture_output=True, text=True)
            if queue.returncode != 0 or not queue.stdout.strip():
                return {"job_id": job, "wall_s": time.perf_counter() - start}
            time.sleep(0.05)
    raise TimeoutError(f"job {job} did not finish within {timeout_s:.0f} s")
