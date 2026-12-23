"""Dispersed inputs and per-case random draws.

Case i of a run draws only from the stream seeded by (run seed, i). Shard count, worker count
and backend therefore cannot change any case.
"""
import numpy as np

INPUT_NAMES = ("thrust_scale", "isp_scale", "cd_scale", "wind_e_mps", "wind_n_mps", "mass_kg",
               "x0_m", "y0_m", "z0_m", "vx0_mps", "vy0_mps", "vz0_mps")

# (mean, one sigma) per input. Illustrative values, the same as the companion repo.
DEFAULT_NORMALS = {
    "thrust_scale": (1.0, 0.02), "isp_scale": (1.0, 0.01), "cd_scale": (1.0, 0.10),
    "wind_e_mps": (0.0, 5.0), "wind_n_mps": (0.0, 5.0), "mass_kg": (25_000.0, 500.0),
    "x0_m": (400.0, 50.0), "y0_m": (-300.0, 50.0), "z0_m": (1500.0, 100.0),
    "vx0_mps": (-20.0, 5.0), "vy0_mps": (15.0, 5.0), "vz0_mps": (-90.0, 5.0),
}
MEANS = np.array([DEFAULT_NORMALS[n][0] for n in INPUT_NAMES])
SIGMAS = np.array([DEFAULT_NORMALS[n][1] for n in INPUT_NAMES])


def sample_cases(seed: int, case_ids: np.ndarray) -> np.ndarray:
    """Dispersed inputs for the given case ids, one row per case."""
    return np.array([np.random.default_rng([seed, int(i)]).normal(MEANS, SIGMAS)
                     for i in case_ids]).reshape(-1, len(INPUT_NAMES))
