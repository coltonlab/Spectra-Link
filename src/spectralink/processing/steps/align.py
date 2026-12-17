"""Put one scan on another scan's wavelengths (linear interpolation, in nm)."""

from __future__ import annotations

import numpy as np

from spectralink.core.dataset import Axis, Dataset
from spectralink.core.errors import ProcessingError
from spectralink.processing.meta import add_warnings

#: Target points this close (nm) outside the source scan still interpolate.
EDGE_TOLERANCE_NM = 5e-4


def interp_onto(x_target, x_source, y_source, what: str = "source", context: str = ""):
    """Linear interpolation of a scan onto other wavelengths (nm).

    The source is sorted by wavelength (np.interp needs increasing x) and its
    non-finite points are dropped. Target points outside the source's range
    (beyond EDGE_TOLERANCE_NM) are NaN instead of repeating the end value.
    Returns (values, warning or None). Raises ProcessingError if the arrays
    differ in length, the source has no finite point, or no target point lies
    inside it. (BaseProcessor.interp_scan in 1.x.)
    """
    x_t = np.asarray(x_target, dtype=float)
    x_s = np.asarray(x_source, dtype=float).ravel()
    y_s = np.asarray(y_source, dtype=float).ravel()
    if x_s.shape != y_s.shape:
        raise ProcessingError(
            f"{what} scan has {x_s.size} wavelengths but {y_s.size} values. {context}".rstrip()
        )
    good = np.isfinite(x_s) & np.isfinite(y_s)
    x_s, y_s = x_s[good], y_s[good]
    if x_s.size == 0:
        raise ProcessingError(f"{what} scan has no finite points to interpolate. {context}".rstrip())
    order = np.argsort(x_s, kind="stable")
    x_s, y_s = x_s[order], y_s[order]

    lo, hi = x_s[0], x_s[-1]
    inside = (x_t >= lo - EDGE_TOLERANCE_NM) & (x_t <= hi + EDGE_TOLERANCE_NM)
    if not np.any(inside):
        raise ProcessingError(
            f"{what} scan ({lo:g}-{hi:g} nm) does not overlap the wavelengths it is needed at "
            f"({np.nanmin(x_t):g}-{np.nanmax(x_t):g} nm). {context}".rstrip()
        )
    out = np.where(inside, np.interp(x_t, x_s, y_s), np.nan)
    n_out = int(np.count_nonzero(~inside & np.isfinite(x_t)))
    warning = None
    if n_out:
        warning = (
            f"{n_out} of {x_t.size} points lie outside the {what} scan ({lo:g}-{hi:g} nm) "
            f"and are shown as gaps. {context}".rstrip()
        )
    return out, warning


def align(source: Dataset, target: Axis, what: str = "source", context: str = "") -> Dataset:
    """``source`` interpolated onto the ``target`` axis (both in nm), y_err too.

    The uncertainty is interpolated like the values (exact for a constant
    per-scan noise, which is what the readers give).
    """
    if source.is_series:
        raise ProcessingError("align() works on one trace; select() a row of a series first.")
    if source.x.unit != "nm" or target.unit != "nm":
        raise ProcessingError(f"align() needs wavelength axes in nm, got {source.x.unit} and {target.unit}.")
    y, warning = interp_onto(target.values, source.x.values, source.y, what, context)
    y_err = None
    if source.y_err is not None:
        y_err, _ = interp_onto(target.values, source.x.values, source.y_err, what, context)
    out = source.derive("align", {"onto": what}, x=target, y=y, y_err=y_err)
    return add_warnings(out, warning)
