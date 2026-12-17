"""Acquisition settings recorded by the lab's LabVIEW scan program.

Moved to the 2.0 package (src/spectralink/io/acquisition.py); this module
re-exports it for the 1.x code, so both versions use one implementation.
"""
from __future__ import annotations

import utils.v2_bridge  # noqa: F401  (puts src/ on the path when needed)
from spectralink.io.acquisition import (
    SETTINGS_SUFFIXES,
    TEXT_ENCODING,
    AcquisitionSettings,
    AcquisitionSettingsError,
    LockInSettings,
    SetupSuggestion,
    parse_reader_file,
    parse_scan_header,
    parse_scanner_file,
    parse_scanreader_xml,
    read_acquisition_settings,
    settings_paths,
    suggest_measurement_setup,
)

__all__ = [
    "SETTINGS_SUFFIXES",
    "TEXT_ENCODING",
    "AcquisitionSettings",
    "AcquisitionSettingsError",
    "LockInSettings",
    "SetupSuggestion",
    "parse_reader_file",
    "parse_scan_header",
    "parse_scanner_file",
    "parse_scanreader_xml",
    "read_acquisition_settings",
    "settings_paths",
    "suggest_measurement_setup",
]
