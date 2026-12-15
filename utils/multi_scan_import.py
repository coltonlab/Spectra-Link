"""Multi-scan files: several wavelength/X/Y/R column groups side by side.

Raw data is read-only, so a multi-scan file is never split on disk. Instead
each scan is addressed by a *scan reference*, ``<file path>|scan<N>``
(N counts column groups from 1), and the scan's text is extracted in memory
whenever it is read.

``|`` cannot appear in a Windows file name, so a scan reference can never be
mistaken for a real file.
"""
from __future__ import annotations

import csv
import io
import math
import os
from pathlib import Path


_SCAN_COLUMNS = (
    "Digikrom Spectr.:0 (?)",
    "X (V)",
    "Y (V)",
    "R (V)",
)

SCAN_REF_SEPARATOR = "|scan"


# ---------------------------------------------------------------- references
def make_scan_ref(file_path: str | Path, scan_number: int) -> str:
    """Return the reference string for scan ``scan_number`` (1-based) of a file."""
    return f"{file_path}{SCAN_REF_SEPARATOR}{int(scan_number)}"


def parse_scan_ref(path: str | Path) -> tuple[Path, int | None]:
    """Split ``'<file>|scan<N>'`` into ``(Path(file), N)``; plain paths give ``(path, None)``."""
    text = str(path)
    base, sep, number = text.rpartition(SCAN_REF_SEPARATOR)
    if sep and number.isdigit():
        return Path(base), int(number)
    return Path(text), None


def is_scan_ref(path: str | Path) -> bool:
    return parse_scan_ref(path)[1] is not None


def raw_file_exists(path: str | Path) -> bool:
    """True if a raw data path (plain file or scan reference) points at an existing file."""
    base, _ = parse_scan_ref(path)
    return base.exists()


def raw_file_mtime(path: str | Path) -> float:
    """Modification time of the file behind a plain path or scan reference."""
    base, _ = parse_scan_ref(path)
    return os.path.getmtime(base)


def display_name(path: str | Path) -> str:
    """Short name for tables: ``'combined.xls [scan 2]'`` or the file stem."""
    base, scan = parse_scan_ref(path)
    if scan is None:
        return base.stem
    return f"{base.name} [scan {scan}]"


def open_raw_text(path: str | Path):
    """Open a plain data file or scan reference as a text stream (latin-1).

    For a scan reference the selected scan is extracted in memory and returned
    as an ``io.StringIO`` with the same layout as a single-scan file.
    """
    base, scan = parse_scan_ref(path)
    if scan is None:
        return open(base, "r", encoding="latin-1", errors="ignore", newline="")
    return io.StringIO(read_scan_text(base, scan), newline="")


# ---------------------------------------------------------------- splitting
def _find_scan_blocks(lines: list[str]):
    """Locate repeated scan column groups.

    Returns ``(header_index, header_cells, data_end, populated_offsets)`` or
    ``None`` when the file is not a multi-scan file.
    """
    header_index = None
    header_cells = None
    for index, line in enumerate(lines):
        cells = _parse_tsv_line(line)
        if (
            len(cells) >= 2 * len(_SCAN_COLUMNS)
            and len(cells) % len(_SCAN_COLUMNS) == 0
            and all(
                tuple(cells[offset:offset + len(_SCAN_COLUMNS)]) == _SCAN_COLUMNS
                for offset in range(0, len(cells), len(_SCAN_COLUMNS))
            )
        ):
            header_index = index
            header_cells = cells
            break

    if header_index is None or header_cells is None:
        return None

    column_count = len(header_cells)
    data_end = len(lines)
    for index in range(header_index + 1, len(lines)):
        cells = _parse_tsv_line(lines[index])
        if len(cells) != column_count:
            data_end = index
            break
        try:
            wavelength = float(cells[0])
        except ValueError:
            data_end = index
            break
        if not math.isfinite(wavelength):
            data_end = index
            break

    data_lines = lines[header_index + 1:data_end]
    populated_offsets = []
    for offset in range(0, column_count, len(_SCAN_COLUMNS)):
        wavelengths = set()
        for line in data_lines:
            cells = _parse_tsv_line(line)
            try:
                wavelength = float(cells[offset])
            except (IndexError, ValueError):
                continue
            if math.isfinite(wavelength):
                wavelengths.add(wavelength)
        if len(wavelengths) > 1:
            populated_offsets.append(offset)

    return header_index, header_cells, data_end, populated_offsets


def _read_lines(source: Path) -> list[str]:
    with source.open("r", encoding="latin-1", newline="") as stream:
        return stream.readlines()


def read_scan_text(file_path: str | Path, scan_number: int) -> str:
    """Return the text of one scan of a multi-scan file, laid out as a single-scan file.

    The header lines above the column row and the footer lines are kept, so
    the result parses exactly like a file with one wavelength/X/Y/R group.
    Raises ValueError if the file is not multi-scan or the scan is empty or
    out of range.
    """
    source = Path(file_path)
    lines = _read_lines(source)
    found = _find_scan_blocks(lines)
    if found is None:
        raise ValueError(f"{source} is not a multi-scan file; cannot select scan {scan_number}.")
    header_index, header_cells, data_end, populated = found

    offset = (int(scan_number) - 1) * len(_SCAN_COLUMNS)
    if offset not in populated:
        raise ValueError(
            f"Scan {scan_number} of {source} is empty or does not exist "
            f"(populated scans: {[o // len(_SCAN_COLUMNS) + 1 for o in populated]})."
        )

    out = io.StringIO(newline="")
    out.writelines(lines[:header_index])
    out.write(
        "\t".join(header_cells[offset:offset + len(_SCAN_COLUMNS)])
        + _line_ending(lines[header_index])
    )
    for line in lines[header_index + 1:data_end]:
        cells = _parse_tsv_line(line)
        out.write("\t".join(cells[offset:offset + len(_SCAN_COLUMNS)]) + _line_ending(line))
    out.writelines(lines[data_end:])
    return out.getvalue()


def split_repeated_spectra_file(file_path: str | Path) -> list[Path | str]:
    """Return the scans contained in a data file, without writing anything.

    A single-scan file returns ``[Path(file_path)]``. A multi-scan file returns
    one scan reference string (see :func:`make_scan_ref`) per populated scan.
    Raises ValueError if a multi-scan file has no populated scan.
    """
    source = Path(file_path)
    found = _find_scan_blocks(_read_lines(source))
    if found is None:
        return [source]
    _, _, _, populated = found
    if not populated:
        raise ValueError(f"No populated scan blocks found in {source}")
    return [make_scan_ref(source, offset // len(_SCAN_COLUMNS) + 1) for offset in populated]


def _parse_tsv_line(line: str) -> list[str]:
    return next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))


def _line_ending(line: str) -> str:
    if line.endswith("\r\n"):
        return "\r\n"
    if line.endswith("\n"):
        return "\n"
    if line.endswith("\r"):
        return "\r"
    return ""
