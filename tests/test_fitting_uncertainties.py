"""Item 11 of the 2026-12-15 review: fitting keeps exact values and uncertainties.

Covers the shared parameter rows (modeling_engines/fit_params.py), the three
slider fitting dashboards, the Tauc minimum-σ(E_g) auto-fit, the meV labels of
the exciton binding-energy tool and the FK under-construction notices.
"""
import json
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from scipy.optimize import curve_fit, least_squares


@pytest.fixture(scope="module")
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def make_row(app, s_min=0, s_max=100, s_init=10, scale=0.01):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QCheckBox, QLabel, QSlider
    from modeling_engines.fit_params import bind_param_row
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(s_min, s_max)
    slider.setValue(s_init)
    d = {"slider": slider, "scale": scale, "label": QLabel(), "lock": QCheckBox()}
    return bind_param_row(d, s_init * scale, name="test")


# --------------------------------------------------------------------------
#  fit_params: parameter rows
# --------------------------------------------------------------------------
def test_fitted_value_is_stored_exactly_not_rounded_to_slider(app):
    from modeling_engines.fit_params import param_stderr, param_value, set_param_value
    d = make_row(app, scale=0.01)
    set_param_value(d, 0.123456789, 0.0012)
    assert param_value(d) == 0.123456789          # the old code returned 0.12
    assert param_stderr(d) == 0.0012
    assert d["slider"].value() == 12               # slider shows the nearest position
    assert d["label"].text() == "0.1235 ± 0.0012"


def test_fitted_value_outside_slider_range_is_not_clipped(app):
    from modeling_engines.fit_params import param_value, set_param_value
    d = make_row(app, s_min=0, s_max=100, scale=0.01)
    set_param_value(d, 2.5)                         # slider max is 1.00
    assert param_value(d) == 2.5
    assert d["slider"].maximum() == 250 and d["slider"].value() == 250
    set_param_value(d, -0.3)
    assert param_value(d) == -0.3 and d["slider"].minimum() == -30


def test_moving_the_slider_sets_value_and_clears_fit_error(app):
    from modeling_engines.fit_params import param_stderr, param_value, set_param_value
    d = make_row(app, scale=0.01)
    set_param_value(d, 0.123456789, 0.001)
    d["slider"].setValue(40)
    assert param_value(d) == pytest.approx(0.40)
    assert param_stderr(d) is None
    assert d["label"].text() == "0.400"


def test_non_finite_stderr_is_stored_as_none(app):
    from modeling_engines.fit_params import param_stderr, set_param_value
    d = make_row(app)
    set_param_value(d, 0.2, float("inf"))
    assert param_stderr(d) is None


def test_format_value():
    from modeling_engines.fit_params import format_value
    assert format_value(2.56118, None) == "2.561"
    assert format_value(2.5611811, 1.1e-5) == "2.561181 ± 0.000011"
    assert format_value(25.0, 0.029, digits=1) == "25.000 ± 0.029"
    assert format_value(1.0, 0.0) == "1.000 ± 0"


def test_check_initial_guess_names_the_offending_parameters():
    from modeling_engines.fit_params import check_initial_guess
    check_initial_guess(["a", "b"], [0.5, 0.002], [0, 0.002], [1, 0.4])   # on a bound is fine
    with pytest.raises(ValueError, match=r"width = 0\.001 \(allowed 0\.002 to 0\.4\)") as err:
        check_initial_guess(["amp", "width"], [0.5, 0.001], [0, 0.002], [1, 0.4])
    assert "amp" not in str(err.value)


# --------------------------------------------------------------------------
#  fit_params: uncertainties
# --------------------------------------------------------------------------
def test_stderr_from_covariance_marks_bad_variances_nan():
    from modeling_engines.fit_params import stderr_from_covariance
    err = stderr_from_covariance([[4.0, 0, 0], [0, -1.0, 0], [0, 0, np.inf]])
    assert err[0] == 2.0 and math.isnan(err[1]) and math.isnan(err[2])


def test_least_squares_covariance_matches_hand_calculated_line_fit():
    # y = a + b x on x = 1..4, y = 1, 3, 2, 4 (hand calculation):
    #   x̄ = 2.5, Sxx = 5, Sxy = 4 -> b = 0.8, a = 0.5
    #   residuals -0.3, 0.9, -0.9, 0.3 -> SSR = 1.8, s² = SSR/(4-2) = 0.9
    #   var(b) = s²/Sxx = 0.18;  var(a) = s²(1/n + x̄²/Sxx) = 0.9(0.25 + 1.25) = 1.35
    #   cov(a, b) = -x̄ s²/Sxx = -0.45
    from modeling_engines.fit_params import covariance_from_least_squares
    x = np.array([1.0, 2.0, 3.0, 4.0])
    y = np.array([1.0, 3.0, 2.0, 4.0])
    result = least_squares(lambda p: p[0] + p[1] * x - y, x0=[0.0, 0.0])
    np.testing.assert_allclose(result.x, [0.5, 0.8], atol=1e-9)
    cov = covariance_from_least_squares(result)
    np.testing.assert_allclose(cov, [[1.35, -0.45], [-0.45, 0.18]], rtol=1e-6)
    _, pcov = curve_fit(lambda xx, a, b: a + b * xx, x, y)
    np.testing.assert_allclose(cov, pcov, rtol=1e-6)


def test_least_squares_covariance_is_inf_when_a_parameter_is_undetermined():
    from modeling_engines.fit_params import covariance_from_least_squares
    x = np.linspace(0, 1, 10)
    y = 2 * x + np.random.default_rng(0).normal(0, 0.01, x.size)
    # only p0 + p1 is determined; exact Jacobian [x, x] has rank 1
    result = least_squares(lambda p: (p[0] + p[1]) * x - y, x0=[0.0, 0.0],
                           jac=lambda p: np.column_stack([x, x]))
    assert np.all(np.isinf(covariance_from_least_squares(result)))


def test_fit_record_is_json_and_flags_parameters_at_bounds():
    from modeling_engines.fit_params import describe_fit_quality, fit_record
    record = fit_record(["a", "b"], [0.0, 0.5], [[np.inf, 0], [0, 0.01]], [0.1, -0.1, 0.2],
                        lower=[0.0, -1.0], upper=[1.0, 1.0], method="test")
    json.dumps(record)
    assert record["stderr"] == [None, pytest.approx(0.1)]
    assert record["at_bound"] == ["a"]
    assert record["reduced_chi2"] == pytest.approx(0.06 / 1)
    text = describe_fit_quality(record)
    assert "At a bound" in text and "n/a" in text


# --------------------------------------------------------------------------
#  Dashboards
# --------------------------------------------------------------------------
TRUE_ABS = [True, 1.2, 2.5612, 0.0153, 0.2, 0.025, False, 0, 2.6, 0.03, 0.5, 0.01,
            -0.1, 0.4, 0.8, 2.8304, 0.02]


def synthetic_absorption(noise=0.002):
    from modeling_engines.absorption_fitter.math import evaluate_total_model
    x = np.linspace(2.3, 3.0, 400)
    y = evaluate_total_model(x, TRUE_ABS) + np.random.default_rng(0).normal(0, noise, x.size)
    return x, y


def _assert_fitted_with_errors(dashboard, row, true_value, scale):
    value, err = row["value"], row["stderr"]
    assert err is not None and 0 < err < 0.01
    assert abs(value - true_value) < 5 * err + 1e-4
    assert value != round(value / scale) * scale    # not quantised to the slider grid
    assert "±" in row["label"].text()


@pytest.mark.parametrize("module, cls", [
    ("modeling_engines.absorption_fitter.dashboard", "AbsorptionFitterDashboard"),
    ("modeling_engines.abs_temp_fitter_dashboard", "AbsorptionTempFitterDashboard"),
])
def test_absorption_dashboards_keep_exact_values_and_uncertainties(app, module, cls):
    import importlib
    Dashboard = getattr(importlib.import_module(module), cls)
    d = Dashboard()
    x, y = synthetic_absorption()
    d.x_data, d.y_data, d.metadata = x, y, {"name": "synthetic"}
    d.spin_min_e.setValue(x.min()); d.spin_max_e.setValue(x.max())
    d.p2_group.setChecked(False)
    d.execute_fit()
    d.save_timer.stop()

    text = d.lbl_results.text()
    assert "Fit complete" in text and "±" in text and "reduced χ²" in text
    _assert_fitted_with_errors(d, d.p1_cen, 2.5612, 0.001)
    _assert_fitted_with_errors(d, d.step_eg, 2.8304, 0.001)
    assert d.last_fit["n_points"] == 400

    d.save_parameters_to_session()
    key = "absorption_fitter_data" if "abs_temp" not in module else "abs_temp_fitter_data"
    saved = d.metadata["analysis_settings"][key]
    json.dumps(saved)
    keys = d.PARAM_KEYS
    assert saved["params"][2] == d.p1_cen["value"]                       # exact, not slider-rounded
    assert saved["param_errors"][keys.index("c1")] == d.p1_cen["stderr"]
    assert saved["param_errors"][keys.index("m")] is not None            # m was free
    assert saved["param_errors"][keys.index("a2")] is None               # peak 2 off: not fitted


def test_absorption_fitter_restores_values_and_errors(app):
    from modeling_engines.absorption_fitter.dashboard import AbsorptionFitterDashboard
    d = AbsorptionFitterDashboard()
    x, y = synthetic_absorption()
    md = {"name": "synthetic"}
    d.set_active_data(x, y, md)
    d.p2_group.setChecked(False)
    d.execute_fit()
    d.save_timer.stop()
    d.save_parameters_to_session()

    d2 = AbsorptionFitterDashboard()
    d2.set_active_data(x, y, md)
    d2.save_timer.stop()
    assert d2.p1_cen["value"] == d.p1_cen["value"]
    assert d2.p1_cen["stderr"] == d.p1_cen["stderr"]
    assert d2.last_fit == d.last_fit


def test_start_value_outside_bounds_gives_a_clear_message(app):
    from modeling_engines.absorption_fitter.dashboard import AbsorptionFitterDashboard
    d = AbsorptionFitterDashboard()
    x, y = synthetic_absorption()
    d.x_data, d.y_data, d.metadata = x, y, {"name": "synthetic"}
    d.spin_min_e.setValue(2.5); d.spin_max_e.setValue(3.0)
    d.set_val(d.p1_cen, 2.45)                 # center below the fit window
    d.execute_fit()
    d.save_timer.stop()
    text = d.lbl_results.text()
    assert "Peak 1 center (eV) = 2.45" in text
    assert "infeasible" not in text


@pytest.mark.parametrize("module, cls", [
    ("modeling_engines.absorption_fitter.dashboard", "AbsorptionFitterDashboard"),
    ("modeling_engines.abs_temp_fitter_dashboard", "AbsorptionTempFitterDashboard"),
])
def test_absorption_slider_minimums_are_inside_the_fit_bounds(app, module, cls):
    import importlib
    Dashboard = getattr(importlib.import_module(module), cls)
    d = Dashboard()
    bounds = d.fit_bounds(2.0, 3.0)
    for key, row in zip(d.PARAM_KEYS, d.param_rows()):
        if key in ("c1", "c2", "eg"):       # energy bounds follow the fit window
            continue
        lower = bounds[key][0]
        assert row["slider"].minimum() * row["scale"] >= lower - 1e-12, key


def test_ea_slider_minimums_are_inside_the_fit_bounds(app):
    from modeling_engines.ea_absorption_fitter.dashboard import EAAbsorptionFitterDashboard
    d = EAAbsorptionFitterDashboard()
    bounds = d.fit_bounds(2.0, 3.0)
    for section in d.bandgap_sections + d.exciton_sections:
        for key, row in section.items():
            if key == "group" or key in ("eg", "cen"):
                continue
            assert row["slider"].minimum() * row["scale"] >= bounds[key][0] - 1e-12, key


def synthetic_ea_absorption():
    from modeling_engines.ea_absorption_fitter.math import asymmetric_exciton, linear_bg, sigmoid_step
    x = np.linspace(2.3, 3.0, 400)
    y = (asymmetric_exciton(x, 1.2, 2.5612, 0.0153, 0.2, 0.0) + linear_bg(x, 0, 0.4)
         + sigmoid_step(x, 0.8, 2.8304, 0.02))
    return x, y + np.random.default_rng(1).normal(0, 0.002, x.size)


def test_ea_fitter_standard_fit_keeps_errors_through_save_and_undo(app):
    from modeling_engines.ea_absorption_fitter.dashboard import EAAbsorptionFitterDashboard
    x, y = synthetic_ea_absorption()
    md = {"name": "synthetic"}
    d = EAAbsorptionFitterDashboard()
    d.set_active_data(x, y, md)
    d.execute_fit()
    d.save_timer.stop()
    cen = d.exciton_sections[0]["cen"]
    _assert_fitted_with_errors(d, cen, 2.5612, 0.001)
    assert "Exciton 1 center (eV) = " in d.lbl_results.text()
    fitted = (cen["value"], cen["stderr"])

    d.save_parameters_to_session()
    saved = md["analysis_settings"]["ea_absorption_fitter_data"]
    json.dumps(saved)
    assert saved["params"]["excitons"][0]["errors"]["cen"] == fitted[1]
    assert saved["last_fit"]["names"][0].startswith("bandgap_0_")

    d2 = EAAbsorptionFitterDashboard()
    d2.set_active_data(x, y, md)
    d2.save_timer.stop()
    cen2 = d2.exciton_sections[0]["cen"]
    assert (cen2["value"], cen2["stderr"]) == fitted

    # a second fit then undo returns the first fit's values and errors
    d.toggle_plot_mode()
    d.ea_x_data, d.ea_y_data = x, np.gradient(y, x) * 0.01
    d.execute_global_fit()
    d.save_timer.stop()
    assert "Global optimization complete" in d.lbl_results.text()
    assert d.exciton_sections[0]["cen"]["stderr"] != fitted[1]
    d.undo_last_fit()
    d.save_timer.stop()
    assert (cen["value"], cen["stderr"]) == fitted


def test_ea_fitter_derivative_fit_reports_weight_errors(app):
    from modeling_engines.ea_absorption_fitter.dashboard import EAAbsorptionFitterDashboard
    x, y = synthetic_ea_absorption()
    d = EAAbsorptionFitterDashboard()
    d.set_active_data(x, y, {"name": "synthetic"})
    d.toggle_plot_mode()
    d.ea_x_data, d.ea_y_data = x, np.gradient(y, x) * 0.01
    d.execute_fit()
    d.save_timer.stop()
    assert "Derivative fit complete" in d.lbl_results.text()
    assert d.last_fit["names"][0] == "deriv_bandgap_0_0th"
    weight = d.deriv_section_controls[0]["scales"]["1st"]
    assert weight["stderr"] is not None


def test_ea_param_display_names():
    from modeling_engines.ea_absorption_fitter.dashboard import EAAbsorptionFitterDashboard as D
    assert D.param_display_name("bandgap_0_eg") == "Bandgap 1 E_g (eV)"
    assert D.param_display_name("exciton_1_cen") == "Exciton 2 center (eV)"
    assert D.param_display_name("deriv_exciton_0_2nd") == "Exciton 1 2nd-derivative weight"


# --------------------------------------------------------------------------
#  Tauc
# --------------------------------------------------------------------------
def test_tauc_fit_hand_calculated():
    # x = 1..4, y = 1, 3, 2, 4: slope 0.8, intercept 0.5, E_g = -0.625,
    # s² = 0.9, Sxx = 5, x̄ = 2.5:
    # σ² = (0.9/0.64)(1/4 + (2.5 + 0.625)²/5) = 1.40625 × 2.203125 = 3.09814453125
    from modeling_engines.tauc_fit_math import tauc_fit
    r = tauc_fit([1, 2, 3, 4], [1, 3, 2, 4])
    assert r["slope"] == pytest.approx(0.8)
    assert r["intercept"] == pytest.approx(0.5)
    assert r["eg"] == pytest.approx(-0.625)
    assert r["eg_err"] == pytest.approx(math.sqrt(3.09814453125))
    assert r["r2"] == pytest.approx(0.64)
    assert r["n"] == 4


def test_tauc_fit_rejects_negative_slope_and_too_few_points():
    from modeling_engines.tauc_fit_math import tauc_fit
    with pytest.raises(ValueError, match="slope"):
        tauc_fit([1, 2, 3], [3, 2, 1])
    with pytest.raises(ValueError, match="at least 3"):
        tauc_fit([1, 2], [1, 2])


def synthetic_tauc(n=60, noise=0.02, seed=3):
    """Zero below 2.0 eV, a straight edge y = 5 (E - 2.0) to 2.3 eV, then saturation."""
    e = np.linspace(1.8, 2.6, n)
    y = np.clip(5 * (e - 2.0), 0, 1.5) + np.random.default_rng(seed).normal(0, noise, n)
    return e, y


def test_auto_fit_picks_the_smallest_eg_uncertainty_window():
    from modeling_engines.tauc_fit_math import find_best_tauc_window, tauc_fit
    e, y = synthetic_tauc()
    best = find_best_tauc_window(e, y, min_points=10)
    assert best["n"] >= 10 and best["slope"] > 0

    # brute force with tauc_fit over every window
    brute = None
    for i in range(len(e)):
        for j in range(i + 10, len(e) + 1):
            try:
                r = tauc_fit(e[i:j], y[i:j])
            except ValueError:
                continue
            if brute is None or r["eg_err"] < brute[0]:
                brute = (r["eg_err"], i, j)
    assert (best["start"], best["stop"]) == brute[1:]
    assert best["eg_err"] == pytest.approx(brute[0])
    assert abs(best["eg"] - 2.0) < 3 * best["eg_err"] + 0.01
    assert 2.0 - 0.02 <= best["e_min"] and best["e_max"] <= 2.3 + 0.02   # on the straight edge


def test_auto_fit_needs_enough_points_and_a_rising_edge():
    from modeling_engines.tauc_fit_math import find_best_tauc_window
    with pytest.raises(ValueError, match="at least 10"):
        find_best_tauc_window(np.arange(5.0), np.arange(5.0))
    with pytest.raises(ValueError, match="positive slope"):
        find_best_tauc_window(np.linspace(1, 2, 20), np.linspace(2, 1, 20))


def test_format_eg():
    from modeling_engines.tauc_fit_math import format_eg
    assert format_eg({"eg": 2.41234, "eg_err": 0.0031}) == "E_g: 2.4123 ± 0.0031 eV"
    assert format_eg({"eg": 2.41234, "eg_err": float("nan")}) == "E_g: 2.412 eV"


def test_tauc_analyzer_auto_fit_shows_eg_with_uncertainty(app):
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "modeling_engines" / "tauc fit" / "tauc_analyzer.py"
    spec = importlib.util.spec_from_file_location("tauc_analyzer_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    w = module.TaucApp()
    e, y = synthetic_tauc()
    w.energy, w.absorbance = e, np.ones_like(e)
    w.wavelength = 1239.84193 / e
    w.update_plots()
    w.tauc_y = y                     # use the synthetic Tauc curve directly
    w.find_best_fit()
    assert "±" in w.bandgap_label.text() and w.last_fit["n"] >= 10
    assert w.spin_min.value() == pytest.approx(w.last_fit["e_min"], abs=1e-4)


# --------------------------------------------------------------------------
#  Exciton binding energy (uncertainties in meV) and FK notices
# --------------------------------------------------------------------------
def test_exciton_uncertainties_are_labelled_mev(app):
    from modeling_engines.Exciton_binding_energy_temperature import (
        CSV_HEADER, MEV_PER_EV, ScientificPlotter,
    )
    w = ScientificPlotter()
    headers = [w.data_table.horizontalHeaderItem(i).text() for i in range(5)]
    assert headers[2] == "dEg (meV)" and headers[4] == "dEex (meV)"
    assert "meV" in w.input_eg_err.placeholderText() and "meV" in w.input_ex_err.placeholderText()
    assert CSV_HEADER[2] == "Eg_err(meV)" and CSV_HEADER[4] == "Eex_err(meV)"
    assert MEV_PER_EV == 1000.0

    w.append_data(10, 1.52, 5.0, 1.48, 3.0)       # 5 meV, 3 meV
    w.cb_binding_energy.setChecked(True)          # redraws
    ax_main = w.figure.axes[0]
    # errorbar segments of the band-gap point span 1.52 ± 0.005 eV
    segs = [c for c in ax_main.collections if hasattr(c, "get_segments")]
    spans = sorted(float(np.ptp(np.asarray(s)[:, 1])) for c in segs for s in c.get_segments())
    assert spans == pytest.approx([0.006, 0.010])


def test_fk_tools_show_under_construction_notice(app):
    from modeling_engines.fk_modeling_dashboard import FKModelingDashboard
    from modeling_engines.ea_bandgap_gui import MainWindow
    for widget in (FKModelingDashboard(), MainWindow()):
        assert "under construction" in widget.lbl_under_construction.text().lower()


def test_k_analysis_peak_fit_keeps_its_covariance():
    from modeling_engines.k_analysis.k_analysis_peak_fit import fit_peak_profile
    x = np.linspace(-1, 1, 200)
    y = 2.0 * np.exp(-0.5 * (x / 0.2) ** 2) + 0.1 + np.random.default_rng(0).normal(0, 0.01, x.size)
    fit = fit_peak_profile(x, y, "gaussian")
    assert fit.covariance.shape == (4, 4)
    assert 0 < fit.width_err < 0.01
    assert abs(fit.width - 0.2) < 5 * fit.width_err
