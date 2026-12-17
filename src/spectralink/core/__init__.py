"""Dataset, units, constants and physics conventions. Imports nothing from
spectralink above it, and neither Qt nor matplotlib.
"""

from spectralink.core.dataset import Axis, Dataset, stack
from spectralink.core.errors import (
    FitError,
    ProcessingError,
    ReaderError,
    SchemaError,
    SpectraLinkError,
    UnitError,
    UnknownKeyError,
)
from spectralink.core.provenance import InputRef, Provenance, StepRecord
from spectralink.core.registry import Registry

__all__ = [
    "Axis",
    "Dataset",
    "FitError",
    "InputRef",
    "ProcessingError",
    "Provenance",
    "ReaderError",
    "Registry",
    "SchemaError",
    "SpectraLinkError",
    "StepRecord",
    "UnitError",
    "UnknownKeyError",
    "stack",
]
