"""Regression tests for the non-physics bugs listed in docs/REVIEW_2026-12-15.md."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox, QTableWidget, QWidget


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# --------------------------------------------------------------------------
# Crash: "Global Figure Legend" iterated _axes_map.values() (tuples)
# --------------------------------------------------------------------------
class _ParentWindow(QWidget):
    experimentDataChanged = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.dark_mode = True


class _LabelledPlotProcessor:
    def generate_plot(self, figure, ax=None, **kwargs):
        ax.plot([0, 1], [0, 1], label="trace")


def test_comparison_global_figure_legend_does_not_crash(app, monkeypatch):
    from processors import factory
    from ui.comparison_tab import ComparisonTab
    from utils.project_manager import ProjectManager

    monkeypatch.setattr(
        ProjectManager, "read_json",
        staticmethod(lambda path: {"core": {"technique": "test"}}),
    )
    monkeypatch.setattr(factory, "get_processor", lambda tech, parent: _LabelledPlotProcessor())

    parent = _ParentWindow()
    tab = ComparisonTab(parent)
    tab.rows, tab.cols = 1, 2
    tab.grid_data = {(0, c): [{"path": f"/s/{c}.json", "axis": 1}] for c in range(2)}
    tab.settings_panel.leg_combo.setCurrentText("Global Figure Legend")

    tab.rebuild_plots()

    assert len(tab.figure.legends) == 1
    # duplicate labels across panels are merged into one entry
    assert [t.get_text() for t in tab.figure.legends[0].get_texts()] == ["trace"]
    tab.close()
    parent.close()


# --------------------------------------------------------------------------
# Crash: cm.get_cmap removed from matplotlib; polyfit(cov=True) with 2 fields
# --------------------------------------------------------------------------
def test_linear_fit_with_two_points_has_nan_slope_error():
    from modeling_engines.Fit_gand_gap_features import linear_fit_with_slope_error

    poly, err = linear_fit_with_slope_error([1.0, 2.0], [3.0, 5.0])
    assert poly[0] == pytest.approx(2.0)
    assert poly[1] == pytest.approx(1.0)
    assert np.isnan(err)


def test_linear_fit_slope_error_matches_hand_calculation():
    from modeling_engines.Fit_gand_gap_features import linear_fit_with_slope_error

    # y = 2x + 1 with residuals (+0.1, -0.1, -0.1, +0.1) at x = 0..3.
    # Sxx = sum (x - 1.5)^2 = 5; RSS = 0.04 exactly for the best-fit line
    # (residuals are orthogonal to [1, x]); s^2 = 0.04 / (4 - 2) = 0.02;
    # se(slope) = sqrt(s^2 / Sxx) = sqrt(0.004) = 0.0632456.
    x = np.array([0.0, 1.0, 2.0, 3.0])
    y = 2 * x + 1 + np.array([0.1, -0.1, -0.1, 0.1])
    poly, err = linear_fit_with_slope_error(x, y)
    assert poly[0] == pytest.approx(2.0)
    assert err == pytest.approx(np.sqrt(0.004), rel=1e-9)


def test_scaling_view_plots_with_exactly_two_fields(app):
    from modeling_engines.Fit_gand_gap_features import MultiViewCanvas

    canvas = MultiViewCanvas()
    fields = [10.0, 20.0]
    extracted = {
        k: {"E": [2.40 + 0.01 * i, 2.41 + 0.01 * i], "Amp": [1.0 + i, 2.0 + i]}
        for i, k in enumerate("defgh")
    }
    canvas.plot_scaling_view(fields, extracted)  # raised ValueError before

    labels = [l.get_label() for l in canvas.fig.axes[0].get_lines()]
    assert any("± n/a" in label for label in labels)


def test_spectrum_view_uses_available_colormap(app):
    from modeling_engines.Fit_gand_gap_features import MultiViewCanvas

    canvas = MultiViewCanvas()
    energy = np.linspace(2.3, 2.6, 50)
    ea = {10.0: np.sin(energy * 40), 20.0: 2 * np.sin(energy * 40)}
    # Raised AttributeError (cm.get_cmap) before.
    canvas.plot_spectrum_view(energy, ea, [10.0, 20.0], False, {}, False, False, {})
    data_lines = [l for l in canvas.fig.axes[0].get_lines() if len(l.get_xdata()) == len(energy)]
    assert len(data_lines) == 2
    from matplotlib.colors import to_hex
    assert to_hex(data_lines[0].get_color()) != to_hex(data_lines[1].get_color())  # from 'plasma'


# --------------------------------------------------------------------------
# Crash: template_engine.shutdown used an undefined logger
# --------------------------------------------------------------------------
def test_template_engine_shutdown_logs_without_nameerror(app):
    from modeling_engines.template_engine import NewTechniqueDashboard

    dash = NewTechniqueDashboard()
    dash.shutdown()
    dash.deleteLater()


# --------------------------------------------------------------------------
# K-analysis: Cook's distance and no NameError on a singular design
# --------------------------------------------------------------------------
def test_cooks_distance_matches_independent_formula():
    from modeling_engines.k_analysis.k_analysis_fit import fit_power_law

    v = np.array([100.0, 200.0, 300.0, 400.0, 500.0])
    a = np.array([0.11, 0.38, 0.93, 1.55, 2.6])
    result = fit_power_law(v, a, equal_weights=True)

    # Ordinary least squares in log10-log10; Cook's distance in its
    # textbook form D_i = e_i^2 / (p s^2) * h_i / (1 - h_i)^2.
    x, y = np.log10(v), np.log10(a)
    X = np.column_stack([np.ones_like(x), x])
    H = X @ np.linalg.inv(X.T @ X) @ X.T
    h = np.diag(H)
    e = y - H @ y
    p = 2
    s2 = np.sum(e**2) / (len(x) - p)
    expected = e**2 / (p * s2) * h / (1 - h) ** 2

    np.testing.assert_allclose(result["cooks_distance"], expected, rtol=1e-9)


def test_power_law_fit_raises_when_voltages_do_not_span_a_range():
    from modeling_engines.k_analysis.k_analysis_fit import fit_power_law

    with pytest.raises(ValueError, match="singular"):
        fit_power_law([200.0, 200.0, 200.0], [1.0, 1.1, 0.9])


# --------------------------------------------------------------------------
# Data safety: discovery combo captured a stale row index
# --------------------------------------------------------------------------
def test_scan_combo_reports_current_row_after_rows_removed(app):
    from ui.discovery_tab import DiscoveryTab

    calls = []
    fake = SimpleNamespace(
        table=QTableWidget(0, 3),
        parent_window=SimpleNamespace(dark_mode=False),
        _on_scan_type_changed=lambda row, text: calls.append((row, text)),
    )
    fake._row_of_cell_widget = (
        lambda w, c, default=-1: DiscoveryTab._row_of_cell_widget(fake, w, c, default)
    )

    combos = []
    for row in range(3):
        fake.table.insertRow(row)
        combo = DiscoveryTab._make_scan_combo(fake, ["None", "Trans", "Blank"], row)
        fake.table.setCellWidget(row, 2, combo)
        combos.append(combo)

    fake.table.removeRow(0)              # the combo made for row 2 is now row 1
    combos[2].setCurrentText("Blank")

    assert calls == [(1, "Blank")]


# --------------------------------------------------------------------------
# Data safety: validate_filename was imported but never called
# --------------------------------------------------------------------------
def test_rename_rejects_path_escaping_name(app, monkeypatch):
    from ui import sidebar as sidebar_mod
    from ui.sidebar import SidebarWidget
    from utils.project_manager import ProjectManager

    renamed, warnings = [], []
    monkeypatch.setattr(sidebar_mod.QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("../x", True)))
    monkeypatch.setattr(sidebar_mod.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warnings.append(a[-1])))
    monkeypatch.setattr(ProjectManager, "rename_path",
                        staticmethod(lambda *a, **k: renamed.append(a)))

    fake = SimpleNamespace()
    fake._name_is_valid = lambda name: SidebarWidget._name_is_valid(fake, name)
    item = SimpleNamespace(text=lambda: "Sample A")

    SidebarWidget._rename_item(fake, item, "collab")

    assert renamed == []
    assert len(warnings) == 1 and "forbidden character" in warnings[0]


# --------------------------------------------------------------------------
# Crash: no sys.excepthook, so an exception in a slot aborted the app
# --------------------------------------------------------------------------
def test_excepthook_logs_and_shows_dialog(app, monkeypatch, caplog):
    import sys
    from ui import excepthook

    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append(self.detailedText()))
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # restored after test

    excepthook.install_excepthook()
    assert sys.excepthook is excepthook.handle_uncaught_exception

    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        with caplog.at_level("ERROR", logger="SpectraLink"):
            details = sys.excepthook(type(exc), exc, exc.__traceback__)

    assert "RuntimeError: boom" in details
    assert shown and "RuntimeError: boom" in shown[0]
    assert "Uncaught exception" in caplog.text
