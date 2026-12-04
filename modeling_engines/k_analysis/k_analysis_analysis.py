from __future__ import annotations

import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from modeling_engines.k_analysis.k_analysis_fit import (
    fit_baseline_power_law,
    baseline_power_law,
    fit_pade_approximation,
    fit_power_law,
    pade_approximation,
    power_law,
)
from modeling_engines.k_analysis.k_analysis_peak_fit import fit_peak_profile

def fit_gaussian(x_slice, y_slice):
    fit = fit_peak_profile(x_slice, y_slice, "gaussian")
    return fit.parameters if fit is not None else None


def _format_k_value(k, k_error=None):
    if k_error is None or not np.isfinite(k_error):
        return f"{k:.3f}"
    return f"{k:.3f} ± {k_error:.3f}"


def perform_k_analysis(traces, metadata, parent_window, regions, range_list_widget, results_log, current_view, plot, update_view_callback, save_ranges_callback, k_results, show_fits_checkbox, region_curve_filters=None, fit_gaussian_fn=fit_gaussian, show_studentized_res=False, field_divisor=5.0, equal_weights=False, pade_fit=False, peak_fit_type="gaussian", linear_plot=False, v_off=0.0, V_off=None, polarity_sign=1, delta_V=None):
    k_results.clear()
    results_log.clear()

    if not traces:
        return k_results

    try:
        from processors.factory import get_processor
    except (ImportError, ModuleNotFoundError):
        from processors.factory import get_processor

    processor = get_processor(metadata.get("core", {}).get("technique"), parent_window)
    settings = metadata.get("analysis_settings", {})
    baseline_voltage = float(V_off if V_off is not None else v_off)
    if not np.isfinite(baseline_voltage):
        raise ValueError("V_off must be a finite number.")
    if not np.isfinite(field_divisor) or field_divisor <= 0:
        raise ValueError("The voltage-to-field divisor must be a positive finite number.")

    for idx, region in enumerate(regions):
        min_x, max_x = region.getRegion()
        voltages = []
        applied_voltages = []
        peaks = []
        peak_errors = []

        if region_curve_filters is not None and idx < len(region_curve_filters):
            allowed_indices = region_curve_filters[idx]
        else:
            allowed_indices = None

        for i, raw_trace in enumerate(traces):
            if allowed_indices is not None and i not in allowed_indices:
                continue
            x, y = processor._process_trace(raw_trace["wavelengths"], raw_trace["ea"], settings, i)
            mask = (x >= min_x) & (x <= max_x)
            if np.any(mask):
                delta_v = float(delta_V if delta_V is not None else raw_trace.get("value", 0))
                voltages.append(delta_v)
                applied_voltages.append(baseline_voltage + (polarity_sign * delta_v))
                x_slice = x[mask]
                y_slice = y[mask]
                if peak_fit_type == "gaussian":
                    popt = fit_gaussian_fn(x_slice, y_slice)
                    if popt is not None:
                        amplitude, center, sigma, baseline = popt
                        fit_y = (
                            amplitude
                            * np.exp(-((x_slice - center) ** 2) / (2 * sigma**2))
                            + baseline
                        )
                        peaks.append(np.max(np.abs(fit_y)))
                        peak_errors.append(max(float(abs(sigma)), 1e-6))
                    else:
                        peaks.append(np.max(np.abs(y_slice)))
                        peak_errors.append(1e-3)
                else:
                    peak_fit = fit_peak_profile(x_slice, y_slice, peak_fit_type)
                    if peak_fit is not None:
                        peaks.append(np.max(np.abs(peak_fit.evaluate(x_slice))))
                        peak_errors.append(max(peak_fit.width, 1e-6))
                    else:
                        peaks.append(np.max(np.abs(y_slice)))
                        peak_errors.append(1e-3)

        v_arr = np.array(voltages)
        v_on_arr = np.array(applied_voltages)
        p_arr = np.array(peaks)

        mask = (
            np.isfinite(v_arr)
            & np.isfinite(p_arr)
            & np.isfinite(v_on_arr)
            & (v_on_arr >= 0)
            & (v_on_arr > baseline_voltage)
            & (p_arr > 0)
        )
        if np.sum(mask) >= 3:
            try:
                fit_result = fit_baseline_power_law(
                    v_on_arr[mask],
                    p_arr[mask],
                    baseline_voltage,
                    equal_weights=equal_weights,
                )
            except Exception as exc:
                fit_result = {"fitted_amplitudes": np.array([]), "studentized_res": np.array([])}
                fit_result.update({"K": np.nan, "n": np.nan, "n_error": np.nan})
                results_log.append(f"Range {idx + 1}: Power-law fit failed: {exc}")

            K = fit_result.get("K", np.nan)
            n = fit_result.get("n", np.nan)
            n_error = fit_result.get("n_error", np.nan)
            k_results.append(
                {
                    "id": idx,
                    "min_x": min_x,
                    "max_x": max_x,
                    "K": K,
                    "n": n,
                    "n_error": n_error,
                    "voltages": v_arr[mask],
                    "v_on": v_on_arr[mask],
                    "v_off": baseline_voltage,
                    "peaks": p_arr[mask],
                    "fitted_amplitudes": fit_result.get("fitted_amplitudes", np.array([])),
                    "studentized_res": fit_result.get("studentized_res", np.array([])),
                    "fit_type": "power",
                }
            )

            n_label = f"{n:.6g}"
            if np.isfinite(n_error):
                n_label += f" +/- {n_error:.3g}"
            fit_label = f"K={K:.6g}, n={n_label}"
            range_fit_label = fit_label
            log_fit_label = f"<b>K = {K:.6g}, n = {n_label}</b>"
            print(f"Range {idx + 1}: K={K:.12g}, n={n:.12g}")
            item = range_list_widget.item(idx)
            if item:
                item.setText(f"Range {idx + 1}: {min_x:.2f}-{max_x:.2f} eV ({range_fit_label})")
            else:
                range_list_widget.addItem(f"Range {idx + 1}: {min_x:.2f}-{max_x:.2f} eV ({range_fit_label})")
            results_log.append(f"Range {idx + 1} ({min_x:.2f}-{max_x:.2f} eV): {log_fit_label}")
        else:
            results_log.append(f"Range {idx + 1} ({min_x:.2f}-{max_x:.2f} eV): Not enough data points for fit.")
        results_log.append("-" * 20)

    if current_view == "k-plot" and k_results:
        plot.clear()
        for result in k_results:
            color_idx = result["id"] % 10
            plot_color = pg.intColor(color_idx, 10)
            plot_x = result["v_on"]
            plot_y = result["peaks"]
            plot.plot(
                plot_x,
                plot_y,
                pen=None,
                symbol="o",
                symbolBrush=plot_color,
                name=f"Data R{result['id'] + 1}",
            )

            if show_studentized_res:
                for x_val, y_val, d_val in zip(plot_x, plot_y, result["studentized_res"]):
                    if not np.isfinite(d_val):
                        continue
                    label = pg.TextItem(text=f"D={d_val:.2f}", color=plot_color, anchor=(0.5, 1.0))
                    label.setPos(float(x_val), float(y_val))
                    plot.addItem(label)

            fit_x = np.linspace(
                np.min(result["v_on"]),
                np.max(result["v_on"]),
                200,
            )
            fit_y = baseline_power_law(
                fit_x,
                result["K"],
                result["n"],
                result["v_off"],
            )
            fit_name = f"Fit R{result['id'] + 1} (K={result['K']:.3g}, n={result['n']:.3g})"
            plot.plot(fit_x, fit_y, pen=pg.mkPen(plot_color, width=2), name=fit_name)
    elif current_view == "spectrum":
        update_view_callback()

    save_ranges_callback()
    return k_results
