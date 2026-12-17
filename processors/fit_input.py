"""The data a fit sees.

The plot shows a trace after the display options in ``analysis_settings``
(smoothing, normalising to the peak, a scaling factor, a vertical offset
between traces, flipping the sign). Those change the numbers, so a fit run on
the plotted trace returns amplitudes, widths and uncertainties of a smoothed,
rescaled curve instead of the measured quantity.

``fit_input`` returns the physics quantity itself (absorbance in OD, EA in
mOD, CD in mdeg, as the processor computed it) with only the wavelength window
applied, and x in eV, the unit every fit dashboard works in.

The sign convention of the physics quantity is set by ``s_EA`` and ``s_CD`` in
``MeasurementSetup`` (``processors/public/colton_math_functions.py``). The
``flip_sign`` setting is a plot option and does not reach a fit.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from utils.constants import nm_to_ev

#: Display options that change the plotted values; ``fit_input`` ignores them.
DISPLAY_ONLY_SETTINGS = (
    "smooth_data",
    "smooth_window",
    "smooth_poly",
    "normalize_to_peak",
    "scaling_factor",
    "offset_traces",
    "flip_sign",
    "convert_to_ev",
)


def fit_input(
    wavelengths_nm,
    values,
    settings: Mapping | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Unprocessed trace for fitting: wavelength window applied, x in eV.

    Parameters
    ----------
    wavelengths_nm:
        Wavelengths of the trace, in nm.
    values:
        The physics quantity at those wavelengths, in the processor's unit
        (OD, mOD or mdeg); not smoothed, scaled or offset.
    settings:
        The experiment's ``analysis_settings``. Only ``min_wavelength`` and
        ``max_wavelength`` (nm, inclusive; defaults 0 and 10000) are used.

    Returns
    -------
    (energy_eV, values):
        Photon energy E = hc/λ in eV (hc from ``utils.constants.HC_EV_NM``) and the values,
        in the original point order. Points whose wavelength or value is not
        finite (for example outside the overlap of the AC, DC and blank scans)
        are dropped, because a fit cannot use them.

    Raises
    ------
    ValueError
        If the two arrays differ in length, or the window has min > max.
    """
    settings = settings or {}
    x = np.asarray(wavelengths_nm, dtype=float).ravel()
    y = np.asarray(values, dtype=float).ravel()
    if x.shape != y.shape:
        raise ValueError(
            f"fit_input: {x.size} wavelengths but {y.size} values; the trace is malformed."
        )

    w_min = float(settings.get("min_wavelength", 0.0))
    w_max = float(settings.get("max_wavelength", 10000.0))
    if w_min > w_max:
        raise ValueError(
            f"fit_input: wavelength window is empty (min {w_min} nm > max {w_max} nm)."
        )

    keep = (x >= w_min) & (x <= w_max) & (x > 0) & np.isfinite(x) & np.isfinite(y)
    return nm_to_ev(x[keep]), y[keep]
