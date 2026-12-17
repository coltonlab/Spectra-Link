"""Physical constants and unit conversions used across Spectra-Link 1.x.

The values and functions live in the 2.0 core (src/spectralink/core/constants.py
and units.py), the single home for constants (CLAUDE.md); this module re-exports
them for the 1.x code.
"""
from __future__ import annotations

import utils.v2_bridge  # noqa: F401  (puts src/ on the path when needed)
from spectralink.core.constants import ELLIPTICITY_MDEG_PER_OD, HC_EV_NM
from spectralink.core.units import ev_to_nm, nm_to_ev

__all__ = ["ELLIPTICITY_MDEG_PER_OD", "HC_EV_NM", "ev_to_nm", "nm_to_ev"]
