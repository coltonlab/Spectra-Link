"""Fit parameters whose exact value and uncertainty live outside the slider.

The 1.x fitting dashboards show each parameter as an integer ``QSlider`` times
a ``scale``. Storing the value only in the slider rounded every fitted value to
the slider grid and clipped it to the slider range, and the fit covariance was
discarded. Each parameter row is a dict ``{"slider", "scale", "label", "lock"}``;
this module adds ``"value"`` (exact float) and ``"stderr"`` (1-sigma standard
error from the last fit, or None) to that dict and keeps the slider as a view:

* moving the slider sets the value to ``position * scale`` and clears stderr
  (a hand-set value has no fit uncertainty);
* a fitted value is stored exactly; the slider moves to the nearest position,
  and its range grows if the value lies outside it.

It also provides parameter uncertainties from ``curve_fit`` / ``least_squares``
results and a JSON-serialisable record of the last fit.
"""
from __future__ import annotations

import math

import numpy as np


# --------------------------------------------------------------------------
#  Parameter rows
# --------------------------------------------------------------------------
def bind_param_row(d: dict, initial_value: float, name: str = "") -> dict:
    """Give a slider row an exact value. Connect this BEFORE other slider handlers.

    ``name`` is the user-visible label, used in error messages.
    """
    d["value"] = float(initial_value)
    d["stderr"] = None
    d.setdefault("name", name)
    d["slider"].valueChanged.connect(lambda pos, row=d: _on_slider_moved(row, pos))
    _refresh_label(d)
    return d


def _on_slider_moved(d: dict, position: int) -> None:
    d["value"] = position * d["scale"]
    d["stderr"] = None
    _refresh_label(d)


def param_value(d: dict) -> float:
    """Exact value of a parameter row."""
    if "value" in d:
        return d["value"]
    return d["slider"].value() * d["scale"]   # row not bound (should not happen)


def param_stderr(d: dict):
    """Standard error from the last fit, or None."""
    return d.get("stderr")


def set_param_value(d: dict, value: float, stderr=None) -> None:
    """Store ``value`` exactly (and its fit ``stderr``) and move the slider to match.

    The slider range is extended if needed, so a fitted value is never clipped.
    """
    value = float(value)
    d["value"] = value
    d["stderr"] = None if stderr is None or not math.isfinite(float(stderr)) else float(stderr)
    if not math.isfinite(value):
        _refresh_label(d)
        return

    slider = d["slider"]
    position = int(round(value / d["scale"]))
    slider.blockSignals(True)
    if position < slider.minimum():
        slider.setMinimum(position)
    if position > slider.maximum():
        slider.setMaximum(position)
    slider.setValue(position)
    slider.blockSignals(False)
    _refresh_label(d)


def _refresh_label(d: dict) -> None:
    label = d.get("label")
    if label is not None:
        label.setText(format_value(d["value"], d.get("stderr")))


def format_value(value: float, stderr=None, digits: int = 3) -> str:
    """'2.561' or '2.561 ± 0.004'. The error is shown with 2 significant figures."""
    if stderr is None or not math.isfinite(stderr):
        return f"{value:.{digits}f}"
    if stderr == 0:
        return f"{value:.{digits}f} ± 0"
    decimals = max(digits, -int(math.floor(math.log10(abs(stderr)))) + 1)
    return f"{value:.{decimals}f} ± {stderr:.{decimals}f}"


def align_slider_minimum(d: dict, lower_bound: float) -> None:
    """Raise the slider minimum so the slider cannot go below a fit lower bound."""
    if lower_bound is None or not math.isfinite(lower_bound):
        return
    min_position = math.ceil(lower_bound / d["scale"] - 1e-9)
    slider = d["slider"]
    if slider.minimum() < min_position:
        slider.setMinimum(min_position)   # clamps the value; the bound row follows via valueChanged


def check_initial_guess(names, p0, lower, upper) -> None:
    """Raise ValueError naming every parameter whose start value is outside its bounds.

    Replaces scipy's bare "x0 is infeasible".
    """
    bad = [
        f"{name} = {value:.4g} (allowed {lo:.4g} to {hi:.4g})"
        for name, value, lo, hi in zip(names, p0, lower, upper)
        if not (lo <= value <= hi)
    ]
    if bad:
        raise ValueError("Start values outside the fit bounds: " + "; ".join(bad)
                         + ". Move them inside the bounds and fit again.")


# --------------------------------------------------------------------------
#  Uncertainties
# --------------------------------------------------------------------------
def stderr_from_covariance(pcov) -> np.ndarray:
    """sqrt(diag(pcov)); NaN where the variance is not finite or negative."""
    var = np.diag(np.asarray(pcov, dtype=float)).copy()
    var[~np.isfinite(var) | (var < 0)] = np.nan
    return np.sqrt(var)


def covariance_from_least_squares(result) -> np.ndarray:
    """Parameter covariance from a ``scipy.optimize.least_squares`` result.

    Same estimate ``curve_fit`` uses: cov = (JᵀJ)⁻¹ · s², with
    s² = Σ r² / (m − n) the residual variance (m residuals, n parameters).
    The inverse is taken by SVD; a rank-deficient Jacobian (a parameter the
    data cannot determine) or m ≤ n gives an all-inf covariance.
    """
    jac = np.asarray(result.jac, dtype=float)
    m, n = jac.shape
    _, s, vt = np.linalg.svd(jac, full_matrices=False)
    threshold = np.finfo(float).eps * max(jac.shape) * (s[0] if s.size else 0.0)
    keep = s > threshold
    if keep.sum() < n or m <= n:
        return np.full((n, n), np.inf)
    vt = vt[keep]
    cov = (vt.T / s[keep] ** 2) @ vt
    return cov * (np.sum(np.asarray(result.fun, dtype=float) ** 2) / (m - n))


def fit_record(names, values, pcov, residuals, lower=None, upper=None, method: str = "") -> dict:
    """JSON-serialisable summary of a fit, stored with the experiment.

    Keys: names, values, stderr, covariance, n_points, n_params, chi2
    (sum of squared residuals), reduced_chi2, at_bound (names of parameters
    at a bound, whose uncertainty is unreliable), method.
    """
    values = [float(v) for v in values]
    pcov = np.asarray(pcov, dtype=float)
    residuals = np.asarray(residuals, dtype=float)
    stderr = stderr_from_covariance(pcov)
    n_points, n_params = int(residuals.size), len(values)
    chi2 = float(np.sum(residuals ** 2))
    dof = n_points - n_params
    at_bound = []
    if lower is not None and upper is not None:
        for name, v, lo, hi in zip(names, values, lower, upper):
            span = (hi - lo) if math.isfinite(hi - lo) else max(abs(v), 1.0)
            if abs(v - lo) <= 1e-6 * span or abs(hi - v) <= 1e-6 * span:
                at_bound.append(name)

    def clean(x):
        return None if not math.isfinite(x) else float(x)

    return {
        "method": method,
        "names": list(names),
        "values": values,
        "stderr": [clean(e) for e in stderr],
        "covariance": [[clean(c) for c in row] for row in pcov],
        "n_points": n_points,
        "n_params": n_params,
        "chi2": chi2,
        "reduced_chi2": chi2 / dof if dof > 0 else None,
        "at_bound": at_bound,
    }


def describe_fit_quality(record: dict) -> str:
    """One line for the results panel."""
    parts = [f"{record['n_points']} points, {record['n_params']} free parameters"]
    if record.get("reduced_chi2") is not None:
        parts.append(f"reduced χ² = {record['reduced_chi2']:.3g}")
    text = "; ".join(parts) + "."
    if record.get("at_bound"):
        text += f" At a bound (uncertainty unreliable): {', '.join(record['at_bound'])}."
    if any(e is None for e in record["stderr"]):
        text += " Some uncertainties could not be estimated (n/a)."
    return text
