"""Statistics on a table of finished cases: ellipse, violations, convergence and failure rules."""
import math

import numpy as np
import pandas as pd

from .cases import INPUT_LABELS, INPUT_NAMES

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


# ---------------------------------------------------------------- convergence

CONVERGENCE_METRICS = ("semi_major_m", "semi_minor_m", "miss_p95_m")


def landing_metrics(x: np.ndarray, y: np.ndarray, k: float = 3.0) -> np.ndarray:
    """The numbers tracked by the convergence study, in CONVERGENCE_METRICS order."""
    dx, dy = x - x.mean(), y - y.mean()
    n = len(x) - 1
    a, b, c = dx @ dx / n, dy @ dy / n, dx @ dy / n         # 2x2 covariance [[a, c], [c, b]]
    mid, gap = (a + b) / 2, math.hypot((a - b) / 2, c)      # its eigenvalues are mid +- gap
    return np.array([k * math.sqrt(mid + gap), k * math.sqrt(max(mid - gap, 0.0)),
                     np.percentile(np.hypot(x, y), 95)])


def convergence(x: np.ndarray, y: np.ndarray, sizes: list[int], n_boot: int = 500,
                seed: int = 0) -> list[dict]:
    """Estimate the landing metrics from the first N cases, with bootstrap 95% intervals.

    The first N cases of a run are themselves a valid N-case run, because every case has its own stream.
    """
    rows = []
    for n in sizes:
        rng = np.random.default_rng([seed, n])
        xs, ys = x[:n], y[:n]
        boot = np.empty((n_boot, len(CONVERGENCE_METRICS)))
        for i in range(n_boot):
            pick = rng.integers(0, n, n)                    # resample the cases with replacement
            boot[i] = landing_metrics(xs[pick], ys[pick])
        low, high = np.percentile(boot, [2.5, 97.5], axis=0)
        row = {"n": n}
        for j, (name, value) in enumerate(zip(CONVERGENCE_METRICS, landing_metrics(xs, ys), strict=True)):
            row[name] = {"estimate": float(value), "ci_low": float(low[j]), "ci_high": float(high[j]),
                         "half_width_pct": float(50 * (high[j] - low[j]) / value)}
        rows.append(row)
    return rows


# ---------------------------------------------------------------- failure rules

def _best_split(x: np.ndarray, failed: np.ndarray, weight: np.ndarray,
                min_leaf: int) -> tuple[float, int, float] | None:
    """Split (feature, threshold) with the lowest weighted Gini impurity: (impurity, feature, threshold)."""
    best = None
    for j in range(x.shape[1]):
        order = np.argsort(x[:, j], kind="stable")
        v, w, f = x[order, j], weight[order], (weight * failed)[order]
        left_w, left_f = np.cumsum(w)[:-1], np.cumsum(f)[:-1]
        right_w, right_f = w.sum() - left_w, f.sum() - left_f
        # Gini impurity of a group times its weight: 2 * f * (w - f) / w
        impurity = 2 * left_f * (left_w - left_f) / left_w + 2 * right_f * (right_w - right_f) / right_w
        size = np.arange(1, len(v))
        allowed = (v[1:] > v[:-1]) & (size >= min_leaf) & (len(v) - size >= min_leaf)
        if not allowed.any():
            continue
        i = int(np.argmin(np.where(allowed, impurity, np.inf)))
        if best is None or impurity[i] < best[0]:
            best = (float(impurity[i]), j, float((v[i] + v[i + 1]) / 2))
    return best


def fit_tree(x: np.ndarray, failed: np.ndarray, depth: int = 3, min_leaf: int = 5) -> dict:
    """Small CART classification tree. Both classes get equal total weight, because failures are rare."""
    failed = failed.astype(bool)
    if failed.all() or not failed.any():
        raise ValueError("the tree needs both failing and passing cases")
    weight = np.where(failed, 0.5 / failed.sum(), 0.5 / (~failed).sum())

    def grow(rows: np.ndarray, level: int) -> dict:
        f = failed[rows]
        fail_weight = weight[rows][f].sum()
        leaf = {"fails": bool(fail_weight > weight[rows].sum() / 2)}
        if level == depth or f.all() or not f.any() or len(rows) < 2 * min_leaf:
            return leaf
        split = _best_split(x[rows], f, weight[rows], min_leaf)
        if split is None:
            return leaf
        _, feature, threshold = split
        below = x[rows, feature] <= threshold
        left, right = grow(rows[below], level + 1), grow(rows[~below], level + 1)
        if "feature" not in left and "feature" not in right and left["fails"] == right["fails"]:
            return leaf                                     # the split does not change any prediction
        return {"feature": feature, "threshold": threshold, "left": left, "right": right}

    return grow(np.arange(len(x)), 0)


def failing_rules(tree: dict) -> list[list[tuple[int, str, float]]]:
    """Paths that end in a failing leaf, as lists of (feature, '<=' or '>', threshold)."""
    def walk(node: dict, path: list) -> list:
        if "feature" not in node:
            return [path] if node["fails"] else []
        j, t = node["feature"], node["threshold"]
        return walk(node["left"], [*path, (j, "<=", t)]) + walk(node["right"], [*path, (j, ">", t)])
    return walk(tree, [])


def rule_mask(x: np.ndarray, rule: list[tuple[int, str, float]]) -> np.ndarray:
    """Which rows meet every condition of a rule."""
    mask = np.ones(len(x), dtype=bool)
    for j, op, t in rule:
        mask &= x[:, j] <= t if op == "<=" else x[:, j] > t
    return mask


def rule_text(rule: list[tuple[int, str, float]]) -> str:
    """A rule in plain language, with repeated limits on one input merged."""
    limits: dict[int, dict[str, float]] = {}
    for j, op, t in rule:
        old = limits.setdefault(j, {})
        old[op] = t if op not in old else (min if op == "<=" else max)(old[op], t)
    parts = []
    for j, lim in limits.items():
        label, unit = INPUT_LABELS[INPUT_NAMES[j]]

        def show(t: float, unit: str = unit) -> str:
            return f"{t:,.0f} {unit}" if abs(t) >= 100 else f"{t:.1f} {unit}" if unit else f"{t:.3f}"
        if len(lim) == 2:
            parts.append(f"{label.lower()} is between {show(lim['>'])} and {show(lim['<='])}")
        elif "<=" in lim:
            parts.append(f"{label.lower()} is at most {show(lim['<='])}")
        else:
            parts.append(f"{label.lower()} is above {show(lim['>'])}")
    return " and ".join(parts)


def score_rules(rules: list, x: np.ndarray, failed: np.ndarray) -> dict:
    """How well a set of rules separates failing from passing cases."""
    failed = failed.astype(bool)
    hits = [rule_mask(x, r) for r in rules]
    caught = np.any(hits, axis=0) if hits else np.zeros(len(x), dtype=bool)
    return {"cases": len(x), "failures": int(failed.sum()),
            "failures_matched": int((caught & failed).sum()),
            "failures_matched_pct": float(100 * (caught & failed).sum() / max(failed.sum(), 1)),
            "cases_matched": int(caught.sum()),
            "failure_rate_when_matched_pct": float(100 * failed[caught].mean()) if caught.any() else 0.0,
            "failure_rate_overall_pct": float(100 * failed.mean()),
            "rules": [{"text": rule_text(r), "cases": int(h.sum()), "failures": int((h & failed).sum())}
                      for r, h in zip(rules, hits, strict=True)]}
