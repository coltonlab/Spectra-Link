import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QPlainTextEdit, QTableWidget, QTableWidgetItem

from processors.ea_processor import EAProcessor
from processors.public.read_colton_files import read_voltage_series_data
from utils.discovery_data_mapper import DiscoveryDataMapper
from utils.project_manager import ProjectManager


def _write_oscope_file(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "O-scope 2024B:0 (?)\tDigikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)",
                "0\t400\t1.0\t0.1\t1.0",
                "0\t500\t2.0\t0.2\t1.0",
                "0\t600\t3.0\t0.3\t1.0",
                "100\t400\t2.0\t0.1\t1.0",
                "100\t500\t3.0\t0.2\t1.0",
                "100\t600\t4.0\t0.3\t1.0",
                "footer 1",
                "footer 2",
                "footer 3",
            ]
        ),
        encoding="utf-8",
    )


def test_read_voltage_series_data_splits_and_phases_each_voltage(tmp_path):
    source = tmp_path / "oscope.txt"
    _write_oscope_file(source)

    data_by_voltage = read_voltage_series_data(str(source))

    assert list(data_by_voltage) == [0.0, 100.0]
    assert all(len(frame) == 3 for frame in data_by_voltage.values())
    assert all("X (V) Phased" in frame.columns for frame in data_by_voltage.values())


def test_read_voltage_series_data_rejects_files_without_oscope_header(tmp_path):
    source = tmp_path / "ordinary.txt"
    source.write_text("Wavelength\tX (V)\tY (V)\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Oscope voltage-series header"):
        read_voltage_series_data(str(source))


def test_ea_processor_loads_series_and_regular_voltage_rows_together(tmp_path):
    series_path = tmp_path / "oscope.txt"
    _write_oscope_file(series_path)

    processor = EAProcessor.__new__(EAProcessor)
    processor.parent_window = SimpleNamespace(base_dir=tmp_path)
    wavelengths = np.array([400.0, 500.0, 600.0])
    processor.load_raw_data = lambda path, priority=None: (
        wavelengths,
        np.full(3, 10.0),
    )

    traces = processor._load_traces(
        {
            "core": {"technique": "EA Voltage Series"},
            "data_files": {
                "transmission_file": "transmission.txt",
                "voltage_scans": [
                    {"file": "oscope.txt", "scan_type": "Voltage Series"},
                    {"file": "regular.txt", "scan_type": "Voltage", "voltage": 25},
                ],
            },
        }
    )

    assert [trace["label"] for trace in traces] == ["0 V", "100 V", "25 V"]
    assert [trace["value"] for trace in traces] == [0.0, 100.0, 25]
    assert all(len(trace["wavelengths"]) == 3 for trace in traces)


def test_discovery_mapper_saves_voltage_series_and_regular_voltage_rows(tmp_path):
    _app = QApplication.instance() or QApplication([])
    table = QTableWidget(2, 6)
    for row, scan_type, voltage in (
        (0, "Voltage Series", 0),
        (1, "Voltage", 25),
    ):
        scan_combo = QComboBox()
        scan_combo.addItems(["Voltage", "Voltage Series"])
        scan_combo.setCurrentText(scan_type)
        table.setCellWidget(row, 2, scan_combo)

        voltage_spin = QDoubleSpinBox()
        voltage_spin.setValue(voltage)
        table.setCellWidget(row, 3, voltage_spin)
        table.setCellWidget(row, 4, QPlainTextEdit())
        table.setItem(row, 5, QTableWidgetItem(str(tmp_path / f"scan-{row}.txt")))

    tab = SimpleNamespace(
        _current_technique="EA Voltage Series",
        _param_widgets={},
        parent_window=SimpleNamespace(base_dir=tmp_path),
        table=table,
    )
    previous_session = ProjectManager.Session._cached_data
    ProjectManager.Session._cached_data = {
        "core": {"technique": "EA Voltage Series"},
        "data_files": {},
    }
    try:
        DiscoveryDataMapper.sync_ui_to_session(tab)
        scans = ProjectManager.Session.get_data()["data_files"]["voltage_scans"]
    finally:
        ProjectManager.Session._cached_data = previous_session
        table.deleteLater()

    assert scans[0]["scan_type"] == "Voltage Series"
    assert "voltage" not in scans[0]
    assert scans[1]["scan_type"] == "Voltage"
    assert scans[1]["voltage"] == 25
