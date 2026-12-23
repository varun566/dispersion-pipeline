"""Shared helpers for scripts that write results/*.json."""
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                    # lets scripts import the package without installing it
RESULTS = ROOT / "results"


def cpu_model() -> str:
    """CPU name, or the architecture when the system does not say (for example Linux on Arm)."""
    if platform.system() == "Darwin":
        return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                              capture_output=True, text=True, check=True).stdout.strip()
    info = Path("/proc/cpuinfo")
    if info.exists():
        for line in info.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    # A container on a Mac cannot see the CPU name, so the caller may pass it in.
    return os.environ.get("HOST_CPU_MODEL") or f"unknown {platform.machine()} CPU"


def environment() -> dict:
    return {"cpu": cpu_model(), "cores": os.cpu_count(),
            "platform": f"{platform.system()} {platform.machine()}", "python": platform.python_version()}


def write_result(name: str, data: dict) -> Path:
    """Write results/<name>.json with the machine it was measured on."""
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    path.write_text(json.dumps({"measured_at": stamp, "environment": environment(), **data}, indent=2) + "\n")
    print(f"wrote {path.relative_to(ROOT)}")
    return path
