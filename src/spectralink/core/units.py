"""Units: one conversion table, so a conversion happens in exactly one place.

Units are short strings. Each belongs to one quantity; values convert only
between units of the same quantity. nm and eV use hc = 1239.84193 eV nm
(``core.constants.HC_EV_NM``); E = hc / λ is its own inverse, so nm -> eV and
eV -> nm are the same function. The order of points is kept (converting a
wavelength axis that increases gives an energy axis that decreases).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from spectralink.core.constants import HC_EV_NM, MILLI
from spectralink.core.errors import UnitError

#: unit -> quantity it measures.
UNITS: dict[str, str] = {
    "nm": "photon",
    "eV": "photon",
    "OD": "absorbance",
    "mOD": "absorbance",
    "mdeg": "ellipticity",
    "1": "dimensionless",
    "V": "voltage",
    "Hz": "frequency",
    "K": "temperature",
    "s": "time",
    "Ohm": "impedance",
}

#: Axis quantity names for the photon units.
PHOTON_QUANTITY = {"nm": "wavelength", "eV": "energy"}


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


_CONVERSIONS: dict[tuple[str, str], Callable] = {
    ("nm", "eV"): nm_to_ev,
    ("eV", "nm"): ev_to_nm,
    ("OD", "mOD"): lambda v: np.asarray(v, dtype=float) * MILLI,
    ("mOD", "OD"): lambda v: np.asarray(v, dtype=float) / MILLI,
}


def check_unit(unit: str) -> str:
    """Return the unit if it is known; raise UnitError listing the known units."""
    if unit not in UNITS:
        raise UnitError(f"Unknown unit {unit!r}; known units: {', '.join(sorted(UNITS))}.")
    return unit


def convert(values, from_unit: str, to_unit: str) -> np.ndarray:
    """Convert values between two units of the same quantity.

    Raises UnitError for an unknown unit or a pair with no conversion (for
    example nm to OD).
    """
    check_unit(from_unit)
    check_unit(to_unit)
    if from_unit == to_unit:
        return np.asarray(values, dtype=float)
    func = _CONVERSIONS.get((from_unit, to_unit))
    if func is None:
        raise UnitError(
            f"No conversion from {from_unit} ({UNITS[from_unit]}) to {to_unit} ({UNITS[to_unit]})."
        )
    return np.asarray(func(values), dtype=float)
