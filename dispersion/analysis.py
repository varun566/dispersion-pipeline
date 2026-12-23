"""Statistics on a table of finished cases: landing ellipse, violations and summary."""
import math

import numpy as np
import pandas as pd

LIMITS = {"miss_m": 1.0, "touchdown_mps": 2.0}
VIOLATIONS = ("miss", "touchdown_speed", "out_of_propellant", "not_landed")
# A 2-D Gaussian holds 1 - exp(-k^2 / 2) of its mass inside the k-sigma ellipse.
GAUSSIAN_3SIGMA_2D = 1.0 - math.exp(-4.5)


def ellipse(x: np.ndarray, y: np.ndarray, k: float = 3.0) -> dict:
    """k-sigma ellipse from the sample covariance, with the share of points it really contains."""
    points = np.column_stack([x, y])
    centre = points.mean(axis=0)
    cov = np.cov(points, rowvar=False)
    values, vectors = np.linalg.eigh(cov)                  # ascending eigenvalues
    values = np.maximum(values, 0.0)
    major = vectors[:, 1]
    offset = (points - centre) @ vectors                   # coordinates along the ellipse axes
    with np.errstate(divide="ignore", invalid="ignore"):
        d2 = np.nansum(offset**2 / values, axis=1)         # squared Mahalanobis distance
    return {"center_x_m": float(centre[0]), "center_y_m": float(centre[1]),
            "semi_major_m": float(k * math.sqrt(values[1])),
            "semi_minor_m": float(k * math.sqrt(values[0])),
            "angle_deg": float(math.degrees(math.atan2(major[1], major[0])) % 180.0),
            "k_sigma": k, "containment": float(np.mean(d2 <= k * k)),
            "containment_gaussian": 1.0 - math.exp(-k * k / 2.0)}


def flag_violations(cases: pd.DataFrame, limits: dict | None = None) -> pd.DataFrame:
    """One boolean column per limit in VIOLATIONS. A case may break several limits."""
    limits = {**LIMITS, **(limits or {})}
    return pd.DataFrame({
        "miss": cases["miss_m"] > limits["miss_m"],
        "touchdown_speed": cases["touchdown_mps"] > limits["touchdown_mps"],
        "out_of_propellant": cases["out_of_propellant"].astype(bool),
        "not_landed": ~cases["landed"].astype(bool)}, index=cases.index)


def summarize(cases: pd.DataFrame, limits: dict | None = None) -> dict:
    """Headline numbers for a run."""
    flags = flag_violations(cases, limits)

    def spread(column: str) -> dict:
        p50, p95, p99 = np.percentile(cases[column], [50, 95, 99])
        return {"p50": float(p50), "p95": float(p95), "p99": float(p99),
                "max": float(cases[column].max())}

    return {"n_cases": len(cases), "landed_pct": float(100 * cases["landed"].mean()),
            "limits": {**LIMITS, **(limits or {})},
            "miss_m": spread("miss_m"), "touchdown_mps": spread("touchdown_mps"),
            "fuel_kg": spread("fuel_kg"), "flight_time_s": spread("flight_time_s"),
            "max_tilt_deg": spread("max_tilt_deg"), "max_q_pa": spread("max_q_pa"),
            "ellipse": ellipse(cases["touch_x_m"].to_numpy(), cases["touch_y_m"].to_numpy()),
            "violating_cases": int(flags.any(axis=1).sum()),
            "violations": {name: int(flags[name].sum()) for name in VIOLATIONS}}
