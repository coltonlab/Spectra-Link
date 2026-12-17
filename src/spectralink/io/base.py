"""Readers turn files into RawScans: raw columns, units and what the instrument wrote.

A reader never phases or computes anything; every formula runs later, in
processing steps. ``read(path)`` asks each registered reader how confident it
is that it understands the file (``sniff``) and uses the most confident one;
no reader, or a tie, is a ReaderError that lists what was tried.
"""

from __future__ import annotations

import hashlib
import importlib
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar

import numpy as np

from spectralink.core.dataset import Axis
from spectralink.core.errors import ReaderError
from spectralink.core.provenance import InputRef, Provenance
from spectralink.core.registry import Registry
from spectralink.core.units import PHOTON_QUANTITY, check_unit
from spectralink.io.acquisition import TEXT_ENCODING, AcquisitionSettings
from spectralink.io.cache import DEFAULT_CACHE, ReadCache
from spectralink.io.profiles import Profile, get_profile
from spectralink.io.scan_refs import make_scan_ref, parse_scan_ref

#: Axis quantity of a role's unit, for RawScan.axis().
_QUANTITY_OF_UNIT = {**PHOTON_QUANTITY, "V": "voltage", "K": "temperature", "Hz": "frequency", "s": "time"}


class SourceFile:
    """A file's bytes, read once, with its text and lines decoded on demand.

    ``path`` is the path as given (it becomes RawScan.source).
    """

    def __init__(self, path: str | Path, data: bytes):
        self.path = Path(path)
        self.data = data

    @cached_property
    def text(self) -> str:
        # The scan program writes Latin-1 ("Digikröm"); every byte decodes.
        return self.data.decode(TEXT_ENCODING)

    @cached_property
    def lines(self) -> tuple[str, ...]:
        """Lines split on CRLF, CR or LF (scan headers use bare CR in places)."""
        return tuple(self.text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))

    @cached_property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def _frozen_array(values) -> np.ndarray:
    arr = np.array(values, dtype=float, copy=True)
    if arr.ndim != 1:
        raise ValueError(f"RawScan columns must be 1-D, got shape {arr.shape}.")
    arr.setflags(write=False)
    return arr


@dataclass(frozen=True, eq=False)
class RawScan:
    """Raw columns of one scan, by role, with units and the instrument's records.

    source: the path as given, or ``'<file>|scan<N>'`` for one scan of a
    multi-scan file. columns: role -> read-only array (``x``, ``series``,
    ``lock_in_x``, ``lock_in_y``, ``lock_in_r``), all the same length.
    column_names: role -> the column's name in the file. options: the profile
    options used (e.g. ``{"lock_in": "830"}``). warnings: problems found while
    reading (the data are as in the file).
    """

    source: str
    reader: str
    profile: str
    columns: Mapping[str, np.ndarray]
    units: Mapping[str, str]
    column_names: Mapping[str, str] = field(default_factory=dict)
    options: Mapping[str, str] = field(default_factory=dict)
    header_text: str = ""
    footer_text: str = ""
    acquisition: AcquisitionSettings | None = None
    warnings: tuple[str, ...] = ()
    input: InputRef | None = None

    def __post_init__(self):
        if "x" not in self.columns:
            raise ValueError("A RawScan needs an 'x' column.")
        columns = {role: _frozen_array(v) for role, v in self.columns.items()}
        lengths = {role: v.size for role, v in columns.items()}
        if len(set(lengths.values())) != 1:
            raise ValueError(f"RawScan columns differ in length: {lengths}.")
        for role in columns:
            if role not in self.units:
                raise ValueError(f"RawScan column {role!r} has no unit.")
            check_unit(self.units[role])
        object.__setattr__(self, "columns", MappingProxyType(columns))
        object.__setattr__(self, "units", MappingProxyType(dict(self.units)))
        object.__setattr__(self, "column_names", MappingProxyType(dict(self.column_names)))
        object.__setattr__(self, "options", MappingProxyType(dict(self.options)))
        object.__setattr__(self, "warnings", tuple(self.warnings))

    def __len__(self) -> int:
        return self.columns["x"].size

    @property
    def x(self) -> np.ndarray:
        return self.columns["x"]

    def has(self, role: str) -> bool:
        return role in self.columns

    def column(self, role: str) -> np.ndarray:
        """A role's values; raises ReaderError naming the roles this scan has."""
        if role not in self.columns:
            raise ReaderError(
                f"{self.source} has no {role!r} column (profile {self.profile}); "
                f"it has {sorted(self.columns)}."
            )
        return self.columns[role]

    def axis(self, role: str = "x") -> Axis:
        """A role as an Axis with its unit (x in nm is a wavelength axis)."""
        values = self.column(role)
        unit = self.units[role]
        return Axis(values, _QUANTITY_OF_UNIT.get(unit, role), unit)

    def provenance(self) -> Provenance:
        """Provenance of data taken from this scan: the input file and the read."""
        prov = Provenance.empty()
        if self.input is not None:
            prov = prov.with_inputs(self.input)
        return prov.with_step(
            "read", {"source": self.source, "reader": self.reader, "profile": self.profile, **self.options}
        )

    def split_by(self, role: str = "series") -> tuple[tuple[float, RawScan], ...]:
        """One RawScan per value of ``role`` (e.g. per Oscope voltage), ascending.

        Rows keep their file order within each part. Rows whose value is not
        finite belong to no part; a warning says how many.
        """
        values = self.column(role)
        finite = np.isfinite(values)
        warnings = list(self.warnings)
        if not finite.all():
            warnings.append(f"{int((~finite).sum())} row(s) have no {role} value and are left out.")
        parts = []
        for value in np.unique(values[finite]):
            rows = values == value
            columns = {r: v[rows] for r, v in self.columns.items()}
            parts.append((float(value), replace(self, columns=columns, warnings=tuple(warnings))))
        if not parts:
            raise ReaderError(f"{self.source}: no finite {role} values.")
        return tuple(parts)


class Reader(ABC):
    """A file format. Subclasses set ``id``, ``name`` and ``extensions``."""

    id: ClassVar[str]
    name: ClassVar[str]
    extensions: ClassVar[tuple[str, ...]] = ()
    aliases: ClassVar[tuple[str, ...]] = ()

    @classmethod
    @abstractmethod
    def sniff(cls, source: SourceFile) -> float:
        """Confidence 0..1 that this reader understands the file."""

    @abstractmethod
    def read(
        self,
        source: SourceFile,
        *,
        profile: Profile | None = None,
        options: Mapping[str, Any] | None = None,
        settings: Mapping[str, Any] | None = None,
    ) -> list[RawScan]:
        """Every scan in the file: raw columns and instrument records, never processed values."""


READERS: Registry[type[Reader]] = Registry("reader")


def register_reader(cls: type[Reader]) -> type[Reader]:
    """Class decorator: register a reader under its ``id`` (and ``aliases``)."""
    return READERS.register(cls.id, cls, aliases=tuple(cls.aliases))


def _builtin_readers() -> None:
    importlib.import_module("spectralink.io.readers")  # registers the built-in readers


def choose_reader(source: SourceFile) -> type[Reader]:
    """The registered reader most confident about the file.

    Raises ReaderError if none is (confidence 0) or two tie, listing every
    reader and its confidence.
    """
    _builtin_readers()
    scores = {key: float(cls.sniff(source)) for key, cls in READERS.items()}
    best = max(scores.values(), default=0.0)
    tried = ", ".join(f"{k} ({v:g})" for k, v in scores.items())
    if best <= 0:
        first = next((line for line in source.lines if "\t" in line or "," in line), "")
        raise ReaderError(
            f"No reader understands {source.path}; tried {tried}. Its column row must match a profile "
            f"in spectralink/io/profiles/ (first delimited line: {first[:120]!r})."
        )
    winners = [k for k, v in scores.items() if v == best]
    if len(winners) > 1:
        raise ReaderError(f"Readers {winners} are equally sure about {source.path}; tried {tried}.")
    return READERS.get(winners[0])


def read(
    path: str | Path,
    *,
    reader: str | None = None,
    profile: str | None = None,
    options: Mapping[str, Any] | None = None,
    settings: Mapping[str, Any] | None = None,
    cache: ReadCache | None = DEFAULT_CACHE,
) -> tuple[RawScan, ...]:
    """Every scan in a file, or one scan with a ``'<file>|scan<N>'`` reference.

    reader / profile: force a reader or profile id instead of sniffing.
    options: profile options (e.g. ``{"lock_in": "810"}``); one the file's
    profile does not have is an error. settings: reader settings for any file
    (e.g. the experiment's lock-in choice); a profile without the option ignores
    it. cache: reads are
    cached by path, modification time and size (None to bypass).
    Raises ReaderError if the file is missing or unreadable.
    """
    file, scan_number = parse_scan_ref(path)
    if not file.is_file():
        raise ReaderError(f"File not found: {file}")
    opts = dict(options or {})
    sets = dict(settings or {})
    stat = file.stat()
    key = (
        str(file),
        stat.st_mtime_ns,
        stat.st_size,
        reader,
        profile,
        tuple(sorted(opts.items())),
        tuple(sorted(sets.items())),
    )
    scans = cache.get(key) if cache is not None else None
    if scans is None:
        source = SourceFile(file, file.read_bytes())
        if reader is None:
            cls = choose_reader(source)
        else:
            _builtin_readers()
            cls = READERS.get(reader)
        scans = tuple(
            cls().read(source, profile=get_profile(profile) if profile else None, options=opts, settings=sets)
        )
        if not scans:
            raise ReaderError(f"{file}: the {cls.id} reader found no scans.")
        if cache is not None:
            cache.put(key, scans)
    if scan_number is None:
        return scans
    ref = make_scan_ref(file, scan_number)
    picked = tuple(s for s in scans if s.source == ref)
    if not picked:
        listed = [s.source for s in scans]
        raise ReaderError(f"{ref}: no such scan; {file} holds {listed}.")
    return picked


def read_one(path: str | Path, **kwargs) -> RawScan:
    """The single scan of a file (or of a scan reference); raises if there are several."""
    scans = read(path, **kwargs)
    if len(scans) != 1:
        raise ReaderError(
            f"{path} holds {len(scans)} scans; choose one with '<file>|scan<N>': {[s.source for s in scans]}."
        )
    return scans[0]
