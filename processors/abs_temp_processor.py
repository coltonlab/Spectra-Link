import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import savgol_filter
from pathlib import Path
from processors.base_processor import BaseProcessor
from utils.app_logger import logger
import processors.public.colton_math_functions as cmf
from utils.constants import nm_to_ev, ev_to_nm

class ABSTempProcessor(BaseProcessor):
    SMOOTH_WINDOW = 11
    SMOOTH_POLY   = 3
    OFFSET_STEP   = 0.15

    def __init__(self, parent_window):
        super().__init__(parent_window)

    def _load_traces(self, json_data, settings=None):
        settings = settings or {}
        self.use_reader_settings(settings)
        data_files = json_data.get("data_files", {})
        traces = []
        
        # For Absorption, we prioritize the magnitude R (V) to ensure positive intensity
        abs_priority = ["R (V)", "X (V) Phased", "X (V) Phased Average", "Phased (V)", "X (V)"]

        # 1. Load Blank
        wl_b, int_b = self.load_raw_data(data_files.get("blank_file"), priority=abs_priority)
        if wl_b is None:
            raise ValueError(
                "ABS Temp Series needs a blank (I0) scan: the experiment has no blank file, or it could not be read."
            )


        # 2. Get Series
        scan_list = data_files.get("temperature_scans", []) or data_files.get("sample_scans", [])
        if not scan_list and data_files.get("sample_file"):
            scan_list = [{"file": data_files.get("sample_file")}]

        for entry in scan_list:
            rel_path = entry.get("file")
            temp = entry.get("temperature", 0)
            if settings.get("legend_label"):
                base_label = settings.get("legend_label").strip()
                if len(scan_list) > 1:
                    label = f"{base_label} ({temp} K)" if temp else base_label
                else:
                    label = base_label
            else:
                label = f"{temp} K" if temp else "Sample"
            
            wl_s, int_s = self.load_raw_data(rel_path, priority=abs_priority)
            if wl_s is None: continue # Skip this scan if data couldn't be loaded
            if wl_s is not None:
                # Interpolate blank onto sample wavelengths
                int_b_interp = self.interp_scan(wl_s, wl_b, int_b, "blank (I0)", f"(ABS Temp Series, {temp} K)")
                # Signals as measured (no absolute value): a negative point becomes a gap
                with np.errstate(divide="ignore", invalid="ignore"):
                    ratio = np.asarray(int_s, dtype=float) / int_b_interp
                abs_vals = self.absorbance_from_ratio(ratio, f"(ABS Temp Series, {temp} K)")
                sigma_s, sigma_b = self.noise_of(rel_path), self.noise_of(data_files.get("blank_file"))
                abs_sigma = (
                    cmf.absorbance_sigma(int_s, int_b_interp, sigma_s, sigma_b)
                    if sigma_s is not None and sigma_b is not None else None
                )
                
                traces.append({
                    "wavelengths": wl_s,
                    "absorbance": abs_vals,
                    "absorbance_sigma": abs_sigma,
                    "label": label,
                    "value": temp
                })
        return traces

    def _process_trace(self, wl, ab, settings, trace_idx):
        x, y = wl.copy(), ab.copy()

        if settings.get("smooth_data"):
            if len(y) > self.SMOOTH_WINDOW:
                y = savgol_filter(y, self.SMOOTH_WINDOW, self.SMOOTH_POLY)

        # Apply wavelength boundaries after smoothing to avoid edge artifacts.
        w_min = settings.get("min_wavelength", 0.0)
        w_max = settings.get("max_wavelength", 10000.0)
        mask = (x >= w_min) & (x <= w_max)
        x, y = x[mask], y[mask]

        if len(x) == 0:
            return x, y

        if settings.get("normalize_to_peak"):
            finite = np.abs(y[np.isfinite(y)])  # NaN gaps must not disable normalising
            peak = finite.max() if finite.size else 0.0
            if peak > 0: y /= peak

        # 4.5 Scaling Factor
        scaling = settings.get("scaling_factor", 1.0)
        y = y * scaling

        if settings.get("offset_traces"):
            y += trace_idx * self.OFFSET_STEP
        if settings.get("convert_to_ev"):
            x = nm_to_ev(x)
        return x, y

    def generate_plot(self, figure, ax=None, path=None, **kwargs) -> bool:
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data).copy()
            
            use_ev = settings.get("convert_to_ev", False)
            lw = settings.get("line_width", kwargs.get("line_width", 1.5))
            ax = ax or figure.add_subplot(111)

            if settings.get("show_title", True):
                title = settings.get("plot_title", "")
                if title and title != "False": ax.set_title(title, pad=15)

            colormap_name = settings.get("colormap_name", "viridis")
            if settings.get("reverse_colormap", False):
                colormap_name += "_r"
            cmap = plt.get_cmap(colormap_name)
            traces = self._load_traces(json_data, settings)
            num_traces = len(traces)
            if num_traces == 0:
                logger.warning(f"ABSTempProcessor: No traces loaded for {json_data.get('core',{}).get('experiment_name')}. Plotting skipped.")
                return False


            vals = [t.get("value", 0) for t in traces]
            max_val = max(vals) if vals else 0
            # Anchor 0 to the 0.1 color position and Max data to the 0.9 position.
            # This uses the high-contrast middle 80% of the colormap.
            vmin = -max_val / 8.0 if max_val > 0 else -1.0
            vmax = max_val * 1.125 if max_val > 0 else 1.0
            norm = plt.Normalize(vmin=vmin, vmax=vmax)

            # Zero Line & Vertical Lines
            if settings.get("show_zero_line"):
                ax.axhline(0, color='Black', linewidth=0.8, alpha=0.6, zorder=0)
            
            if settings.get("show_vertical_lines", True) and str(settings.get("show_vertical_lines", True)).lower() != 'false':
                v_lines = settings.get("vertical_lines") or []
                for line in (v_lines if isinstance(v_lines, list) else []):
                    # If individual line is toggled off in the list, don't plot it
                    if not line.get("show_legend", True):
                        continue
                    vx = line.get("x")
                    if vx and vx > 0:
                        plot_x = vx if use_ev else ev_to_nm(vx)
                        ax.axvline(
                            plot_x,
                            color=line.get("color", "black"),
                            linestyle='--',
                            linewidth=1.0,
                            alpha=0.4,
                            label=line.get("label", ""),
                        )

            ls = "--" if settings.get("dashed_line", False) else "-"
            alpha = settings.get("trace_alpha", 1.0)
            for idx, trace in enumerate(traces):
                x, y = self._process_trace(trace["wavelengths"], trace["absorbance"], settings, idx)
                color = cmap(norm(trace.get("value", 0))) if vmin != vmax else cmap(idx/num_traces if num_traces > 1 else 0.5)
                ax.plot(x, y, color=color, linewidth=lw, label=trace["label"], linestyle=ls, alpha=alpha)

            # Colorbar
            if num_traces > 1 and vmin != vmax and settings.get("show_colorbar", True):
                sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
                cbar = figure.colorbar(sm, ax=ax, orientation='vertical', pad=0.02, fraction=0.04, aspect=30)
                # Limit the colorbar display to the actual data range [0, Max]
                cbar.ax.set_ylim(0, max_val)
                cbar.set_label("Temp (K)", fontsize=9)
                cbar.ax.tick_params(labelsize=8)

            # Formatting
            ax.set_xlabel("Photon Energy (eV)" if use_ev else "Wavelength (nm)", labelpad=8)
            ax.set_ylabel("Normalized Absorbance (a.u.)" if settings.get("normalize_to_peak") else "Absorbance (O.D.)", labelpad=8)

            if kwargs.get("show_legend", settings.get("show_legend")):
                ax.legend(frameon=False, loc="upper right", fontsize=8)

            for spine in ax.spines.values(): spine.set_linewidth(1.2)
            return True
        except Exception as e:
            logger.exception(f"ABSTempProcessor error for path: {path}")
            self.last_error = str(e)  # shown by the Analysis tab
            return False

    def export_data(self, save_path: str, path=None) -> bool:
        """Export the processed absorbance traces (O.D., or a.u. if normalized) to CSV."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data)
            traces = self._load_traces(json_data, settings)
            if not traces:
                raise ValueError("No temperature scans could be loaded.")

            x_label = "Energy (eV)" if settings.get("convert_to_ev") else "Wavelength (nm)"
            y_label = "Normalized Absorbance (a.u.)" if settings.get("normalize_to_peak") else "Absorbance (O.D.)"
            processed = [
                (trace["label"], *self._process_trace(trace["wavelengths"], trace["absorbance"], settings, i))
                for i, trace in enumerate(traces)
            ]
            self._write_series_csv(save_path, x_label, y_label, processed)
            return True
        except Exception as e:
            logger.exception(f"ABSTempProcessor.export_data error for path: {path}")
            self.last_error = str(e)  # shown by the Analysis tab
            return False
