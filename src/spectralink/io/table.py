"""Text tables as the lab's scan program writes them.

Layout: header lines (instrument settings), one column row, data rows, and a
footer (``****``, a timestamp, ``Scan k of n completed``). The column row is
found by matching it against profiles; the data are the rows after it up to
the first row whose x cell is not a number. (1.x dropped exactly three lines
at the end, which loses data rows when a scan stopped without its footer.)
"""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from spectralink.core.errors import ReaderError
from spectralink.core.provenance import InputRef
from spectralink.io.acquisition import AcquisitionSettingsError, read_acquisition_settings
from spectralink.io.base import RawScan, Reader, SourceFile
from spectralink.io.profiles import Profile, profiles_for
from spectralink.io.validation import validate

#: Delimiters tried for the column row, in order; data rows use the same one.
DELIMITERS = ("\t", ",")


def split_cells(line: str, delimiter: str) -> list[str]:
    """Cells of one line (quotes as in CSV), each stripped, trailing empty cells dropped."""
    cells = [c.strip() for c in next(csv.reader([line], delimiter=delimiter))] if line else []
    while cells and cells[-1] == "":
        cells.pop()
    return cells


@dataclass(frozen=True)
class HeaderMatch:
    """Where the column row is and what matched it."""

    index: int  # line index of the column row
    delimiter: str
    cells: tuple[str, ...]
    match: Any  # what the matcher returned (a profile, or profile and block count)


def find_header(lines: Sequence[str], matcher: Callable[[list[str]], Any]) -> HeaderMatch | None:
    """The first line that, split on a delimiter, the matcher accepts (returns non-None)."""
    for index, line in enumerate(lines):
        for delimiter in DELIMITERS:
            if delimiter not in line:
                continue
            cells = split_cells(line, delimiter)
            found = matcher(cells)
            if found is not None:
                return HeaderMatch(index, delimiter, tuple(cells), found)
    return None


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def parse_rows(
    lines: Sequence[str],
    header: HeaderMatch,
    x_columns: Sequence[int] = (0,),
    where: str = "",
) -> tuple[np.ndarray, int, list[str]]:
    """Data rows after the column row, as a float array (rows x columns).

    A line is a data row while one of ``x_columns`` holds a number; blank lines
    are skipped. Empty cells are NaN. Returns (values, index of the first line
    after the data, warnings). Raises ReaderError for a cell that is not a
    number, or a row with more cells than the column row.
    """
    ncols = len(header.cells)
    rows: list[list[float]] = []
    empty = 0
    index = header.index + 1
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        cells = split_cells(line, header.delimiter)
        if not any(j < len(cells) and _is_number(cells[j]) for j in x_columns):
            break
        if len(cells) > ncols:
            raise ReaderError(
                f"{where}, line {index + 1}: {len(cells)} cells, but the column row has {ncols}."
            )
        row = []
        for j in range(ncols):
            cell = cells[j] if j < len(cells) else ""
            if cell == "":
                row.append(math.nan)
                empty += 1
                continue
            try:
                row.append(float(cell))
            except ValueError:
                raise ReaderError(
                    f"{where}, line {index + 1}, column {header.cells[j]!r}: {cell!r} is not a number."
                ) from None
        rows.append(row)
        index += 1
    if not rows:
        raise ReaderError(f"{where}: no data rows after the column row (line {header.index + 1}).")
    warnings = [f"{empty} empty cell(s) read as missing values."] if empty else []
    return np.array(rows, dtype=float).reshape(len(rows), ncols), index, warnings


def footer_warnings(lines: Sequence[str], data_end: int, profile: Profile) -> list[str]:
    """A warning if the footer does not start with the profile's end marker."""
    if not profile.end_marker:
        return []
    first = next((line.strip() for line in lines[data_end:] if line.strip()), None)
    if first == profile.end_marker:
        return []
    return [
        f"No end-of-scan marker {profile.end_marker!r} after the data"
        + (f" (found {first[:40]!r})" if first else " (the file ends there)")
        + "; the scan may have stopped early."
    ]


def acquisition_of(source: SourceFile):
    """The scan program's records for this file, and warnings if they cannot be read."""
    try:
        acq = read_acquisition_settings(source.path, text=source.text)
    except AcquisitionSettingsError as exc:
        return None, [f"Acquisition settings could not be read: {exc}"]
    warnings = [f"Settings disagree: {c}" for c in acq.conflicts]
    if acq.scans_planned is not None and acq.scans_completed != acq.scans_planned:
        warnings.append(f"Only {acq.scans_completed} of {acq.scans_planned} scans completed.")
    return acq, warnings


class ProfileReader(Reader):
    """A reader for text tables whose column row matches one of its profiles."""

    extensions = (".xls", ".txt", ".csv", ".dat")

    @classmethod
    def profiles(cls) -> tuple[Profile, ...]:
        return profiles_for(cls.id)

    @classmethod
    def matcher(cls, profiles: Sequence[Profile]) -> Callable[[list[str]], Any]:
        """Returns a function: column-row cells -> the matching profile, or None."""

        def match(cells: list[str]):
            return next((p for p in profiles if p.header_matches(cells)), None)

        return match

    @classmethod
    def find(cls, source: SourceFile, profiles: Sequence[Profile] | None = None) -> HeaderMatch | None:
        return find_header(source.lines, cls.matcher(profiles or cls.profiles()))

    @classmethod
    def sniff(cls, source: SourceFile) -> float:
        return 1.0 if cls.find(source) is not None else 0.0

    def read(
        self,
        source: SourceFile,
        *,
        profile: Profile | None = None,
        options: Mapping[str, Any] | None = None,
        settings: Mapping[str, Any] | None = None,
    ) -> list[RawScan]:
        if profile is not None and self.id not in profile.readers:
            raise ReaderError(f"Profile {profile.id!r} is not for the {self.id} reader.")
        profiles = (profile,) if profile is not None else self.profiles()
        header = self.find(source, profiles)
        if header is None:
            raise ReaderError(
                f"{source.path}: no column row matches the {self.id} profile(s) {[p.id for p in profiles]}."
            )
        return self.read_table(source, header, options or {}, settings or {})

    def read_table(
        self, source: SourceFile, header: HeaderMatch, options: Mapping[str, Any], settings: Mapping[str, Any]
    ) -> list[RawScan]:
        """One RawScan from the matched table (multi_scan overrides this)."""
        profile: Profile = header.match
        opts = profile.resolve_options(options, settings)
        idx = profile.column_indices(header.cells, opts)
        values, end, warnings = parse_rows(source.lines, header, (idx["x"],), where=str(source.path))
        columns = {role: values[:, j] for role, j in idx.items()}
        names = {role: header.cells[j] for role, j in idx.items()}
        return [
            self.make_scan(source, str(source.path), profile, opts, header, end, columns, names, warnings)
        ]

    def make_scan(
        self,
        source: SourceFile,
        name: str,
        profile: Profile,
        opts: Mapping[str, str],
        header: HeaderMatch,
        data_end: int,
        columns: Mapping[str, np.ndarray],
        names: Mapping[str, str],
        warnings: list[str],
        series_role: str | None = None,
    ) -> RawScan:
        acq, acq_warnings = acquisition_of(source)
        all_warnings = (
            list(warnings)
            + validate(columns, names, series_role=series_role)
            + footer_warnings(source.lines, data_end, profile)
            + acq_warnings
        )
        return RawScan(
            source=name,
            reader=self.id,
            profile=profile.id,
            columns=columns,
            units={role: profile.units[role] for role in columns},
            column_names=names,
            options=opts,
            header_text="\n".join(source.lines[: header.index]),
            footer_text="\n".join(source.lines[data_end:]).strip("\n"),
            acquisition=acq,
            warnings=tuple(all_warnings),
            input=InputRef(str(source.path), source.sha256),
        )
