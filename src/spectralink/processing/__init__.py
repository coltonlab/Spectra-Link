"""Processing: pure steps from raw signals to physical quantities and display traces.

Every step takes and returns immutable Datasets, records itself in the
provenance and carries the 1-sigma uncertainty (y_err). Imports only
spectralink.core (no io, no Qt, no plotting).
"""

from spectralink.processing import steps as _steps  # noqa: F401  (registers the steps)
from spectralink.processing.meta import add_warnings, warnings_of
from spectralink.processing.pipeline import STEPS, Pipeline, StepSpec, register_step

__all__ = ["STEPS", "Pipeline", "StepSpec", "add_warnings", "register_step", "warnings_of"]
