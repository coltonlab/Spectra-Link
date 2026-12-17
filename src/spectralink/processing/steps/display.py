"""Display steps: smooth, crop, flip, normalise, scale, offset, to_energy.

Each takes one trace (a 1-D Dataset) and returns a new one with the step
recorded in its provenance and the uncertainty carried along. They behave as
the 1.x ``_process_trace`` methods, which applied them in this order:
smooth, crop, flip, normalise, scale, offset, to_energy.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import savgol_coeffs, savgol_filter

from spectralink.core.dataset import Dataset
from spectralink.core.errors import ProcessingError
from spectralink.core.units import convert
from spectralink.processing.meta import add_warnings
from spectralink.processing.pipeline import register_step


def _one_trace(ds: Dataset, step: str) -> None:
    if ds.is_series:
        raise ProcessingError(f"{step} works on one trace; select() a row of a series first.")


def savgol_sigma(sigma, window: int, poly: int) -> np.ndarray:
    """1-sigma error of savgol_filter(y, window, poly) (mode 'interp') for independent point errors.

    The filter is linear, y_s = M y, so sigma_s[i]^2 = sum_j M[i,j]^2 sigma[j]^2.
    Inside, M's rows are the Savitzky-Golay coefficients; in the first and last
    window//2 points, mode 'interp' evaluates a least-squares polynomial fit to
    the first (last) ``window`` points, whose rows are those of the fit's hat
    matrix V (V^T V)^-1 V^T. The smoothed points are correlated with their
    neighbours; this gives each point's own error only.
    """
    var = np.asarray(sigma, dtype=float) ** 2
    n = var.size
    half = window // 2
    out = np.full(n, np.nan)
    coeffs = savgol_coeffs(window, poly)
    out[half : n - half] = np.convolve(var, coeffs[::-1] ** 2, mode="valid")
    t = np.arange(window, dtype=float)
    vander = np.vander(t, poly + 1)
    hat = vander @ np.linalg.pinv(vander)
    out[:half] = (hat[:half] ** 2) @ var[:window]
    out[n - half :] = (hat[window - half :] ** 2) @ var[n - window :]
    return np.sqrt(out)


@register_step("smooth")
def smooth(ds: Dataset, window: int = 11, poly: int = 3) -> Dataset:
    """Savitzky-Golay smoothing of the whole trace (before cropping, to avoid edge effects).

    As in 1.x: a polynomial order >= the window becomes window - 1, and a trace
    no longer than the window is left as it is (with a warning).
    """
    _one_trace(ds, "smooth")
    window, poly = int(window), int(poly)
    if window < 1 or poly < 0:
        raise ProcessingError(f"smooth: window {window} and polynomial order {poly} must be positive.")
    if poly >= window:
        poly = window - 1
    if len(ds) <= window:
        return add_warnings(ds, f"Not smoothed: the trace has {len(ds)} points, the window is {window}.")
    y = savgol_filter(ds.y, window_length=window, polyorder=poly)
    err = None
    if ds.y_err is not None:
        err = np.where(np.isfinite(y), savgol_sigma(ds.y_err, window, poly), np.nan)
    return ds.derive("smooth", {"window": window, "poly": poly}, y=y, y_err=err)


@register_step("crop")
def crop(ds: Dataset, min_nm: float = 0.0, max_nm: float = 10000.0) -> Dataset:
    """Keep the points with min_nm <= wavelength <= max_nm (works on an eV axis too)."""
    _one_trace(ds, "crop")
    if min_nm > max_nm:
        raise ProcessingError(f"crop: min {min_nm} nm is above max {max_nm} nm.")
    x_nm = ds.x.values if ds.x.unit == "nm" else convert(ds.x.values, ds.x.unit, "nm")
    keep = (x_nm >= min_nm) & (x_nm <= max_nm)
    x = type(ds.x)(ds.x.values[keep], ds.x.quantity, ds.x.unit)
    out = ds.derive(
        "crop",
        {"min_nm": float(min_nm), "max_nm": float(max_nm)},
        x=x,
        y=ds.y[keep],
        y_err=None if ds.y_err is None else ds.y_err[keep],
    )
    if not keep.any():
        return add_warnings(out, f"No points between {min_nm:g} and {max_nm:g} nm.")
    return out


@register_step("flip")
def flip(ds: Dataset) -> Dataset:
    """y -> -y (the sign of a lock-in signal; sigma unchanged)."""
    _one_trace(ds, "flip")
    return ds.derive("flip", {}, y=-ds.y)


@register_step("normalise", aliases=("normalize",))
def normalise(ds: Dataset) -> Dataset:
    """Divide by the largest |y| (NaN ignored); the result has unit "1".

    sigma is divided by the same number (the peak is treated as exact).
    A trace with no non-zero value is left as it is, with a warning.
    """
    _one_trace(ds, "normalise")
    finite = np.abs(ds.y[np.isfinite(ds.y)])
    peak = float(finite.max()) if finite.size else 0.0
    if not peak > 0:
        return add_warnings(ds, "Not normalised: the trace has no non-zero value.")
    return ds.derive(
        "normalise",
        {"peak": peak},
        y=ds.y / peak,
        y_err=None if ds.y_err is None else ds.y_err / peak,
        y_quantity=f"normalised {ds.y_quantity}",
        y_unit="1",
    )


@register_step("scale")
def scale(ds: Dataset, factor: float = 1.0) -> Dataset:
    """y -> factor·y, sigma -> |factor|·sigma (the unit is kept)."""
    _one_trace(ds, "scale")
    factor = float(factor)
    return ds.derive(
        "scale",
        {"factor": factor},
        y=ds.y * factor,
        y_err=None if ds.y_err is None else ds.y_err * abs(factor),
    )


@register_step("offset")
def offset(ds: Dataset, amount: float = 0.0) -> Dataset:
    """y -> y + amount (to separate traces; sigma unchanged)."""
    _one_trace(ds, "offset")
    return ds.derive("offset", {"amount": float(amount)}, y=ds.y + float(amount))


@register_step("to_energy")
def to_energy(ds: Dataset) -> Dataset:
    """x in nm -> photon energy in eV (E = hc/λ); point order is kept."""
    _one_trace(ds, "to_energy")
    return ds.to("eV")
