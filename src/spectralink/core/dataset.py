"""Dataset: data with its units, uncertainty, metadata and provenance.

Every reader returns, every step consumes and every plot draws a ``Dataset``.
It is immutable: arrays are read-only copies, and a step returns a new
``Dataset`` with its own record appended to the provenance, so nothing is
changed in place.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

import numpy as np

from spectralink.core.errors import ProcessingError
from spectralink.core.provenance import Provenance
from spectralink.core.units import PHOTON_QUANTITY, check_unit, convert


def _readonly(values, ndim: tuple[int, ...], what: str) -> np.ndarray:
    arr = np.array(values, dtype=float, copy=True)
    if arr.ndim not in ndim:
        dims = " or ".join(map(str, ndim))
        raise ValueError(f"{what} must have {dims} dimension(s), got shape {arr.shape}.")
    arr.setflags(write=False)
    return arr


@dataclass(frozen=True, eq=False)
class Axis:
    """A 1-D axis: values with a quantity name and a unit.

    quantity: "wavelength", "energy", "voltage", "temperature", ...
    unit: a unit known to core.units ("nm", "eV", "V", "K", ...).
    """

    values: np.ndarray
    quantity: str
    unit: str

    def __post_init__(self):
        object.__setattr__(self, "values", _readonly(self.values, (1,), "Axis values"))
        check_unit(self.unit)

    def __len__(self) -> int:
        return self.values.size

    def to(self, unit: str) -> Axis:
        """The same axis in another unit (nm <-> eV); point order is kept."""
        if unit == self.unit:
            return self
        quantity = PHOTON_QUANTITY.get(unit, self.quantity)
        return Axis(convert(self.values, self.unit, unit), quantity, unit)


@dataclass(frozen=True, eq=False)
class Dataset:
    """Data, units, uncertainty, metadata and provenance.

    y is 1-D (one trace on x) or 2-D (n_series, n_x) for a series, with
    ``series`` giving the voltage or temperature of each row. ``y_err`` is the
    1-sigma uncertainty, the same shape as y, or None when not known.
    """

    x: Axis
    y: np.ndarray
    y_quantity: str
    y_unit: str
    series: Axis | None = None
    y_err: np.ndarray | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)
    provenance: Provenance = field(default_factory=Provenance.empty)

    def __post_init__(self):
        y = _readonly(self.y, (1, 2), "Dataset.y")
        object.__setattr__(self, "y", y)
        check_unit(self.y_unit)
        if y.shape[-1] != len(self.x):
            raise ValueError(f"Dataset.y has {y.shape[-1]} points per trace but x has {len(self.x)}.")
        if y.ndim == 2:
            if self.series is None or len(self.series) != y.shape[0]:
                raise ValueError(
                    f"A series Dataset with {y.shape[0]} rows needs a series axis of that length."
                )
        elif self.series is not None:
            raise ValueError("A 1-D Dataset cannot have a series axis.")
        if self.y_err is not None:
            err = _readonly(self.y_err, (1, 2), "Dataset.y_err")
            if err.shape != y.shape:
                raise ValueError(f"Dataset.y_err has shape {err.shape}, y has {y.shape}.")
            object.__setattr__(self, "y_err", err)
        object.__setattr__(self, "meta", MappingProxyType(dict(self.meta)))

    # ------------------------------------------------------------------ views
    @property
    def is_series(self) -> bool:
        return self.y.ndim == 2

    def __len__(self) -> int:
        return len(self.x)

    # ------------------------------------------------------------- new copies
    def derive(self, step: str, options: Mapping[str, Any] | None = None, **changes) -> Dataset:
        """A new Dataset with ``changes`` applied and the step recorded in the provenance."""
        return replace(self, provenance=self.provenance.with_step(step, options), **changes)

    def to(self, unit: str) -> Dataset:
        """The same data with the x axis in another unit (e.g. nm -> eV)."""
        if unit == self.x.unit:
            return self
        return self.derive("to_unit", {"unit": unit}, x=self.x.to(unit))

    def select(self, series_value: float) -> Dataset:
        """One row of a series as a 1-D Dataset (meta gains 'series_value')."""
        if not self.is_series:
            raise ProcessingError("select() needs a series Dataset.")
        hits = np.flatnonzero(np.isclose(self.series.values, series_value, rtol=1e-12, atol=0))
        if hits.size != 1:
            raise ProcessingError(
                f"Series value {series_value!r} {self.series.unit} not found once in "
                f"{list(self.series.values)}."
            )
        i = int(hits[0])
        meta = {
            **self.meta,
            "series_value": float(self.series.values[i]),
            "series_quantity": self.series.quantity,
        }
        return self.derive(
            "select", {"series_value": float(series_value)},
            y=self.y[i], series=None, y_err=None if self.y_err is None else self.y_err[i], meta=meta,
        )


def stack(datasets: Sequence[Dataset], series: Axis) -> Dataset:
    """Combine 1-D Datasets on the same x axis into one series Dataset.

    Raises ProcessingError if the x axes, units or quantities differ, or if
    only some traces have an uncertainty.
    """
    if not datasets:
        raise ProcessingError("stack() needs at least one Dataset.")
    first = datasets[0]
    for d in datasets:
        if d.is_series:
            raise ProcessingError("stack() takes 1-D Datasets.")
        if (d.x.unit, d.y_unit, d.y_quantity) != (first.x.unit, first.y_unit, first.y_quantity):
            raise ProcessingError("stack() needs Datasets with the same units and quantity.")
        if d.x.values.shape != first.x.values.shape or not np.array_equal(d.x.values, first.x.values):
            raise ProcessingError("stack() needs Datasets on the same x axis; align them first.")
    has_err = [d.y_err is not None for d in datasets]
    if any(has_err) and not all(has_err):
        raise ProcessingError("stack(): only some traces have an uncertainty.")
    y_err = np.vstack([d.y_err for d in datasets]) if all(has_err) else None
    provenance = first.provenance.merged(*(d.provenance for d in datasets[1:])).with_step(
        "stack", {"series": series.quantity}
    )
    return Dataset(
        x=first.x, y=np.vstack([d.y for d in datasets]), y_quantity=first.y_quantity, y_unit=first.y_unit,
        series=series, y_err=y_err, meta=first.meta, provenance=provenance,
    )
