import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pyqtgraph as pg
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from modeling_engines.k_analysis.k_analysis_ui import build_k_analysis_ui
from modeling_engines.k_analysis.k_analysis_interactions import KAnalysisInteractionController
from modeling_engines.k_analysis.k_analysis_controller import KAnalysisAppController
from modeling_engines.k_analysis.k_analysis_fit import (
    baseline_power_law,
    fit_baseline_power_law,
    fit_pade_approximation,
    fit_power_law,
    pade_approximation,
)
from modeling_engines.k_analysis.k_analysis_peak_fit import fit_peak_profile


class KAnalysisUiRefactorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_build_k_analysis_ui_creates_core_widgets(self):
        widget = build_k_analysis_ui()

        self.assertIsNotNone(widget)
        self.assertTrue(hasattr(widget, "plot"))
        self.assertTrue(hasattr(widget, "results_log"))
        self.assertTrue(hasattr(widget, "btn_add_range"))
        self.assertTrue(hasattr(widget, "range_list_widget"))
        self.assertTrue(hasattr(widget, "btn_toggle_view"))
        self.assertTrue(widget.btn_equal_weights.isCheckable())
        self.assertFalse(widget.btn_equal_weights.isChecked())
        self.assertFalse(widget.chk_pade_fit.isChecked())
        self.assertFalse(widget.chk_linear_plot.isChecked())
        self.assertEqual(widget.peak_fit_combo.currentData(), "gaussian")
        self.assertEqual(widget.peak_fit_combo.count(), 3)
        self.assertTrue(hasattr(widget, "chk_show_fits"))
        self.assertTrue(hasattr(widget, "chk_show_cooks"))

    def test_interaction_controller_can_be_created(self):
        dummy_dashboard = type("DummyDashboard", (), {})()
        controller = KAnalysisInteractionController(dummy_dashboard)

        self.assertIsNotNone(controller)

    def test_app_controller_can_be_created(self):
        dummy_dashboard = type("DummyDashboard", (), {})()
        controller = KAnalysisAppController(dummy_dashboard)
        self.assertIsNotNone(controller)
        self.assertIs(dummy_dashboard, controller.dashboard)

    def test_baseline_power_law_recovers_k_and_n(self):
        v_off = -5.0
        v_on = np.array([95.0, 195.0, 295.0, 395.0])
        amplitudes = baseline_power_law(v_on, 0.003, 1.7, v_off)

        result = fit_baseline_power_law(v_on, amplitudes, v_off)

        self.assertAlmostEqual(result["K"], 0.003, places=5)
        self.assertAlmostEqual(result["n"], 1.7, places=5)

    def test_region_style_uses_transparent_fill_with_same_color(self):
        controller = KAnalysisInteractionController(None)
        region = pg.LinearRegionItem(values=(0.0, 1.0))
        color = QColor(255, 0, 0, 255)

        controller.set_region_style(region, color)

        self.assertEqual(region.brush.color().red(), 255)
        self.assertEqual(region.brush.color().green(), 0)
        self.assertEqual(region.brush.color().blue(), 0)
        self.assertEqual(region.brush.color().alpha(), 25)

    def test_power_law_fit_reports_exponent_and_uncertainty(self):
        voltages = np.array([100.0, 200.0, 300.0, 400.0])
        amplitudes = np.array([0.1, 0.4, 0.9, 1.6])

        result = fit_power_law(voltages, amplitudes)

        self.assertGreater(result["k"], 0.0)
        self.assertGreater(result["k_error"], 0.0)
        self.assertEqual(len(result["cooks_distance"]), len(voltages))

    def test_equal_weight_fit_uses_unweighted_log_log_regression(self):
        fields = np.array([1.0, 2.0, 3.0, 4.0])
        amplitudes = np.array([1.0, 2.0, 30.0, 5.0])

        weighted_result = fit_power_law(fields, amplitudes)
        equal_result = fit_power_law(fields, amplitudes, equal_weights=True)
        expected_slope = np.polyfit(
            np.log10(fields), np.log10(amplitudes), 1
        )[0]

        self.assertAlmostEqual(equal_result["k"], expected_slope)
        self.assertNotAlmostEqual(weighted_result["k"], equal_result["k"])

    def test_pade_fit_recovers_parameters_and_fitted_values(self):
        electric_fields = np.array([2.5, 0.5, 2.0, 1.0, 1.5])
        amplitudes = pade_approximation(electric_fields, 3.2e-2, 0.45)

        result = fit_pade_approximation(electric_fields, amplitudes)

        self.assertAlmostEqual(result["A"], 3.2e-2)
        self.assertAlmostEqual(result["B"], 0.45)
        expected = pade_approximation(electric_fields, result["A"], result["B"])
        np.testing.assert_allclose(result["fitted_amplitudes"], expected)
        self.assertEqual(len(result["studentized_res"]), len(electric_fields))

    def test_pade_linearized_coordinates_form_requested_line(self):
        electric_fields = np.array([0.5, 1.0, 1.5, 2.0])
        amplitude = pade_approximation(electric_fields, 0.2, 0.3)

        x = amplitude
        y = amplitude / electric_fields**2

        np.testing.assert_allclose(y, 0.2 - 0.3 * x)

    def test_pade_fit_reports_saturation_metrics(self):
        electric_fields = np.array([0.5, 1.0, 1.5, 2.0, 2.5])
        amplitudes = pade_approximation(electric_fields, 0.3, 0.4)

        result = fit_pade_approximation(electric_fields, amplitudes)

        saturation_amplitude = result["A"] / result["B"]
        saturation_field = 1.0 / np.sqrt(result["B"])
        self.assertAlmostEqual(saturation_amplitude, 0.75)
        self.assertAlmostEqual(saturation_field, 1.0 / np.sqrt(0.4))

    def test_voigt_peak_fit_recovers_synthetic_profile(self):
        from scipy.special import voigt_profile

        x = np.linspace(-2.0, 2.0, 101)
        expected = 1.4 * voigt_profile(x - 0.2, 0.35, 0.18) + 0.1

        result = fit_peak_profile(x, expected, "voigt")

        self.assertIsNotNone(result)
        np.testing.assert_allclose(result.evaluate(x), expected, rtol=1e-4, atol=1e-4)

    def test_skewed_gaussian_peak_fit_recovers_synthetic_profile(self):
        from scipy.special import erf

        x = np.linspace(-2.0, 2.0, 101)
        z = (x - 0.15) / 0.4
        expected = 0.8 * np.exp(-0.5 * z**2) * (
            1.0 + erf(1.7 * z / np.sqrt(2.0))
        ) + 0.05

        result = fit_peak_profile(x, expected, "skewed_gaussian")

        self.assertIsNotNone(result)
        np.testing.assert_allclose(result.evaluate(x), expected, rtol=1e-4, atol=1e-4)


if __name__ == "__main__":
    unittest.main()
