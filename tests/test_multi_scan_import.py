import csv
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog

from processors.public.read_colton_files import read_data_simple
from ui.discovery_tab import DiscoveryTab
from utils.multi_scan_import import split_repeated_spectra_file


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


def test_split_repeated_spectra_creates_reader_compatible_scan_files(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)
    original_contents = source.read_bytes()

    split_files = split_repeated_spectra_file(source)

    assert [path.name for path in split_files] == [
        "combined_scan_1.txt",
        "combined_scan_2.txt",
    ]
    assert split_files[0].parent.name == "combined_split_scans"
    assert source.read_bytes() == original_contents

    expected_intensities = ([1, 2, 3], [4, 5, 6])
    for path, expected in zip(split_files, expected_intensities):
        with path.open("r", encoding="latin-1", newline="") as stream:
            rows = list(csv.reader(stream, delimiter="\t"))
        assert rows[1] == _SCAN_COLUMNS
        data = read_data_simple(str(path))
        assert data["R (V)"].tolist() == expected


def test_split_repeated_spectra_avoids_overwriting_previous_outputs(tmp_path):
    source = tmp_path / "combined.xls"
    _write_multiscan_file(source)

    first_import = split_repeated_spectra_file(source)
    second_import = split_repeated_spectra_file(source)

    assert first_import[0].parent.name == "combined_split_scans"
    assert second_import[0].parent.name == "combined_split_scans_2"


def test_single_scan_file_is_returned_without_creating_split_folder(tmp_path):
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
    assert not (tmp_path / "single_split_scans").exists()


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
    ] == [
        str(source.parent / "combined_split_scans" / "combined_scan_1.txt"),
        str(source.parent / "combined_split_scans" / "combined_scan_2.txt"),
    ]
    tab.close()
    app.processEvents()
