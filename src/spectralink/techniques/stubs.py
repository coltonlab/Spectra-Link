"""Techniques that exist in the experiment table but cannot be processed by 2.0 yet.

They are registered so their names resolve, and they say why they cannot be
processed instead of falling back to another technique.
"""

from __future__ import annotations

from spectralink.core import conventions as conv
from spectralink.core.errors import ProcessingError
from spectralink.techniques.base import Technique, TechniqueResult
from spectralink.techniques.registry import register_technique


@register_technique
class Photoluminescence(Technique):
    id = "photoluminescence"
    name = "Photoluminescence (PL)"
    aliases = ("Photoluminescence", "PL")
    y_quantity, y_unit = "photoluminescence", "V"

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        raise ProcessingError("Photoluminescence (PL) is not supported yet: Spectra-Link cannot process it.")


@register_technique
class ImpedanceCalibration(Technique):
    id = "impedance_calibration"
    name = "Impedance Calibration"
    y_quantity, y_unit = "impedance", "Ohm"

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        raise ProcessingError(
            "Impedance Calibration is on hold and is processed by the 1.x app only (py main.py)."
        )
