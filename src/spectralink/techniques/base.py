"""What every technique shares: the experiment input, results, reading and display.

A technique turns an experiment (its data files and analysis settings) into
traces: 1-D Datasets of a physical quantity on the wavelength axis (nm), each
with its uncertainty, label and warnings. ``display`` then applies the
display steps (smooth, crop, flip, normalise, scale, offset, to_energy) in
the order 1.x used.

Until the project schema (Phase 3 step 5), the input is the 1.x experiment
JSON as it is. Differences from 1.x, all deliberate: a missing or unreadable
file, a missing required file and an unknown setting value raise an error
instead of being skipped or logged; ABS Temp and EA Temp honour the
smooth_window and smooth_poly settings (1.x always used 11 and 3).
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar

from spectralink import io as sio
from spectralink.core import conventions as conv
from spectralink.core.dataset import Dataset
from spectralink.core.errors import ProcessingError
from spectralink.io.base import RawScan
from spectralink.io.profiles import get_profile
from spectralink.processing import Pipeline
from spectralink.processing.steps.phase import Phased, phase_one
from spectralink.processing.steps.signals import lock_in_signal

#: Phase modes for lock-in scans of a series ("Per file" is the 1.x default).
PHASE_MODES = ("Per file", "Per series")


@dataclass(frozen=True)
class ExperimentInput:
    """One experiment: its 1.x metadata (JSON) and the folder its data paths are relative to."""

    metadata: Mapping[str, Any]
    base_dir: Path
    json_path: Path | None = None

    def __post_init__(self):
        object.__setattr__(self, "base_dir", Path(self.base_dir))
        if self.json_path is not None:
            object.__setattr__(self, "json_path", Path(self.json_path))

    @classmethod
    def from_json(cls, json_path: str | Path, base_dir: str | Path) -> ExperimentInput:
        path = Path(json_path)
        return cls(json.loads(path.read_text(encoding="utf-8")), Path(base_dir), path)

    @property
    def technique(self) -> str:
        core = self.metadata.get("core") or {}
        return str(core.get("technique", "")) if isinstance(core, Mapping) else ""

    @property
    def data_files(self) -> Mapping[str, Any]:
        return self.metadata.get("data_files") or {}

    @property
    def settings(self) -> Mapping[str, Any]:
        return self.metadata.get("analysis_settings") or {}

    @property
    def sample_name(self) -> str:
        """The sample folder's name (.../<sample>/JSON/<experiment>.json), or "Sample"."""
        return self.json_path.parent.parent.name if self.json_path is not None else "Sample"


@dataclass(frozen=True)
class TechniqueResult:
    """The traces of an experiment and the warnings about the whole experiment."""

    technique: str
    traces: tuple[Dataset, ...]
    warnings: tuple[str, ...] = ()
    settings: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "traces", tuple(self.traces))
        object.__setattr__(self, "warnings", tuple(w for w in self.warnings if w))
        object.__setattr__(self, "settings", MappingProxyType(dict(self.settings)))


# --------------------------------------------------------------------------- helpers


def file_ref(value: Any, what: str) -> str:
    """A data-file entry of the experiment JSON (str, Path or {"path"/"file": ...}) as a string."""
    if isinstance(value, Mapping):
        value = value.get("path") or value.get("file")
    if isinstance(value, Path):
        value = str(value)
    if not value:
        raise ProcessingError(f"The experiment has no {what} file.")
    return str(value)


def lock_in_choice(settings: Mapping[str, Any]) -> str:
    """analysis_settings["dual_lock_in"] checked ("830" default): the lock-in of two-lock-in files."""
    option = get_profile("colton_two_lock_ins").options["lock_in"]
    return option.check(settings.get("dual_lock_in", option.default))


def phase_mode(settings: Mapping[str, Any]) -> str:
    """analysis_settings["phase_mode"] checked ("Per file" default)."""
    mode = settings.get("phase_mode", PHASE_MODES[0])
    if mode not in PHASE_MODES:
        raise ProcessingError(f"Unknown phase mode {mode!r}; choose one of {list(PHASE_MODES)}.")
    return mode


class Technique(ABC):
    """One experiment type. Subclasses set the class attributes and ``traces``."""

    id: ClassVar[str]
    name: ClassVar[str]  # the 1.x name, shown to users
    aliases: ClassVar[tuple[str, ...]] = ()
    y_quantity: ClassVar[str]
    y_unit: ClassVar[str]
    offset_step: ClassVar[float] = 0.0  # y units per trace index when offset_traces is on
    can_flip: ClassVar[bool] = True

    # ----------------------------------------------------------------- reading
    def __init__(self, experiment: ExperimentInput, settings: Mapping[str, Any] | None = None):
        self.experiment = experiment
        self.settings: Mapping[str, Any] = dict(experiment.settings if settings is None else settings)
        self.lock_in = lock_in_choice(self.settings)

    def path(self, ref: str) -> str:
        """A data path from the JSON, relative to base_dir (an absolute path is kept)."""
        return str(self.experiment.base_dir / Path(ref))

    def scan(self, ref: Any, what: str) -> RawScan:
        """The single scan a data-file entry names (``'<file>|scan<N>'`` for one of several)."""
        return sio.read_one(self.path(file_ref(ref, what)), settings={"lock_in": self.lock_in})

    @staticmethod
    def lock_in_xy(scan: RawScan):
        return scan.column("lock_in_x"), scan.column("lock_in_y")

    def dc_signal(self, scan: RawScan, **meta) -> Dataset:
        """The lock-in magnitude R (V): transmission, blank or Trans levels.

        Its noise comes from the scan's own phased quadrature (per-file angle),
        as 1.x did.
        """
        quad = phase_one(*self.lock_in_xy(scan)).y
        return lock_in_signal(
            scan.x,
            scan.column("lock_in_r"),
            quad,
            meta={"source": scan.source, **meta},
            provenance=scan.provenance(),
        )

    def ac_signal(
        self, scan: RawScan, phased: Phased | None = None, mode: str = "Per file", **meta
    ) -> Dataset:
        """The phased lock-in X' (V) with its noise; phased per file unless ``phased`` is given."""
        p = phased if phased is not None else phase_one(*self.lock_in_xy(scan))
        prov = scan.provenance().with_step("phase", {"mode": mode, "angle_deg": p.angle_deg})
        return lock_in_signal(
            scan.x,
            p.x,
            p.y,
            meta={"source": scan.source, "phase_angle_deg": p.angle_deg, **meta},
            provenance=prov,
        )

    # ------------------------------------------------------------------ result
    @abstractmethod
    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        """Every trace of the experiment, on the wavelength axis (nm), before display steps."""

    # ----------------------------------------------------------------- display
    def display_pipeline(self, index: int = 0, settings: Mapping[str, Any] | None = None) -> Pipeline:
        """The display steps the settings ask for, in the 1.x order."""
        s = self.settings if settings is None else settings
        steps: list = []
        if s.get("smooth_data"):
            window, poly = int(s.get("smooth_window", 11)), int(s.get("smooth_poly", 3))
            steps.append(("smooth", {"window": window, "poly": poly}))
        steps.append(
            ("crop", {"min_nm": s.get("min_wavelength", 0.0), "max_nm": s.get("max_wavelength", 10000.0)})
        )
        if self.can_flip and s.get("flip_sign"):
            steps.append("flip")
        if s.get("normalize_to_peak"):
            steps.append("normalise")
        steps.append(("scale", {"factor": s.get("scaling_factor", 1.0)}))
        if s.get("offset_traces"):
            steps.append(("offset", {"amount": index * self.offset_step}))
        if s.get("convert_to_ev"):
            steps.append("to_energy")
        return Pipeline.of(*steps)

    def display(
        self, result: TechniqueResult, settings: Mapping[str, Any] | None = None
    ) -> tuple[Dataset, ...]:
        """Each trace through its display pipeline (trace i gets offset i·offset_step)."""
        return tuple(self.display_pipeline(i, settings).run(t) for i, t in enumerate(result.traces))


def labelled(ds: Dataset, label: str, value: Any = None, **meta) -> Dataset:
    """``ds`` with its label (legend text) and series value in meta."""
    return replace(ds, meta={**ds.meta, "label": label, "value": value, **meta})


def series_entries(data_files: Mapping[str, Any], *keys: str) -> Sequence[Mapping[str, Any]]:
    """The first non-empty list among ``keys``, else the sample_file as one entry, else []."""
    for key in keys:
        entries = data_files.get(key) or []
        if entries:
            return list(entries)
    if data_files.get("sample_file"):
        return [{"file": data_files.get("sample_file")}]
    return []
