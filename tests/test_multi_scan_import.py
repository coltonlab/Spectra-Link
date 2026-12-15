import csv
import io
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QFileDialog

from processors.public.read_colton_files import read_data_simple
from ui.discovery_tab import DiscoveryTab
from utils.multi_scan_import import (
    display_name,
    make_scan_ref,
    parse_scan_ref,
    raw_file_exists,
    read_scan_text,
    split_repeated_spectra_file,
)


_SCAN_COLUMNS = ["Digikrom Spectr.:0 (?)", "X (V)", "Y (V)", "R (V)"]


def _write_multiscan_file(path: Path) -> None:
    scans = [
        [(300, 1, 0.1, 1), (302, 2, 0.2, 2), (304, 3, 0.3, 3)],
        [(300, 4, 0.4, 4), (302, 5, 0.5, 5), (304, 6, 0.6, 6)],
        [(0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)],
    ]
    rows = [
        "Instrument metadata\tvalue",
        "\t".join(_SCAN_COLUMNS * len(scans)),
    ]
    rows.extend(
        "\t".join(str(value) for scan in scan_row for value in scan)
        for scan_row in zip(*scans)
    )
    rows.extend(["****", "Scan complete", "Footer"])
    path.write_text("\n".join(rows) + "\n", encoding="latin-1")


def test_split_repeated_spectra_returns_scan_refs_without_writing(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)
    original_contents = source.read_bytes()

    split_files = split_repeated_spectra_file(source)

    # Raw data is read-only: scans are references, nothing is written.
    assert split_files == [f"{source}|scan1", f"{source}|scan2"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["combined.xls"]
    assert source.read_bytes() == original_contents

    expected_intensities = ([1, 2, 3], [4, 5, 6])
    for ref, expected in zip(split_files, expected_intensities):
        rows = list(csv.reader(io.StringIO(read_scan_text(*parse_scan_ref(ref))), delimiter="	"))
        assert rows[1] == _SCAN_COLUMNS
        data = read_data_simple(ref)
        assert data["R (V)"].tolist() == expected


def test_repeated_import_writes_nothing_and_gives_same_refs(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)

    first_import = split_repeated_spectra_file(source)
    second_import = split_repeated_spectra_file(source)

    assert first_import == second_import
    assert sorted(p.name for p in tmp_path.iterdir()) == ["combined.xls"]


def test_empty_or_missing_scan_raises(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)

    with pytest.raises(ValueError, match="Scan 3"):
        read_scan_text(source, 3)   # all-zero block
    with pytest.raises(ValueError, match="Scan 7"):
        read_scan_text(source, 7)   # beyond the file


def test_scan_ref_helpers(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)
    ref = make_scan_ref(source, 2)

    assert parse_scan_ref(ref) == (source, 2)
    assert parse_scan_ref(source) == (source, None)
    assert raw_file_exists(ref)
    assert not raw_file_exists(make_scan_ref(tmp_path / "missing.xls", 1))
    assert display_name(ref) == "combined.xls [scan 2]"
    assert display_name(source) == "combined"


def test_single_scan_file_is_returned_unchanged(tmp_path):
    source = tmp_path / "single.txt"
    source.write_text(
        "\n".join(
            [
                "Instrument metadata",
                "\t".join(_SCAN_COLUMNS),
                "300\t1\t0.1\t1",
                "302\t2\t0.2\t2",
                "Footer",
            ]
        ),
        encoding="latin-1",
    )

    assert split_repeated_spectra_file(source) == [source]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["single.txt"]


def test_discovery_add_files_adds_split_scans_as_rows(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)
    tab = DiscoveryTab(SimpleNamespace(dark_mode=False, base_dir=tmp_path))
    tab._current_technique = "ABS Temp Series"
    tab._rebuild_columns_for_technique("ABS Temp Series")
    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileNames",
        lambda *args, **kwargs: ([str(source)], ""),
    )

    tab._add_files()

    assert tab.table.rowCount() == 2
    assert [
        tab.table.item(row, 0).text()
        for row in range(tab.table.rowCount())
    ] == [source.parent.name, source.parent.name]
    assert [
        tab.table.item(row, tab.table.columnCount() - 1).text()
        for row in range(tab.table.rowCount())
    ] == [f"{source}|scan1", f"{source}|scan2"]
    assert [tab.table.item(row, 1).text() for row in range(2)] == [
        "combined.xls [scan 1]",
        "combined.xls [scan 2]",
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["combined.xls"]
    tab.close()
    app.processEvents()
