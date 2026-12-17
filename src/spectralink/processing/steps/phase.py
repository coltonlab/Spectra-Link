"""Lock-in phasing: rotate (X, Y) so the signal is in X' and Y' holds only noise.

Rotating by an angle a gives
    X' = X cos a - Y sin a,    Y' = X sin a + Y cos a.
Two ways to choose a:

- **Per file** (``grid_phase_angle``): the 1.x search, kept exactly so 2.0
  reproduces 1.x results. Near ±90 deg its refinement can step past the edge
  of its grid and return the angle 180 deg away (e.g. -92 instead of +88 deg),
  which flips the sign of X'. ``phase_edge_warning`` flags such angles.
- **Per series** (``series_phase_angle``): one closed-form angle for several
  scans of the same setup, in (-90, 90] deg.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from spectralink.core.errors import ProcessingError

#: Per-file angles at or beyond this (deg) get a warning (see the module docstring).
PHASE_EDGE_WARNING_DEG = 80.0


def rotate_lock_in(x, y, angle_rad: float):
    """(X', Y') = (X cos a - Y sin a, X sin a + Y cos a), the rotation phase_data applies."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    return x * c - y * s, x * s + y * c


def grid_phase_angle(x, y) -> float:
    """The 1.x per-file phase angle (rad): the grid search of phase_data.

    Four passes of 10 angles each, around the best angle so far, with the
    half-width shrinking 10x per pass (1.575 rad first); the angle with the
    smallest std(Y') (population std, NaN ignored, as pandas computes it) wins.
    Kept as 1.x has it, including its behaviour near ±90 deg (module docstring).
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    min_y = float("inf")
    min_angle = 0.0
    half_width = 3.15 / 2
    for _ in range(4):
        for angle in np.linspace(min_angle - half_width, min_angle + half_width, 10):
            spread = np.nanstd(x * np.sin(angle) + y * np.cos(angle))
            if spread < min_y:
                min_y = spread
                min_angle = angle
        half_width = half_width / 10
    return float(min_angle)


def series_phase_angle(xs, ys) -> float:
    """One lock-in phase angle (rad) for several scans of the same setup.

    Rotating (X, Y) by a gives, as in phase_data,
        X' = X cos a - Y sin a,    Y' = X sin a + Y cos a.
    The angle minimises the summed variance of Y' over all scans, with each
    scan's own mean removed (offsets can differ from file to file):
        F(a) = Sxx sin^2 a + Syy cos^2 a + 2 Sxy sin a cos a
             = (Sxx + Syy)/2 + (Syy - Sxx)/2 cos 2a + Sxy sin 2a,
    where Sxx = sum (X - <X>)^2, Syy = sum (Y - <Y>)^2, Sxy = sum (X - <X>)(Y - <Y>),
    summed over every point of every scan. F is smallest where the vector
    (cos 2a, sin 2a) points opposite to ((Syy - Sxx)/2, Sxy):
        a = 1/2 atan2(-2 Sxy, Sxx - Syy),   a in (-90 deg, 90 deg].
    For one scan this is the angle phase_data finds (its grid search is good
    to about 0.02 deg), except near +-90 deg: phase_data's refinement can step
    past the edge of its grid and return the equivalent angle 180 deg away
    (e.g. -92 instead of +88 deg), which flips the sign of X'. Scans with
    large signals dominate the sums, so they set the angle; low-signal scans
    no longer pick their own noise-driven angle.

    xs, ys: sequences of 1-D arrays (V), one pair per scan; non-finite points
    are ignored. Raises ProcessingError (a ValueError) if there is no signal
    to phase (Sxx = Syy and Sxy = 0).
    """
    sxx = syy = sxy = 0.0
    for x, y in zip(xs, ys, strict=True):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        good = np.isfinite(x) & np.isfinite(y)
        if np.count_nonzero(good) < 2:
            continue
        dx = x[good] - x[good].mean()
        dy = y[good] - y[good].mean()
        sxx += float(dx @ dx)
        syy += float(dy @ dy)
        sxy += float(dx @ dy)
    if np.hypot(sxx - syy, 2.0 * sxy) == 0.0:
        raise ProcessingError("series_phase_angle: the scans have no signal to set a phase from.")
    angle = 0.5 * float(np.arctan2(-2.0 * sxy, sxx - syy))
    return angle + np.pi if angle <= -np.pi / 2 else angle  # (-90, 90] deg


@dataclass(frozen=True, eq=False)
class Phased:
    """Lock-in X and Y rotated by one angle: X' carries the signal, Y' the noise (V)."""

    angle_rad: float
    x: np.ndarray
    y: np.ndarray

    def __post_init__(self):
        for name in ("x", "y"):
            arr = np.array(getattr(self, name), dtype=float, copy=True)
            arr.setflags(write=False)
            object.__setattr__(self, name, arr)

    @property
    def angle_deg(self) -> float:
        return float(np.degrees(self.angle_rad))


def phase_one(x, y, angle_rad: float | None = None) -> Phased:
    """Phase one scan: by ``angle_rad``, or by the 1.x per-file search when None."""
    angle = grid_phase_angle(x, y) if angle_rad is None else float(angle_rad)
    xr, yr = rotate_lock_in(x, y, angle)
    return Phased(angle, xr, yr)


def phase_together(xs: Sequence, ys: Sequence) -> tuple[Phased, ...]:
    """Phase several scans with one angle (series_phase_angle); one Phased per scan."""
    angle = series_phase_angle(xs, ys)
    return tuple(Phased(angle, *rotate_lock_in(x, y, angle)) for x, y in zip(xs, ys, strict=True))


def phase_edge_warning(angles_deg: Mapping[str, float | None]) -> str | None:
    """A warning naming per-file angles at or beyond ±80 deg (label -> angle), or None."""
    near = {k: a for k, a in angles_deg.items() if a is not None and abs(a) >= PHASE_EDGE_WARNING_DEG}
    if not near:
        return None
    listed = ", ".join(f"{k}: {a:.1f} deg" for k, a in near.items())
    return (
        f"Phase angle near ±90 deg ({listed}); phasing each file on its own can flip the sign "
        "of such a scan. Phase Mode 'Per series' uses one angle."
    )
