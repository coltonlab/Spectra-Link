"""Checks on raw columns. Problems become warnings attached to the scan.

A warning does not change the data: the GUI shows it next to the dataset so
the user can decide. Data that cannot be read at all raises ReaderError
instead (no silent fallbacks).
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np


def _longest_true_run(mask: np.ndarray) -> int:
    if not mask.any():
        return 0
    padded = np.concatenate([[0], mask.astype(np.int8), [0]])
    edges = np.flatnonzero(np.diff(padded))
    return int((edges[1::2] - edges[::2]).max())


def check_x(x: np.ndarray, label: str = "x") -> list[str]:
    """Warnings about a scan axis: too few points, gaps, repeats, direction changes."""
    out = []
    n = x.size
    if n < 3:
        out.append(f"{label}: only {n} data row(s).")
    finite = np.isfinite(x)
    if not finite.all():
        out.append(f"{label}: {int((~finite).sum())} of {n} values are not numbers.")
    d = np.diff(x[finite])
    repeats = int((d == 0).sum())
    if repeats:
        out.append(f"{label}: {repeats} value(s) repeat the previous one.")
    signs = np.sign(d[d != 0])
    reversals = int((signs[1:] != signs[:-1]).sum())
    if reversals:
        out.append(f"{label}: changes direction {reversals} time(s); the scan is not one sweep.")
    return out


def check_columns(columns: Mapping[str, np.ndarray], names: Mapping[str, str] | None = None) -> list[str]:
    """Warnings about missing values (NaN) in each column, with the longest run."""
    names = names or {}
    out = []
    for role, values in columns.items():
        missing = ~np.isfinite(values)
        count = int(missing.sum())
        if count:
            label = f"{names.get(role, role)!r} ({role})" if role in names else role
            out.append(
                f"{label}: {count} of {values.size} values missing or not finite "
                f"(longest run {_longest_true_run(missing)})."
            )
    return out


def validate(
    columns: Mapping[str, np.ndarray],
    names: Mapping[str, str] | None = None,
    series_role: str | None = None,
) -> list[str]:
    """All checks. With ``series_role``, the x checks run within each series value."""
    out = check_columns({r: v for r, v in columns.items() if r != "x"}, names)
    x = columns["x"]
    if series_role is None:
        out += check_x(x)
        return out
    series = columns[series_role]
    for value in np.unique(series[np.isfinite(series)]):
        out += check_x(x[series == value], label=f"x at {series_role} = {value:g}")
    return out
