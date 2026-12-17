"""Tests for review items 9 (no silent fallbacks) and 10 (single hc constant)."""
import os
import re
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

import processors.public.colton_math_functions as cmf
from config.techniques import TECHNIQUE_CONFIG
from processors import factory
from processors.factory import UnknownTechniqueError, UnsupportedTechniqueError, get_processor
from utils.constants import HC_EV_NM, ev_to_nm, nm_to_ev

REPO = Path(__file__).resolve().parents[1]
PARENT = SimpleNamespace(base_dir=REPO)


# --------------------------------------------------------------------------
# Item 10: hc = 1239.84193 eV nm, from one module
# --------------------------------------------------------------------------
def test_nm_to_ev_hand_values():
    assert HC_EV_NM == 1239.84193
    assert nm_to_ev(500.0) == pytest.approx(2.47968386, abs=1e-8)     # 1239.84193 / 500
    assert ev_to_nm(2.0) == pytest.approx(619.920965, abs=1e-6)       # 1239.84193 / 2
    assert isinstance(nm_to_ev(500.0), float)
    out = nm_to_ev(np.array([500.0, 0.0, -3.0, np.nan]))
    assert out[0] == pytest.approx(2.47968386, abs=1e-8)
    assert np.isnan(out[1:]).all()


@pytest.mark.parametrize("technique", ["Absorption", "ABS Temp Series", "EA Voltage Series",
                                       "EA Temp Series", "Circular Dichroism (CD)", "CD Series"])
def test_every_processor_converts_to_ev_with_shared_hc(technique):
    proc = get_processor(technique, PARENT)
    x, _ = proc._process_trace(np.array([400.0, 500.0]), np.array([0.1, 0.2]),
                               {"convert_to_ev": True}, 0)
    np.testing.assert_allclose(x, [1239.84193 / 400.0, 1239.84193 / 500.0], rtol=1e-12)


def test_no_hard_coded_1240_left_in_live_code():
    offenders = []
    for folder in ("processors", "config", "ui", "utils", "modeling_engines"):
        for path in (REPO / folder).rglob("*.py"):
            if "Copy" in path.name or path.name == "plot_colton_graphs.py":
                continue   # dead files, deleted in Phase 2
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                code = line.split("#", 1)[0]
                if re.search(r"\b1240(\.0*)?\b|\b1239\.8\d*", code) and "constants.py" not in path.name:
                    offenders.append(f"{path.relative_to(REPO)}:{n}: {line.strip()}")
    assert offenders == []


# --------------------------------------------------------------------------
# Item 9a: technique lookup by exact name, never falls back to absorbance
# --------------------------------------------------------------------------
def test_known_techniques_get_their_own_processor():
    expected = {
        "Absorption": "ABSProcessor", "ABS Temp Series": "ABSTempProcessor",
        "EA Voltage Series": "EAProcessor", "EA Temp Series": "EATempProcessor",
        "Circular Dichroism (CD)": "CDProcessor", "CD Series": "CDSeriesProcessor",
        "Impedance Calibration": "ImpedanceCalibrationProcessor",
    }
    for name, cls in expected.items():
        assert type(get_processor(name, PARENT)).__name__ == cls
    assert type(get_processor("  ea voltage series ", PARENT)).__name__ == "EAProcessor"


@pytest.mark.parametrize("bad", [None, "", "Unknown", "Raman", "EA Voltage Series v2", "absorption spectrum"])
def test_unknown_technique_raises(bad):
    with pytest.raises(UnknownTechniqueError):
        get_processor(bad, PARENT)


def test_photoluminescence_is_declared_unsupported():
    with pytest.raises(UnsupportedTechniqueError, match="not supported yet"):
        get_processor("Photoluminescence (PL)", PARENT)


def test_every_configured_technique_is_handled_explicitly():
    for name in TECHNIQUE_CONFIG:
        try:
            get_processor(name, PARENT)
        except UnsupportedTechniqueError:
            pass   # declared, with a clear message


def test_analysis_tab_reports_unsupported_technique(monkeypatch):
    from ui import analysis_tab
    from utils.project_manager import ProjectManager

    ProjectManager.Session.clear()
    fake = SimpleNamespace(parent_window=PARENT,
                           _settings_panel=SimpleNamespace(rebuild=lambda tech, saved: None))
    analysis_tab.AnalysisTab.rebuild_options_toolbar(fake, "Photoluminescence (PL)")

    assert fake._current_processor is None
    assert "not supported yet" in fake._processor_error


def test_comparison_shows_processor_error_in_panel(monkeypatch):
    from PyQt6.QtCore import pyqtSignal
    from PyQt6.QtWidgets import QApplication, QWidget
    from ui.comparison_tab import ComparisonTab
    from utils.project_manager import ProjectManager

    class Parent(QWidget):
        experimentDataChanged = pyqtSignal(str)

        def __init__(self):
            super().__init__()
            self.dark_mode = True

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ProjectManager, "read_json",
                        staticmethod(lambda path: {"core": {"technique": "Raman"}}))
    parent = Parent()
    tab = ComparisonTab(parent)
    tab.rows, tab.cols = 1, 1
    tab.grid_data = {(0, 0): [{"path": "/s/E.json", "axis": 1}]}
    tab.rebuild_plots()

    texts = [t.get_text() for t in tab.figure.axes[0].texts]
    assert any("Unknown technique 'Raman'" in t for t in texts)
    tab.close()
    parent.close()


# --------------------------------------------------------------------------
# Item 9b, revised 2026-12-17: the lab's meter writes G and B under the R and
# X headers (docs/PHYSICS_DECISIONS_2026-12-15.md, section 4a), so Parallel
# mode reads R/X as G/B again, with a warning the GUI shows. No columns at all
# is still an error.
# --------------------------------------------------------------------------
def _impedance_processor(tmp_path, monkeypatch, columns):
    import processors.public.read_colton_files as rcf
    from processors.impedance_calibration_processor import ImpedanceCalibrationProcessor

    (tmp_path / "82pF.csv").write_text("dummy")
    monkeypatch.setattr(rcf, "read_data_simple", lambda path: columns)
    return ImpedanceCalibrationProcessor(SimpleNamespace(base_dir=tmp_path))


def test_parallel_mode_reads_rx_columns_as_admittance_with_warning(tmp_path, monkeypatch):
    # Row 1 is 82pF n=3.csv at 3323.2 Hz: G = 0, B = 1.721e-6 S, so
    # Z = 1/(jB) = -j/B = -581057.5 j ohm. Row 2: G = B = 1e-3 S gives
    # Z = (G - jB)/(G^2 + B^2) = 500 - 500j ohm.
    proc = _impedance_processor(tmp_path, monkeypatch, {
        "F (Hz)": [3323.2, 1.0e5], "Z": [1.721e-6, 1.414e-3], "R": [0.0, 1e-3], "X": [1.721e-6, 1e-3]})
    data = {"data_files": {"open_file": "82pF.csv"}, "global_settings": {"circuit_model": "Parallel"}}

    (trace,) = proc._load_traces_custom(data, {"show_open_scan": True})

    np.testing.assert_allclose(trace["z_real"], [0.0, 500.0], atol=1e-9)
    np.testing.assert_allclose(trace["z_imag"], [-581057.5247, -500.0], rtol=1e-9)
    assert "82pF.csv" in proc.last_warning and "section 4" in proc.last_warning


def test_series_mode_and_named_admittance_columns_give_no_warning(tmp_path, monkeypatch):
    proc = _impedance_processor(tmp_path, monkeypatch, {
        "F (Hz)": [100.0], "R": [10.0], "X": [-5.0], "G": [0.08], "B": [0.04]})
    for model in ("Series", "Parallel"):
        data = {"data_files": {"open_file": "82pF.csv"}, "global_settings": {"circuit_model": model}}
        (trace,) = proc._load_traces_custom(data, {"show_open_scan": True})
        assert proc.last_warning is None
    np.testing.assert_allclose([trace["z_real"][0], trace["z_imag"][0]], [10.0, -5.0])   # 1/(0.08 + 0.04j)


def test_parallel_mode_without_any_impedance_columns_raises(tmp_path, monkeypatch):
    proc = _impedance_processor(tmp_path, monkeypatch, {"F (Hz)": [100.0, 200.0], "Z": [10.0, 20.0]})
    data = {"data_files": {"open_file": "82pF.csv"}, "global_settings": {"circuit_model": "Parallel"}}

    with pytest.raises(ValueError, match="has neither"):
        proc._load_traces_custom(data, {"show_open_scan": True})


def test_analysis_tab_shows_processor_warning(monkeypatch):
    from matplotlib.figure import Figure
    from PyQt6.QtWidgets import QApplication, QLabel
    from ui import analysis_tab

    app = QApplication.instance() or QApplication([])  # noqa: F841 (QLabel needs it)

    class WarningProcessor:
        last_error = None
        last_warning = None

        def generate_plot(self, figure):
            self.last_warning = "R and X columns read as G and B"
            return True

    fake = SimpleNamespace(_current_technique="Impedance Calibration", _current_processor=WarningProcessor(),
                           status_label=QLabel(), figure=Figure(), canvas=SimpleNamespace(draw=lambda: None))
    analysis_tab.AnalysisTab.execute_plot(fake)
    assert "Warning" in fake.status_label.text()
    assert fake.status_label.toolTip() == "R and X columns read as G and B"

    fake._current_processor.generate_plot = lambda figure: True       # next plot: no warning
    analysis_tab.AnalysisTab.execute_plot(fake)
    assert fake.status_label.text() == "Plot updated" and fake.status_label.toolTip() == ""


# --------------------------------------------------------------------------
# Item 9c: invalid points become NaN, never a made-up value
# --------------------------------------------------------------------------
def test_absorbance_from_ratio_hand_values(caplog):
    from processors.base_processor import BaseProcessor

    with caplog.at_level("WARNING", logger="SpectraLink"):
        a = BaseProcessor.absorbance_from_ratio([0.1, 0.5, 1.0, 0.0, -0.2, np.inf, np.nan])

    np.testing.assert_allclose(a[:3], [1.0, 0.30102999566, 0.0], rtol=1e-10)
    assert np.isnan(a[3:]).all()            # previously 9.0, 9.0, -inf, 9.0
    assert "undefined at 4 of 7 points" in caplog.text


def test_absorption_zero_sample_point_is_nan_not_nine():
    proc = get_processor("Absorption", PARENT)
    wl = np.array([400.0, 410.0, 420.0])
    a = proc._calculate_absorbance(wl, np.array([0.1, 0.0, 0.5]), wl, np.array([1.0, 1.0, 1.0]))
    np.testing.assert_allclose(a[[0, 2]], [1.0, 0.30102999566], rtol=1e-10)
    assert np.isnan(a[1])


def test_valid_points_are_bit_identical_to_old_formula():
    rng = np.random.default_rng(0)
    ratio = rng.uniform(1e-4, 2.0, 1000)
    from processors.base_processor import BaseProcessor
    old = -np.log10(np.where(ratio > 0, ratio, 1e-9))
    assert np.array_equal(BaseProcessor.absorbance_from_ratio(ratio), old)


def test_gcd_is_nan_where_absorbance_undefined():
    proc = get_processor("Circular Dichroism (CD)", PARENT)
    wl = np.array([400.0, 410.0])
    g = proc._calculate_gcd(wl, np.array([329.821, 329.821]), wl, np.array([0.1, 0.0]), wl, np.array([1.0, 1.0]))
    # theta = 329.821 mdeg (ΔA = 0.01 OD), A = 1 OD -> g = 329.821 / (32982.1 * 1) = 0.01
    assert g[0] == pytest.approx(0.01, rel=1e-6)
    assert np.isnan(g[1])


def test_zero_dc_gives_nan_ea_not_a_spike():
    from processors.base_processor import BaseProcessor

    dc = BaseProcessor.mask_zero_dc(np.array([2.0, 0.0, 4.0]))
    ea = cmf.EA(np.array([0.002, 0.002, 0.002]), dc)
    np.testing.assert_allclose(ea[[0, 2]], cmf.EA(np.array([0.002, 0.002]), np.array([2.0, 4.0])))
    assert np.isnan(ea[1])


def test_normalise_ignores_nan_gaps():
    proc = get_processor("Absorption", PARENT)
    _, y = proc._process_trace(np.array([400.0, 410.0, 420.0]), np.array([0.5, np.nan, 2.0]),
                               {"normalize_to_peak": True}, 0)
    np.testing.assert_allclose(y[[0, 2]], [0.25, 1.0])
    assert np.isnan(y[1])


def test_impedance_plot_failure_reason_is_kept_for_the_gui(tmp_path, monkeypatch):
    import matplotlib.pyplot as plt
    import processors.public.read_colton_files as rcf
    from processors.impedance_calibration_processor import ImpedanceCalibrationProcessor

    (tmp_path / "open.csv").write_text("dummy")
    monkeypatch.setattr(rcf, "read_data_simple",
                        lambda path: {"F (Hz)": [100.0, 200.0], "Z": [10.0, 20.0]})
    proc = ImpedanceCalibrationProcessor(SimpleNamespace(base_dir=tmp_path))
    data = {"data_files": {"open_file": "open.csv"},
            "global_settings": {"circuit_model": "Parallel"},
            "analysis_settings": {"show_open_scan": True}}
    monkeypatch.setattr(proc, "get_json_data", lambda path=None: data)

    fig = plt.figure()
    assert proc.generate_plot(fig) is False
    assert "has neither" in proc.last_error
    plt.close(fig)
