from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import processors.public.colton_math_functions as cmf
from processors.abs_temp_processor import ABSTempProcessor
from processors.ea_processor import EAProcessor
from processors.ea_temp_processor import EATempProcessor

GRID = np.array([400.0, 500.0, 600.0])
SHIFTED = GRID + 1.0
SHORT = GRID[:2]


def _make(cls, files, scans, settings=None):
    processor = cls(SimpleNamespace(base_dir="."))
    json_data = {
        "data_files": {"blank_file": "blank", "temperature_scans": scans},
        "analysis_settings": settings or {},
    }
    processor.get_json_data = lambda path=None: json_data
    processor.load_raw_data = lambda path, priority=None: files.get(path, (None, None))
    return processor


def _abs(second_grid=GRID, temps=(100, 200), settings=None):
    files = {
        "blank": (np.array([300.0, 700.0]), np.array([1.0, 1.0])),
        "s1": (GRID, np.full(3, 0.1)),
        "s2": (second_grid, np.full(len(second_grid), 0.01)),
    }
    scans = [{"file": f, "temperature": t} for f, t in zip(("s1", "s2"), temps)]
    return _make(ABSTempProcessor, files, scans, settings)


def _ea(second_grid=GRID):
    files = {}
    scans = []
    for temp, grid in ((100, GRID), (200, second_grid)):
        files[f"ac{temp}"] = (grid, np.full(len(grid), temp * 1e-5))
        files[f"dc{temp}"] = (grid, np.ones(len(grid)))
        scans.append({"file": f"ac{temp}", "type": "Voltage", "temperature": temp})
        scans.append({"file": f"dc{temp}", "type": "Transmission", "temperature": temp})
    return _make(EATempProcessor, files, scans)


def _ea_voltage(second_grid=GRID, voltages=(100, 200)):
    """Two voltage scans with X = 1e-3 and 2e-3 V on a wider DC scan with T = 1 V."""
    files = {
        "dc": (np.array([300.0, 700.0]), np.array([1.0, 1.0])),
        "v1": (GRID, np.full(3, 1e-3)),
        "v2": (second_grid, np.full(len(second_grid), 2e-3)),
    }
    processor = _make(EAProcessor, files, [])
    processor.get_json_data()["data_files"] = {
        "transmission_file": "dc",
        "voltage_scans": [{"file": f, "voltage": v} for f, v in zip(("v1", "v2"), voltages)],
    }
    return processor


def test_abs_temp_export_values_on_common_grid(tmp_path):
    out = tmp_path / "abs.csv"
    assert _abs().export_data(str(out))
    df = pd.read_csv(out)
    assert list(df) == [
        "Wavelength (nm)", "Absorbance (O.D.) - 100 K", "Absorbance (O.D.) - 200 K",
    ]
    # -log10(0.1 / 1) = 1 and -log10(0.01 / 1) = 2
    np.testing.assert_allclose(df.to_numpy(), np.column_stack([GRID, [1] * 3, [2] * 3]))


def test_ea_temp_export_values_on_common_grid(tmp_path):
    out = tmp_path / "ea.csv"
    assert _ea().export_data(str(out))
    df = pd.read_csv(out)
    assert list(df) == [
        "Wavelength (nm)",
        "Electroabsorption (mOD) - 100.0 K",
        "Electroabsorption (mOD) - 200.0 K",
    ]
    np.testing.assert_allclose(df.iloc[:, 1], cmf.EA(np.full(3, 1e-3), np.ones(3)))
    np.testing.assert_allclose(df.iloc[:, 2], cmf.EA(np.full(3, 2e-3), np.ones(3)))


def test_ea_voltage_export_values_on_common_grid(tmp_path):
    out = tmp_path / "ea.csv"
    assert _ea_voltage().export_data(str(out))
    df = pd.read_csv(out)
    assert list(df) == [
        "Wavelength (nm)", "Electroabsorption (mOD) - 100 V", "Electroabsorption (mOD) - 200 V",
    ]
    np.testing.assert_allclose(df.iloc[:, 0], GRID)
    np.testing.assert_allclose(df.iloc[:, 1], cmf.EA(np.full(3, 1e-3), np.ones(3)))
    np.testing.assert_allclose(df.iloc[:, 2], cmf.EA(np.full(3, 2e-3), np.ones(3)))


def test_ea_voltage_export_keeps_repeated_voltages(tmp_path):
    out = tmp_path / "ea.csv"
    assert _ea_voltage(voltages=(100, 100)).export_data(str(out))
    df = pd.read_csv(out)
    assert list(df)[1:] == ["Electroabsorption (mOD) - 100 V", "Electroabsorption (mOD) - 100 V #2"]
    np.testing.assert_allclose(df.iloc[:, 1], cmf.EA(np.full(3, 1e-3), np.ones(3)))
    np.testing.assert_allclose(df.iloc[:, 2], cmf.EA(np.full(3, 2e-3), np.ones(3)))


def test_ea_voltage_export_without_transmission_reports_why(tmp_path):
    out = tmp_path / "ea.csv"
    processor = _ea_voltage()
    processor.get_json_data()["data_files"].pop("transmission_file")
    assert not processor.export_data(str(out))
    assert "transmission" in processor.last_error
    assert not out.exists()


@pytest.mark.parametrize("make", [_abs, _ea, _ea_voltage])
@pytest.mark.parametrize("grid", [SHIFTED, SHORT])
def test_export_keeps_each_traces_own_wavelengths(tmp_path, make, grid):
    out = tmp_path / "series.csv"
    assert make(second_grid=grid).export_data(str(out))
    df = pd.read_csv(out)
    assert df.shape[1] == 4
    np.testing.assert_allclose(df.iloc[:, 0], GRID)
    np.testing.assert_allclose(df.iloc[:, 2].dropna(), grid)
    assert df.iloc[:, 3].notna().sum() == len(grid)


def test_export_keeps_repeated_temperatures(tmp_path):
    out = tmp_path / "abs.csv"
    assert _abs(temps=(100, 100)).export_data(str(out))
    assert list(pd.read_csv(out))[1:] == [
        "Absorbance (O.D.) - 100 K", "Absorbance (O.D.) - 100 K #2",
    ]


def test_export_with_empty_wavelength_range_fails(tmp_path):
    out = tmp_path / "abs.csv"
    settings = {"min_wavelength": 900.0, "max_wavelength": 1000.0}
    assert not _abs(settings=settings).export_data(str(out))
    assert not out.exists()


def test_abs_temp_export_without_blank_reports_why(tmp_path):
    out = tmp_path / "abs.csv"
    processor = _abs()
    processor.get_json_data()["data_files"].pop("blank_file")
    assert not processor.export_data(str(out))
    assert "blank" in processor.last_error
    assert not out.exists()


def test_ea_temp_export_without_pairs_reports_why(tmp_path):
    out = tmp_path / "ea.csv"
    processor = _ea()
    files = processor.get_json_data()["data_files"]
    files["temperature_scans"] = [s for s in files["temperature_scans"] if s["type"] == "Voltage"]
    assert not processor.export_data(str(out))
    assert "Transmission" in processor.last_error
    assert not out.exists()


@pytest.mark.parametrize("reason, shown", [
    ("no blank scan", "Export failed: no blank scan"),
    (None, "Export failed"),
])
def test_analysis_tab_shows_why_an_export_failed(tmp_path, monkeypatch, reason, shown):
    import ui.analysis_tab as tab_module

    class FailingProcessor:
        last_error = "left over from an earlier plot"

        def export_data(self, save_path):
            if reason:
                self.last_error = reason
            return False

    messages = []
    monkeypatch.setattr(
        tab_module.QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "x.csv"), "")
    )
    tab = SimpleNamespace(
        _current_processor=FailingProcessor(),
        parent_window=SimpleNamespace(base_dir=str(tmp_path)),
        status_label=SimpleNamespace(setText=messages.append),
    )
    tab_module.AnalysisTab.export_processed_data(tab)
    assert messages == [shown]
