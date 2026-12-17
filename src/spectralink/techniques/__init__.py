"""Techniques: from an experiment's files and settings to traces with uncertainties.

``get_technique(name)`` looks a technique up by id or 1.x name; its
``traces()`` gives the physical quantity per trace and ``display()`` applies
the display steps. Imports io, processing and core; no Qt, no plotting.
"""

from spectralink.techniques import builtin as _builtin  # noqa: F401  (registers the techniques)
from spectralink.techniques.base import PHASE_MODES, ExperimentInput, Technique, TechniqueResult
from spectralink.techniques.registry import TECHNIQUES, get_technique, register_technique, v1_names

__all__ = [
    "PHASE_MODES",
    "TECHNIQUES",
    "ExperimentInput",
    "Technique",
    "TechniqueResult",
    "get_technique",
    "register_technique",
    "v1_names",
]
