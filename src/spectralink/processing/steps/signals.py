"""Measured signals and the physics that combines them, on Datasets with uncertainties.

The formulas are in core.conventions (one implementation for 1.x and 2.0);
these steps align the scans, mask undefined points, call the formulas and
carry the 1-sigma uncertainty (y_err) and the warnings along.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from spectralink.core import conventions as conv
from spectralink.core.dataset import Axis, Dataset
from spectralink.core.errors import ProcessingError
from spectralink.core.provenance import Provenance
from spectralink.processing.meta import add_warnings, warnings_of
from spectralink.processing.steps.align import align


def lock_in_signal(
    wavelength_nm,
    values_v,
    quadrature_v=None,
    *,
    meta: Mapping[str, Any] | None = None,
    provenance: Provenance | None = None,
) -> Dataset:
    """A lock-in reading (V) on a wavelength axis, with its per-point noise as y_err.

    quadrature_v: the channel without signal (phased Y'); its noise
    (conventions.lock_in_noise) becomes y_err, the same for every point.
    Without it, or with fewer than 3 finite points, y_err is None (with a
    warning in the second case).
    """
    values = np.asarray(values_v, dtype=float)
    y_err, warning = None, None
    if quadrature_v is not None:
        q = np.asarray(quadrature_v, dtype=float)
        if np.count_nonzero(np.isfinite(q)) >= 3:
            y_err = np.full(values.shape, conv.lock_in_noise(q))
        else:
            warning = "Too few points to estimate the lock-in noise; no uncertainty for this scan."
    ds = Dataset(
        x=Axis(wavelength_nm, "wavelength", "nm"),
        y=values,
        y_quantity="lock-in signal",
        y_unit="V",
        y_err=y_err,
        meta=dict(meta or {}),
        provenance=provenance or Provenance.empty(),
    )
    return add_warnings(ds, warning)


def _check_signal(ds: Dataset, role: str) -> None:
    if ds.is_series or ds.y_unit != "V":
        raise ProcessingError(
            f"The {role} must be one lock-in trace in V, got {ds.y_quantity} in {ds.y_unit}."
        )


def _mask_zero_dc(dc: np.ndarray, context: str):
    """DC with zero or non-finite points as NaN, and a warning counting zero/infinite ones."""
    bad = ~np.isfinite(dc) | (dc == 0)
    n_new = int(np.count_nonzero((dc == 0) | np.isinf(dc)))
    warning = None
    if n_new:
        warning = (
            f"DC signal is zero or infinite at {n_new} of {dc.size} points; shown as gaps. {context}".rstrip()
        )
    return np.where(bad, np.nan, dc), warning


def _undefined_absorbance_warning(ratio: np.ndarray, context: str) -> str | None:
    n_bad = int(np.count_nonzero(~(np.isfinite(ratio) & (ratio > 0))))
    if not n_bad:
        return None
    return (
        f"Absorbance undefined at {n_bad} of {ratio.size} points (I/I0 <= 0 or not finite); "
        f"shown as gaps. {context}".rstrip()
    )


def _result(
    base: Dataset,
    others: tuple[Dataset, ...],
    step: str,
    y,
    y_err,
    quantity: str,
    unit: str,
    warnings: tuple,
    options: Mapping[str, Any] | None = None,
) -> Dataset:
    ds = Dataset(
        x=base.x,
        y=y,
        y_quantity=quantity,
        y_unit=unit,
        y_err=y_err,
        meta={**base.meta, "warnings": warnings_of(base, *others)},
        provenance=base.provenance.merged(*(o.provenance for o in others)).with_step(step, options or {}),
    )
    return add_warnings(ds, *warnings)


def absorbance(sample: Dataset, blank: Dataset, context: str = "") -> Dataset:
    """A = -log10(V_sample / V_blank) in OD on the sample's wavelengths, with sigma.

    The blank is interpolated onto the sample wavelengths (gaps outside it).
    Signals are used as measured: a ratio <= 0 is a gap.
    """
    _check_signal(sample, "sample")
    _check_signal(blank, "blank")
    i0 = align(blank, sample.x, "blank (I0)", context)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = sample.y / i0.y
    a = conv.absorbance_from_ratio(ratio)
    err = None
    if sample.y_err is not None and i0.y_err is not None:
        err = conv.absorbance_sigma(sample.y, i0.y, sample.y_err, i0.y_err)
    return _result(
        sample,
        (i0,),
        "absorbance",
        a,
        err,
        "absorbance",
        "OD",
        (_undefined_absorbance_warning(ratio, context),),
    )


def electroabsorption(
    ac: Dataset, dc: Dataset, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP, context: str = ""
) -> Dataset:
    """EA (mOD) from the phased AC X and the DC transmission, on the AC wavelengths, with sigma."""
    _check_signal(ac, "AC signal")
    _check_signal(dc, "DC (transmission) signal")
    t_on = align(dc, ac.x, "DC (transmission)", context)
    t, warning = _mask_zero_dc(t_on.y, context)
    ea = conv.electroabsorption(ac.y, t, setup)
    err = None
    if ac.y_err is not None and t_on.y_err is not None:
        err = conv.electroabsorption_sigma(ac.y, t, ac.y_err, t_on.y_err, setup)
    return _result(ac, (t_on,), "electroabsorption", ea, err, "electroabsorption", "mOD", (warning,))


def circular_dichroism(
    ac: Dataset, dc: Dataset, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP, context: str = ""
) -> Dataset:
    """CD (mdeg) from the phased PEM-frequency X and the Trans DC, on the AC wavelengths, with sigma.

    Where the DC is zero both the value and its sigma are gaps (1.x gave the
    sigma as inf there).
    """
    _check_signal(ac, "CD (AC) signal")
    _check_signal(dc, "Trans (DC) signal")
    v_on = align(dc, ac.x, "Trans (DC)", context)
    v, warning = _mask_zero_dc(v_on.y, context)
    theta = conv.circular_dichroism(ac.y, v, setup)
    err = None
    if ac.y_err is not None and v_on.y_err is not None:
        err = conv.circular_dichroism_sigma(ac.y, v, ac.y_err, v_on.y_err, setup)
    return _result(ac, (v_on,), "circular_dichroism", theta, err, "circular dichroism", "mdeg", (warning,))


def dissymmetry_factor(
    cd: Dataset,
    trans: Dataset,
    blank: Dataset,
    setup: conv.MeasurementSetup = conv.DEFAULT_SETUP,
    context: str = "",
) -> Dataset:
    """g = θ / (K A) from CD (mdeg) and A = -log10(V_trans / V_blank), on the CD wavelengths, with sigma.

    A is a gap where it is undefined or ≤ the setup's A_min (g would diverge).
    """
    if cd.y_unit != "mdeg" or cd.is_series:
        raise ProcessingError(f"gCD needs one CD trace in mdeg, got {cd.y_quantity} in {cd.y_unit}.")
    _check_signal(trans, "Trans (DC) signal")
    _check_signal(blank, "blank signal")
    v_t = align(trans, cd.x, "Trans (DC)", context)
    v_b = align(blank, cd.x, "blank", context)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = v_t.y / v_b.y
    a = conv.absorbance_from_ratio(ratio)
    g = conv.dissymmetry_factor(cd.y, a, setup)
    err = None
    if cd.y_err is not None and v_t.y_err is not None and v_b.y_err is not None:
        a_err = conv.absorbance_sigma(v_t.y, v_b.y, v_t.y_err, v_b.y_err)
        err = conv.dissymmetry_factor_sigma(cd.y, cd.y_err, a, a_err, setup)
    return _result(
        cd,
        (v_t, v_b),
        "dissymmetry_factor",
        g,
        err,
        "dissymmetry factor",
        "1",
        (_undefined_absorbance_warning(ratio, context),),
    )
