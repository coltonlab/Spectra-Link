"""Compatibility wrapper for the absorption fitter dashboard.

The implementation now lives in the modeling_engines/absorption_fitter package
so the dashboard code is split into smaller, focused modules.
"""

from modeling_engines.absorption_fitter.dashboard import AbsorptionFitterDashboard
from modeling_engines.absorption_fitter.math import (
    asymmetric_exciton,
    evaluate_total_model,
    linear_bg,
    sigmoid_step,
)

__all__ = [
    "AbsorptionFitterDashboard",
    "asymmetric_exciton",
    "evaluate_total_model",
    "linear_bg",
    "sigmoid_step",
]

