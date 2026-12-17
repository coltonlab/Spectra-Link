"""Fits use the measured quantity, not the plotted trace (review item 2).

The plot's display options (smoothing, normalising, scaling, offset, sign
flip) must not reach a fit; only the wavelength window does, and x is in eV.
"""

from __future__ import annotations

import pathlib
import re
from types import SimpleNamespace

import numpy as np
import pytest

from processors.fit_input import DISPLAY_ONLY_SETTINGS, fit_input

ROOT = pathlib.Path(__file__).resolve().parents[1]

ALL_DISPLAY_OPTIONS_ON = {
    "smooth_data": True,
    "smooth_window": 7,
    "smooth_poly": 2,
    "normalize_to_peak": True,
    "scaling_factor": 10.0,
    "offset_traces": True,
    "flip_sign": True,
    "convert_to_ev": False,
}


def _noisy_trace():
    rng = np.random.default_rng(0)
    wl = np.linspace(400.0, 800.0, 201)
    y = 3.0 * np.exp(-((wl - 550.0) / 20.0) ** 2) + rng.normal(0, 0.05, wl.size)
    return wl, y


def test_fit_input_ignores_every_display_option():
    wl, y = _noisy_trace()
    x_plain, y_plain = fit_input(wl, y, {})
    x_disp, y_disp = fit_input(wl, y, ALL_DISPLAY_OPTIONS_ON)
    np.testing.assert_array_equal(x_disp, x_plain)
    np.testing.assert_array_equal(y_disp, y_plain)
    np.testing.assert_array_equal(y_plain, y)  # values untouched
    assert set(ALL_DISPLAY_OPTIONS_ON) == set(DISPLAY_ONLY_SETTINGS)


def test_fit_input_applies_window_in_nm_and_returns_ev():
    wl = np.array([400.0, 500.0, 600.0, 700.0])
    y = np.array([1.0, 2.0, 3.0, 4.0])
    x, v = fit_input(wl, y, {"min_wavelength": 500.0, "max_wavelength": 600.0})
    # hand values: E = 1239.84193 / λ
    np.testing.assert_allclose(x, [2.47968386, 2.06640322], rtol=0, atol=1e-8)
    np.testing.assert_array_equal(v, [2.0, 3.0])


def test_fit_input_drops_points_a_fit_cannot_use():
    wl = np.array([400.0, 450.0, np.nan, 550.0, 0.0])
    y = np.array([1.0, np.nan, 3.0, 4.0, 5.0])
    x, v = fit_input(wl, y, {})
    np.testing.assert_array_equal(v, [1.0, 4.0])
    assert np.all(np.isfinite(x))


def test_fit_input_rejects_malformed_input():
    with pytest.raises(ValueError, match="wavelengths but"):
        fit_input([400.0, 500.0], [1.0], {})
    with pytest.raises(ValueError, match="window is empty"):
        fit_input([400.0], [1.0], {"min_wavelength": 600.0, "max_wavelength": 500.0})


def test_k_analysis_peaks_are_measured_amplitudes():
    """With every display option on, K-analysis still sees the raw EA amplitudes."""
    from modeling_engines.k_analysis.k_analysis_analysis import perform_k_analysis

    wl = np.linspace(450.0, 650.0, 101)
    shape = np.exp(-((wl - 550.0) / 15.0) ** 2)
    voltages = [100.0, 200.0, 300.0, 400.0]
    traces = [
        {"wavelengths": wl, "ea": 1e-5 * v**2 * shape, "value": v, "label": f"{v} V"}
        for v in voltages
    ]
    added = []
    results = perform_k_analysis(
        traces=traces,
        metadata={"core": {"technique": "EA Voltage Series"}, "analysis_settings": ALL_DISPLAY_OPTIONS_ON},
        parent_window=None,
        regions=[SimpleNamespace(getRegion=lambda: (2.0, 2.6))],
        range_list_widget=SimpleNamespace(item=lambda i: None, addItem=added.append),
        results_log=[],
        current_view="ea",
        plot=None,
        update_view_callback=lambda: None,
        save_ranges_callback=lambda: None,
        k_results=[],
        show_fits_checkbox=None,
        fit_gaussian_fn=lambda x, y: None,  # use the data maximum directly
    )
    assert len(results) == 1
    expected = [1e-5 * v**2 * shape.max() for v in voltages]
    np.testing.assert_allclose(results[0]["peaks"], expected, rtol=1e-12)
    assert results[0]["n"] == pytest.approx(2.0, abs=1e-6)


def test_abs_temp_fitter_loads_unprocessed_traces(monkeypatch):
    from modeling_engines.abs_temp_fitter_dashboard import AbsorptionTempFitterDashboard
    from processors.abs_temp_processor import ABSTempProcessor

    wl, y = _noisy_trace()
    monkeypatch.setattr(
        ABSTempProcessor, "_load_traces",
        lambda self, md, settings=None: [{"wavelengths": wl, "absorbance": y, "label": "10 K", "value": 10}],
    )
    fake_self = SimpleNamespace(parent_window=None)
    md = {"analysis_settings": dict(ALL_DISPLAY_OPTIONS_ON, min_wavelength=500.0, max_wavelength=600.0)}
    traces = AbsorptionTempFitterDashboard._load_all_traces(fake_self, md)
    x_ref, y_ref = fit_input(wl, y, {"min_wavelength": 500.0, "max_wavelength": 600.0})
    assert len(traces) == 1
    np.testing.assert_array_equal(traces[0]["x"], x_ref)
    np.testing.assert_array_equal(traces[0]["y"], y_ref)


FIT_CODE = [
    "modeling_engines",
    "ui/modeling_tab.py",
]


def test_no_fit_code_uses_the_display_pipeline():
    """Fit dashboards must not call a processor's _process_trace (display only)."""
    offenders = []
    for entry in FIT_CODE:
        path = ROOT / entry
        files = [path] if path.is_file() else sorted(path.rglob("*.py"))
        for f in files:
            text = f.read_text(encoding="utf-8")
            if re.search(r"\._process_trace\(", text):
                offenders.append(str(f.relative_to(ROOT)))
    assert offenders == []
