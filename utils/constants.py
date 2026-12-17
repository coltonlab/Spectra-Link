"""Physical constants and unit conversions used across Spectra-Link 1.x.

This is the single home for constants in the 1.x code (CLAUDE.md: constants
come from one module). In Spectra-Link 2.0 it becomes ``core/constants.py``.
"""
from __future__ import annotations

import numpy as np

#: Planck constant times speed of light, in eV·nm, so E [eV] = HC_EV_NM / λ [nm].
#: Value prescribed by CLAUDE.md (CODATA 2010). The exact 2019-SI value is
#: 1239.841984 eV·nm; the difference (4e-8 relative) is far below any
#: monochromator calibration error.
HC_EV_NM: float = 1239.84193

#: Ellipticity in millidegrees per unit of circular-dichroism absorbance ΔA (OD):
#: θ [rad] = (ln 10 / 4)·ΔA for small ΔA, so θ [mdeg] = 1000·(180/π)·(ln 10 / 4)·ΔA
#: = 32982.1·ΔA. Used by CD and gCD (docs/PHYSICS_CONVENTIONS_DRAFT.md, section 3).
ELLIPTICITY_MDEG_PER_OD: float = float(1000.0 * (180.0 / np.pi) * (np.log(10.0) / 4.0))


def nm_to_ev(wavelength_nm):
    """Photon energy in eV for a wavelength in nm: E = hc / λ.

    Accepts a scalar or array. Non-positive or non-finite wavelengths give NaN
    (no photon energy is defined for them). A scalar input returns a float.
    """
    x = np.asarray(wavelength_nm, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(x > 0, HC_EV_NM / x, np.nan)
    return float(out) if out.ndim == 0 else out


def ev_to_nm(energy_ev):
    """Wavelength in nm for a photon energy in eV: λ = hc / E.

    Accepts a scalar or array. Non-positive or non-finite energies give NaN.
    A scalar input returns a float.
    """
    # The conversion is its own inverse: λ = hc / E and E = hc / λ.
    return nm_to_ev(energy_ev)
