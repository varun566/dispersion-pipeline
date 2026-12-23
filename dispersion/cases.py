"""Dispersed inputs, their distributions, and per-case random draws.

Case i of a run draws only from the stream seeded by (run seed, i). Shard count, worker count
and backend therefore cannot change any case.

Every sampling mode works in two steps: draw uniforms in [0, 1), then push them through each
input's inverse CDF. The Sobol study reuses the second step on its own uniform design.
"""
import math
from statistics import NormalDist

import numpy as np

INPUT_NAMES = ("thrust_scale", "isp_scale", "cd_scale", "wind_e_mps", "wind_n_mps", "mass_kg",
               "x0_m", "y0_m", "z0_m", "vx0_mps", "vy0_mps", "vz0_mps")

# Plain-language name and unit of each input, for reports and the dashboard.
INPUT_LABELS = {
    "thrust_scale": ("Thrust scale", ""), "isp_scale": ("Specific impulse scale", ""),
    "cd_scale": ("Drag scale", ""), "wind_e_mps": ("Wind toward east", "m/s"),
    "wind_n_mps": ("Wind toward north", "m/s"), "mass_kg": ("Start mass", "kg"),
    "x0_m": ("Start position east", "m"), "y0_m": ("Start position north", "m"),
    "z0_m": ("Start altitude", "m"), "vx0_mps": ("Start velocity east", "m/s"),
    "vy0_mps": ("Start velocity north", "m/s"), "vz0_mps": ("Start velocity up", "m/s"),
}

# (mean, one sigma) per input. Illustrative values, the same as the companion repo.
DEFAULT_NORMALS = {
    "thrust_scale": (1.0, 0.02), "isp_scale": (1.0, 0.01), "cd_scale": (1.0, 0.10),
    "wind_e_mps": (0.0, 5.0), "wind_n_mps": (0.0, 5.0), "mass_kg": (25_000.0, 500.0),
    "x0_m": (400.0, 50.0), "y0_m": (-300.0, 50.0), "z0_m": (1500.0, 100.0),
    "vx0_mps": (-20.0, 5.0), "vy0_mps": (15.0, 5.0), "vz0_mps": (-90.0, 5.0),
}
MEANS = np.array([DEFAULT_NORMALS[n][0] for n in INPUT_NAMES])
DEFAULT_INPUTS = {name: {"dist": "normal", "mean": mean, "sigma": sigma}
                  for name, (mean, sigma) in DEFAULT_NORMALS.items()}

# Parameters each distribution needs. config.py uses this table to validate run files.
DISTRIBUTIONS = {
    "normal": ("mean", "sigma"),
    "uniform": ("low", "high"),
    "truncated_normal": ("mean", "sigma", "low", "high"),
}
_LHS_TAG = 0x1A5                       # keeps the strata shuffles apart from the per-case streams
_STANDARD = NormalDist()
_inverse_normal_cdf = np.vectorize(_STANDARD.inv_cdf, otypes=[float])


def from_uniform(u: np.ndarray, spec: dict) -> np.ndarray:
    """Map uniforms in [0, 1) to one input's distribution with its inverse CDF."""
    if spec["dist"] == "uniform":
        return spec["low"] + u * (spec["high"] - spec["low"])
    if spec["dist"] == "truncated_normal":
        # Squeeze the uniforms into the part of the normal CDF between the two bounds.
        lo = _STANDARD.cdf((spec["low"] - spec["mean"]) / spec["sigma"])
        hi = _STANDARD.cdf((spec["high"] - spec["mean"]) / spec["sigma"])
        u = lo + u * (hi - lo)
    z = _inverse_normal_cdf(np.clip(u, 2.0**-53, 1.0 - 2.0**-53))   # the inverse is infinite at 0 and 1
    x = spec["mean"] + spec["sigma"] * z
    return np.clip(x, spec["low"], spec["high"]) if spec["dist"] == "truncated_normal" else x


def inputs_from_uniform(u: np.ndarray, inputs: dict) -> np.ndarray:
    """Turn an (n, 12) array of uniforms into dispersed inputs, one column per INPUT_NAMES entry."""
    return np.column_stack([from_uniform(u[:, j], inputs[name]) for j, name in enumerate(INPUT_NAMES)])


def latin_hypercube_strata(seed: int, n_cases: int, case_ids: np.ndarray) -> np.ndarray:
    """Stratum of each case for each input: an independent shuffle of 0..n_cases-1 per input.

    Every shard rebuilds the full shuffle and keeps its own rows, so sharding has no effect.
    """
    return np.column_stack([
        np.random.default_rng([seed, _LHS_TAG, j]).permutation(n_cases)[case_ids]
        for j in range(len(INPUT_NAMES))])


def sample_cases(seed: int, case_ids: np.ndarray, inputs: dict | None = None,
                 latin_hypercube: bool = False, n_cases: int | None = None) -> np.ndarray:
    """Dispersed inputs for the given case ids, one row per case.

    `n_cases` is the size of the whole run. Latin hypercube sampling needs it to set the strata.
    """
    case_ids = np.asarray(case_ids, dtype=np.int64)
    if case_ids.size == 0:
        return np.empty((0, len(INPUT_NAMES)))
    u = np.array([np.random.default_rng([seed, int(i)]).random(len(INPUT_NAMES)) for i in case_ids])
    if latin_hypercube:
        if n_cases is None:
            raise ValueError("latin hypercube sampling needs n_cases")
        u = (latin_hypercube_strata(seed, n_cases, case_ids) + u) / n_cases
    return inputs_from_uniform(u, inputs or DEFAULT_INPUTS)


def is_finite_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
