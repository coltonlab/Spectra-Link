from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit
from scipy.special import erf, voigt_profile


def _gaussian(x, amplitude, center, sigma, baseline):
    z = (x - center) / sigma
    return amplitude * np.exp(-0.5 * z**2) + baseline


def _voigt(x, amplitude, center, sigma, gamma, baseline):
    return amplitude * voigt_profile(x - center, sigma, gamma) + baseline


def _skewed_gaussian(x, amplitude, center, sigma, skew, baseline):
    z = (x - center) / sigma
    skew_factor = 1.0 + erf(skew * z / np.sqrt(2.0))
    return amplitude * np.exp(-0.5 * z**2) * skew_factor + baseline


@dataclass(frozen=True)
class PeakFit:
    model: str
    parameters: np.ndarray
    covariance: np.ndarray | None = None   # from curve_fit; None if not available

    @property
    def stderr(self) -> np.ndarray:
        """1-sigma standard errors of the parameters (NaN where not estimable)."""
        if self.covariance is None:
            return np.full(len(self.parameters), np.nan)
        var = np.diag(np.asarray(self.covariance, dtype=float)).copy()
        var[~np.isfinite(var) | (var < 0)] = np.nan
        return np.sqrt(var)

    def evaluate(self, x):
        x = np.asarray(x, dtype=float)
        if self.model == "voigt":
            return _voigt(x, *self.parameters)
        if self.model == "skewed_gaussian":
            return _skewed_gaussian(x, *self.parameters)
        return _gaussian(x, *self.parameters)

    @property
    def width(self) -> float:
        return float(self.parameters[2])

    @property
    def width_err(self) -> float:
        """Standard error of the width (sigma) parameter, same units as x."""
        return float(self.stderr[2])


def fit_peak_profile(x, y, model="gaussian") -> PeakFit | None:
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    finite = np.isfinite(x) & np.isfinite(y)
    x = x[finite]
    y = y[finite]

    parameter_counts = {"gaussian": 4, "voigt": 5, "skewed_gaussian": 5}
    if model not in parameter_counts:
        raise ValueError(f"Unsupported peak fit model: {model}")
    if len(x) < parameter_counts[model]:
        return None

    x_min, x_max = float(np.min(x)), float(np.max(x))
    x_range = x_max - x_min
    if x_range <= 0:
        return None

    edge_count = max(1, len(y) // 10)
    baseline = float(np.median(np.concatenate((y[:edge_count], y[-edge_count:]))))
    peak_index = int(np.argmax(np.abs(y - baseline)))
    amplitude = float(y[peak_index] - baseline)
    center = float(x[peak_index])
    sigma = max(x_range / 6.0, np.finfo(float).eps)
    min_sigma = max(x_range * 1e-8, np.finfo(float).eps)

    if model == "gaussian":
        profile = _gaussian
        initial = (amplitude, center, sigma, baseline)
        lower = (-np.inf, x_min, min_sigma, -np.inf)
        upper = (np.inf, x_max, np.inf, np.inf)
    elif model == "voigt":
        profile = _voigt
        initial = (
            amplitude / voigt_profile(0.0, sigma, sigma),
            center,
            sigma,
            sigma,
            baseline,
        )
        lower = (-np.inf, x_min, min_sigma, min_sigma, -np.inf)
        upper = (np.inf, x_max, np.inf, np.inf, np.inf)
    else:
        profile = _skewed_gaussian
        initial = (2.0 * amplitude, center, sigma, 0.0, baseline)
        lower = (-np.inf, x_min, min_sigma, -10.0, -np.inf)
        upper = (np.inf, x_max, np.inf, 10.0, np.inf)

    try:
        parameters, covariance = curve_fit(
            profile,
            x,
            y,
            p0=initial,
            bounds=(lower, upper),
            maxfev=10000,
        )
    except RuntimeError:
        return None

    if not np.all(np.isfinite(parameters)):
        return None
    return PeakFit(model, parameters, covariance)
