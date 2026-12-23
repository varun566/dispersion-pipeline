"""Guidance plugins. Each has a `name` and `run(params) -> outputs`.

`params` has one row per case (columns = INPUT_NAMES) and `outputs` has columns = OUTPUT_NAMES,
so the rest of the pipeline does not care which guidance law flew the cases.
"""
import math
import os
from concurrent.futures import ProcessPoolExecutor
from typing import Protocol

import numpy as np

from .cases import INPUT_NAMES, MEANS
from .sim import N_OUT, OUTPUT_NAMES, air_density, simulate_batch


class GuidancePlugin(Protocol):
    name: str

    def run(self, params: np.ndarray) -> np.ndarray:
        """Fly every row of `params` and return one row of outputs per case."""
        ...


class ZemZevPlugin:
    """Default: the Numba ZEM/ZEV batch in sim.py."""
    name = "zemzev"

    def run(self, params: np.ndarray) -> np.ndarray:
        return simulate_batch(params)


# One solver per worker process. Building the CVXPY problem takes much longer than solving it.
_solver = None
_nominal_tf = 0.0


def _start_pdg_worker() -> None:
    global _solver, _nominal_tf
    from gnc.guidance.pdg import PDGSolver
    from gnc.vehicle import Vehicle
    _solver = PDGSolver(Vehicle())
    x0 = dict(zip(INPUT_NAMES, MEANS, strict=True))
    _nominal_tf = _solver.best_time_of_flight(
        np.array([x0["x0_m"], x0["y0_m"], x0["z0_m"]]),
        np.array([x0["vx0_mps"], x0["vy0_mps"], x0["vz0_mps"]]), x0["mass_kg"])


def fly_pdg_case(params: np.ndarray) -> list[float]:
    """Fly one case with the companion repo's closed-loop PDG and convert to OUTPUT_NAMES."""
    from gnc.landing import fly_landing
    if _solver is None:
        _start_pdg_worker()
    p = dict(zip(INPUT_NAMES, (float(v) for v in params), strict=True))
    wind = np.array([p["wind_e_mps"], p["wind_n_mps"], 0.0])
    res = fly_landing(
        _solver, np.array([p["x0_m"], p["y0_m"], p["z0_m"]]),
        np.array([p["vx0_mps"], p["vy0_mps"], p["vz0_mps"]]), p["mass_kg"], _nominal_tf, wind=wind,
        thrust_scale=p["thrust_scale"], isp_scale=p["isp_scale"], cd_scale=p["cd_scale"], record=True)
    history = res["history"]                                # rows: t, r(3), v(3), m, thrust command(3)
    thrust = history[:, 8:11]
    lit = thrust[:, 2] > 0.0
    tilt = np.arctan2(np.hypot(thrust[lit, 0], thrust[lit, 1]), thrust[lit, 2])
    v_air = history[:, 4:7] - wind
    max_q = max(0.5 * air_density(z) * float(v @ v) for z, v in zip(history[:, 3], v_air, strict=True))
    row = {"touch_x_m": res["r"][0], "touch_y_m": res["r"][1], "miss_m": res["miss"],
           "touchdown_mps": res["touchdown_speed"], "fuel_kg": res["fuel"], "flight_time_s": res["t"],
           "max_tilt_deg": math.degrees(tilt.max()) if lit.any() else 0.0, "max_q_pa": max_q,
           "landed": float(res["r"][2] <= 0.0), "out_of_propellant": float(res["out_of_prop"])}
    return [float(row[name]) for name in OUTPUT_NAMES]


def worker_count() -> int:
    """CPUs this job may use: the SLURM allocation if there is one, otherwise the whole machine."""
    return int(os.environ.get("SLURM_CPUS_PER_TASK") or os.cpu_count() or 1)


class PdgPlugin:
    """Convex powered-descent guidance from booster-gnc-sim (optional dependency).

    CVXPY cannot run inside Numba, so the cases are spread over worker processes.
    """
    name = "pdg"

    def __init__(self, workers: int | None = None) -> None:
        self.workers = workers or worker_count()

    def run(self, params: np.ndarray) -> np.ndarray:
        try:
            import gnc.landing  # noqa: F401
        except ImportError as err:
            raise RuntimeError("PDG guidance needs the companion repo. "
                               "Install it with: pip install -e '.[pdg]'") from err
        if len(params) == 0:
            return np.empty((0, N_OUT))
        workers = min(self.workers, len(params))
        if workers == 1:
            return np.array([fly_pdg_case(p) for p in params])
        with ProcessPoolExecutor(workers, initializer=_start_pdg_worker) as pool:
            return np.array(list(pool.map(fly_pdg_case, params)))   # map keeps the case order


def get_plugin(name: str) -> GuidancePlugin:
    """Look up a plugin by the name used in configs and on the command line."""
    plugins = {"zemzev": ZemZevPlugin, "pdg": PdgPlugin}
    if name not in plugins:
        raise ValueError(f"unknown guidance '{name}'. Choose from: {', '.join(plugins)}")
    return plugins[name]()
