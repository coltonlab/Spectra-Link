from unittest.mock import patch

import numpy as np
from PyQt6.QtWidgets import QApplication

from modeling_engines.ea_absorption_fitter_dashboard import EAAbsorptionFitterDashboard


def test_apply_fit_snapshot_updates_sections():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()

    source_fit = {
        "min_e": 1.8,
        "max_e": 3.2,
        "params": {
            "bandgaps": [
                {"enabled": True, "m": 0.25, "b": 0.5, "amp": 20.0, "eg": 1.9, "dx": 0.03,
                 "locks": {"m": True, "b": False, "amp": False, "eg": False, "dx": True}},
                {"enabled": True, "m": 0.4, "b": 0.6, "amp": 15.0, "eg": 2.3, "dx": 0.04,
                 "locks": {"m": False, "b": True, "amp": False, "eg": True, "dx": False}},
            ],
            "excitons": [
                {"enabled": True, "amp": 11.0, "cen": 2.6, "wid": 0.08, "eta": 0.7, "asym": 0.15,
                 "locks": {"amp": True, "cen": False, "wid": True, "eta": False, "asym": True}},
                {"enabled": False, "amp": 7.0, "cen": 2.8, "wid": 0.11, "eta": 0.66, "asym": -0.2,
                 "locks": {"amp": False, "cen": True, "wid": False, "eta": True, "asym": False}},
            ],
            "derivative_locks": {"0th": True, "1st": False, "2nd": True},
        },
    }

    dashboard.apply_fit_snapshot(source_fit)

    assert dashboard.bandgap_count_spin.value() == 2
    assert dashboard.exciton_count_spin.value() == 2
    assert abs(dashboard.get_val(dashboard.bandgap_sections[0]["m"]) - 0.25) < 1e-6
    assert abs(dashboard.get_val(dashboard.bandgap_sections[1]["eg"]) - 2.3) < 1e-6
    assert abs(dashboard.get_val(dashboard.exciton_sections[0]["cen"]) - 2.6) < 1e-6
    assert dashboard.exciton_sections[1]["group"].isChecked() is False
    assert len(dashboard.deriv_section_controls) == 4
    assert dashboard.deriv_section_controls[0]["widget"].isChecked() is True
    assert dashboard.deriv_section_controls[3]["widget"].isChecked() is False


def test_toggle_derivative_plot_replaces_standard_controls():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()
    dashboard.show()
    app.processEvents()

    assert dashboard.bandgap_sections_widget.isVisible() is True
    assert dashboard.exciton_sections_widget.isVisible() is True
    assert dashboard.deriv_mix_group.isVisible() is False
    assert dashboard.btn_fit.text() == "Run Scipy Math Optimization"

    dashboard.toggle_plot_mode()
    app.processEvents()

    assert dashboard.plot_mode == "derivatives"
    assert dashboard.bandgap_sections_widget.isVisible() is False
    assert dashboard.exciton_sections_widget.isVisible() is False
    assert dashboard.deriv_mix_group.isVisible() is True
    assert dashboard.btn_fit.text() == "Run Derivative Fit Optimization"

    dashboard.toggle_plot_mode()
    app.processEvents()

    assert dashboard.plot_mode == "standard"
    assert dashboard.bandgap_sections_widget.isVisible() is True
    assert dashboard.exciton_sections_widget.isVisible() is True
    assert dashboard.deriv_mix_group.isVisible() is False
    assert dashboard.btn_fit.text() == "Run Scipy Math Optimization"


def test_derivative_fit_uses_ea_data_when_available():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()

    dashboard.plot_mode = "derivatives"
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(0)
    app.processEvents()

    dashboard.deriv_section_controls[0]["widget"].setChecked(True)
    dashboard.spin_min_e.setValue(1.0)
    dashboard.spin_max_e.setValue(4.0)

    x_abs = np.linspace(1.0, 4.0, 101)
    y_abs = np.linspace(0.2, 0.9, 101)
    x_ea = np.linspace(1.0, 4.0, 101)
    y_ea = np.linspace(8.0, 9.0, 101)
    dashboard.x_data = x_abs
    dashboard.y_data = y_abs
    dashboard.ea_x_data = x_ea
    dashboard.ea_y_data = y_ea

    seen = {}

    def fake_curve_fit(func, x, y, p0, bounds):
        seen["x"] = x.copy()
        seen["y"] = y.copy()
        result = func(x, *np.asarray(p0, dtype=float))
        return np.asarray(p0, dtype=float), np.eye(len(p0))

    with patch("scipy.optimize.curve_fit", side_effect=fake_curve_fit):
        dashboard.execute_fit()

    assert np.allclose(seen["y"], y_ea)
    assert not np.allclose(seen["y"], y_abs)


def test_locked_derivative_weights_are_not_overwritten_by_fit():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()

    dashboard.plot_mode = "derivatives"
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(0)
    app.processEvents()

    dashboard.deriv_section_controls[0]["widget"].setChecked(True)
    dashboard.deriv_section_controls[0]["scales"]["0th"]["lock"].setChecked(True)
    dashboard.deriv_section_controls[0]["scales"]["1st"]["lock"].setChecked(True)
    dashboard.deriv_section_controls[0]["scales"]["0th"]["slider"].setValue(20)
    dashboard.deriv_section_controls[0]["scales"]["1st"]["slider"].setValue(10)
    dashboard.deriv_section_controls[0]["scales"]["2nd"]["slider"].setValue(15)

    x = np.linspace(1.0, 4.0, 101)
    y = np.linspace(8.0, 9.0, 101)
    dashboard.x_data = x
    dashboard.y_data = np.linspace(0.2, 0.9, 101)
    dashboard.ea_x_data = x
    dashboard.ea_y_data = y

    def fake_curve_fit(func, x, y, p0, bounds):
        return np.array([5.0], dtype=float), np.eye(1)

    with patch("scipy.optimize.curve_fit", side_effect=fake_curve_fit):
        dashboard.execute_fit()

    assert abs(dashboard.get_val(dashboard.deriv_section_controls[0]["scales"]["0th"]) - 0.2) < 1e-6
    assert abs(dashboard.get_val(dashboard.deriv_section_controls[0]["scales"]["1st"]) - 0.1) < 1e-6
    assert abs(dashboard.get_val(dashboard.deriv_section_controls[0]["scales"]["2nd"]) - 5.0) < 1e-6


def test_derivative_ea_curve_stays_on_same_axes_as_fit():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()
    dashboard.plot_mode = "derivatives"
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(0)
    if dashboard.ea_voltage_combo.count() > 0:
        dashboard.ea_voltage_combo.setCurrentIndex(0)
    app.processEvents()

    x = np.linspace(1.0, 4.0, 101)
    dashboard.x_data = x
    dashboard.y_data = np.linspace(0.3, 0.8, 101)
    dashboard.ea_x_data = x
    dashboard.ea_y_data = np.linspace(1.0, 2.0, 101)
    dashboard.update_plots()

    assert dashboard.ax2 is None
    # The label now names the selected voltage, e.g. "EA Data (100 V)".
    assert any(line.get_label().startswith("EA Data") for line in dashboard.canvas.axes.get_lines())
    assert any(line.get_label() == "Section-Weighted Derivative" for line in dashboard.canvas.axes.get_lines())


def _fake_least_squares_result(func, x):
    """What scipy's least_squares returns: x, success, fun (residuals) and jac."""
    x = np.asarray(x, dtype=float)
    fun = func(x)
    step = 1e-6
    jac = np.column_stack([(func(x + step * np.eye(x.size)[i]) - fun) / step for i in range(x.size)])
    return type("Result", (), {"x": x, "success": True, "fun": fun, "jac": jac})()


def test_global_fit_applies_separate_abs_and_ea_weights():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(0)
    app.processEvents()

    dashboard.x_data = np.linspace(1.5, 3.5, 60)
    dashboard.y_data = 0.2 + 0.4 * np.exp(-((dashboard.x_data - 2.5) ** 2) / 0.2)
    dashboard.ea_x_data = dashboard.x_data
    dashboard.ea_y_data = 0.5 + 0.8 * np.exp(-((dashboard.x_data - 2.5) ** 2) / 0.2)

    dashboard.global_abs_weight.setValue(2.0)
    dashboard.global_ea_weight.setValue(5.0)
    dashboard.bandgap_sections[0]["amp"]["lock"].setChecked(False)
    dashboard.bandgap_sections[0]["eg"]["lock"].setChecked(False)
    dashboard.set_val(dashboard.bandgap_sections[0]["amp"], 1.0)
    dashboard.set_val(dashboard.bandgap_sections[0]["eg"], 2.5)

    seen = {}

    def fake_least_squares(func, x0, bounds, method, max_nfev):
        residuals = func(np.asarray(x0, dtype=float))
        seen["residuals"] = residuals.copy()
        return _fake_least_squares_result(func, x0)

    with patch("scipy.optimize.least_squares", side_effect=fake_least_squares):
        dashboard.execute_global_fit()

    assert np.isfinite(seen["residuals"]).all()
    assert np.max(np.abs(seen["residuals"])) > 0.0
    assert dashboard.lbl_results.text().startswith("<b>Global optimization")


def test_global_fit_optimizes_absorption_and_ea_together():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(0)
    app.processEvents()

    dashboard.x_data = np.linspace(1.5, 3.5, 60)
    dashboard.y_data = 0.2 + 0.4 * np.exp(-((dashboard.x_data - 2.5) ** 2) / 0.2)
    dashboard.ea_x_data = dashboard.x_data
    dashboard.ea_y_data = 0.5 + 0.8 * np.exp(-((dashboard.x_data - 2.5) ** 2) / 0.2)

    dashboard.bandgap_sections[0]["amp"]["lock"].setChecked(False)
    dashboard.bandgap_sections[0]["eg"]["lock"].setChecked(False)
    dashboard.set_val(dashboard.bandgap_sections[0]["amp"], 1.0)
    dashboard.set_val(dashboard.bandgap_sections[0]["eg"], 2.5)

    def fake_least_squares(func, x0, **kwargs):
        return _fake_least_squares_result(func, [1.5, 2.6])

    with patch("scipy.optimize.least_squares", side_effect=fake_least_squares) as mock_least_squares:
        dashboard.execute_global_fit()

    assert mock_least_squares.called
    assert dashboard.lbl_results.text().startswith("<b>Global optimization")


def test_derivative_section_controls_match_model_sections():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()
    dashboard.bandgap_count_spin.setValue(2)
    dashboard.exciton_count_spin.setValue(3)
    app.processEvents()

    assert hasattr(dashboard, "deriv_0th_amp") is False
    assert len(dashboard.deriv_section_controls) == 5
    assert sum(1 for entry in dashboard.deriv_section_controls if entry["type"] == "bandgap") == 2
    assert sum(1 for entry in dashboard.deriv_section_controls if entry["type"] == "exciton") == 3
    assert dashboard.deriv_section_controls[0]["widget"].isCheckable() is True
