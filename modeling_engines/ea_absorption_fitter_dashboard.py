"""Compatibility wrapper for the EA absorption fitter dashboard.

The implementation now lives in the modeling_engines/ea_absorption_fitter package
so the dashboard code is split into smaller, focused modules.
"""

from modeling_engines.ea_absorption_fitter.dashboard import EAAbsorptionFitterDashboard
from modeling_engines.ea_absorption_fitter.math import (
    asymmetric_exciton,
    evaluate_total_model,
    linear_bg,
    normalize_section_counts,
    sigmoid_step,
)

__all__ = [
    "EAAbsorptionFitterDashboard",
    "asymmetric_exciton",
    "evaluate_total_model",
    "linear_bg",
    "normalize_section_counts",
    "sigmoid_step",
]
