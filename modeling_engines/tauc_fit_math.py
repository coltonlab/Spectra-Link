"""Tauc-plot linear fits with a band-gap uncertainty (no Qt).

A Tauc plot is y = (A·E)^n against photon energy E (eV); over the absorption
edge y ≈ m·E + b, and the band gap is the x-intercept E_g = −b/m.

Uncertainty of the x-intercept (ordinary least squares, n points):
    s² = Σ(yᵢ − m·Eᵢ − b)² / (n − 2)          residual variance
    Sxx = Σ(Eᵢ − Ē)²
    E_g = Ē − ȳ/m, and ȳ and m are uncorrelated, var(ȳ) = s²/n, var(m) = s²/Sxx, so
    σ²(E_g) = (1/m)²·s²/n + (ȳ/m²)²·s²/Sxx = (s/m)² · [1/n + (Ē − E_g)²/Sxx]
(first-order error propagation; ȳ/m = Ē − E_g).
"""
from __future__ import annotations

import math

import numpy as np


DEFAULT_MIN_POINTS = 10


def tauc_fit(energy, tauc_y) -> dict:
    """Straight-line fit of tauc_y against energy (eV) and its x-intercept.

    Returns a dict: eg and eg_err (eV), slope, intercept, r2, n.
    Raises ValueError for fewer than 3 points or a slope ≤ 0 (no absorption edge).
    """
    x = np.asarray(energy, dtype=float)
    y = np.asarray(tauc_y, dtype=float)
    keep = np.isfinite(x) & np.isfinite(y)
    x, y = x[keep], y[keep]
    n = x.size
    if n < 3:
        raise ValueError(f"A Tauc fit needs at least 3 points; the window has {n}.")
    x_mean, y_mean = x.mean(), y.mean()
    sxx = np.sum((x - x_mean) ** 2)
    if sxx == 0:
        raise ValueError("All energies in the fit window are equal.")
    syy = np.sum((y - y_mean) ** 2)
    slope = np.sum((x - x_mean) * (y - y_mean)) / sxx
    if not slope > 0:
        raise ValueError("The fitted slope is ≤ 0, so the window is not on an absorption edge.")
    intercept = y_mean - slope * x_mean
    ssr = float(np.sum((y - slope * x - intercept) ** 2))
    eg = -intercept / slope
    return {
        "eg": float(eg),
        "eg_err": _eg_err(ssr, n, slope, x_mean, eg, sxx),
        "slope": float(slope),
        "intercept": float(intercept),
        "r2": float(1.0 - ssr / syy) if syy > 0 else float("nan"),
        "n": int(n),
    }


def _eg_err(ssr, n, slope, x_mean, eg, sxx):
    if n <= 2:
        return float("nan")
    s2 = max(ssr, 0.0) / (n - 2)
    return float(math.sqrt(s2 / slope ** 2 * (1.0 / n + (x_mean - eg) ** 2 / sxx)))


def find_best_tauc_window(energy, tauc_y, min_points: int = DEFAULT_MIN_POINTS) -> dict:
    """Contiguous window with the smallest band-gap uncertainty σ(E_g).

    Tries every window of at least ``min_points`` consecutive points (energy
    sorted ascending) whose slope is positive, and returns the tauc_fit() of
    the best one plus its bounds: e_min, e_max (eV) and start, stop (indices,
    stop exclusive). Raises ValueError if there are too few points or no
    window has a positive slope.
    """
    x = np.asarray(energy, dtype=float)
    y = np.asarray(tauc_y, dtype=float)
    keep = np.isfinite(x) & np.isfinite(y)
    x, y = x[keep], y[keep]
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    n_total = x.size
    min_points = max(int(min_points), 3)
    if n_total < min_points:
        raise ValueError(f"Auto-fit needs at least {min_points} points; the data has {n_total}.")

    # Centre and scale before the running sums to limit cancellation; E_g shifts
    # with the centre and σ(E_g) is unchanged by either.
    x0 = x.mean()
    y_scale = np.max(np.abs(y)) or 1.0
    u, v = x - x0, y / y_scale
    zero = np.zeros(1)
    cu, cv = np.concatenate([zero, np.cumsum(u)]), np.concatenate([zero, np.cumsum(v)])
    cuu, cuv = np.concatenate([zero, np.cumsum(u * u)]), np.concatenate([zero, np.cumsum(u * v)])
    cvv = np.concatenate([zero, np.cumsum(v * v)])

    best = None   # (sigma, start, stop)
    for start in range(0, n_total - min_points + 1):
        stop = np.arange(start + min_points, n_total + 1)
        n = (stop - start).astype(float)
        su, sv = cu[stop] - cu[start], cv[stop] - cv[start]
        sxx = (cuu[stop] - cuu[start]) - su * su / n
        sxy = (cuv[stop] - cuv[start]) - su * sv / n
        syy = (cvv[stop] - cvv[start]) - sv * sv / n
        with np.errstate(divide="ignore", invalid="ignore"):
            slope = sxy / sxx
            ssr = np.clip(syy - slope * sxy, 0.0, None)
            u_mean, v_mean = su / n, sv / n
            eg = u_mean - v_mean / slope
            sigma = np.sqrt(ssr / (n - 2) / slope ** 2 * (1.0 / n + (u_mean - eg) ** 2 / sxx))
        valid = (sxx > 0) & (slope > 0) & np.isfinite(sigma)
        if not np.any(valid):
            continue
        k = int(np.argmin(np.where(valid, sigma, np.inf)))
        if best is None or sigma[k] < best[0]:
            best = (float(sigma[k]), start, int(stop[k]))

    if best is None:
        raise ValueError("No window has a positive slope, so no absorption edge was found.")
    _, start, stop = best
    result = tauc_fit(x[start:stop], y[start:stop])   # recompute directly, unscaled
    result.update({"e_min": float(x[start]), "e_max": float(x[stop - 1]), "start": start, "stop": stop})
    return result


def format_eg(result: dict) -> str:
    """'E_g: 2.412 ± 0.003 eV'."""
    eg, err = result["eg"], result["eg_err"]
    if not math.isfinite(err) or err == 0:
        return f"E_g: {eg:.3f} eV"
    decimals = max(3, -int(math.floor(math.log10(err))) + 1)
    return f"E_g: {eg:.{decimals}f} ± {err:.{decimals}f} eV"
