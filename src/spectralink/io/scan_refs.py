"""Scan references: one scan of a multi-scan file, as ``<file path>|scan<N>``.

Raw data is read-only, so a multi-scan file is never split on disk; a scan is
addressed by a reference instead (N counts column groups from 1). ``|`` cannot
appear in a Windows file name, so a reference is never mistaken for a file.
The format is the one 1.x experiments store (utils/multi_scan_import.py).
"""

from __future__ import annotations

from pathlib import Path

SCAN_REF_SEPARATOR = "|scan"


def make_scan_ref(file_path: str | Path, scan_number: int) -> str:
    """The reference of scan ``scan_number`` (1-based) of a file."""
    if int(scan_number) < 1:
        raise ValueError(f"Scan numbers start at 1, got {scan_number}.")
    return f"{file_path}{SCAN_REF_SEPARATOR}{int(scan_number)}"


def parse_scan_ref(path: str | Path) -> tuple[Path, int | None]:
    """``'<file>|scan<N>'`` -> ``(Path(file), N)``; a plain path gives ``(path, None)``."""
    text = str(path)
    base, sep, number = text.rpartition(SCAN_REF_SEPARATOR)
    if sep and number.isdigit():
        return Path(base), int(number)
    return Path(text), None
