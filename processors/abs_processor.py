import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.signal import savgol_filter
from pathlib import Path
from utils.project_manager import ProjectManager
from utils.app_logger import logger # Import the global logger
from processors.base_processor import BaseProcessor
from utils.constants import nm_to_ev, ev_to_nm

# ──────────────────────────────────────────────────────────────────────────────
# Colorblind-friendly, high-contrast on white
PRIMARY_TRACE_COLOR = "#1f4e79"  # Standard dark blue for single absorption plots

class ABSProcessor(BaseProcessor):
    SMOOTH_WINDOW = 11   # must be odd
    SMOOTH_POLY   = 3
    OFFSET_STEP   = 0.15  # O.D. units added per trace index when offset is on

    def __init__(self, parent_window):
        super().__init__(parent_window)

    # ── internal helpers ──────────────────────────────────────────────────────

    def _load_traces(self, json_data, json_path=None, settings=None):
        """Load traces from the current experiment JSON."""
        settings = settings or {}
        data_files = json_data.get("data_files", {})
        
        # Extract the "Global Sample Name" from the experiment's folder structure
        # Structure: .../SpectraLink_Data/Collaborator/SampleName/JSON/Experiment.json
        target_path = json_path or self.data_path
        
        default_label = Path(target_path).parent.parent.name if target_path else "Sample"
        label = settings.get("legend_label", "").strip()
        if not label:
            label = default_label
        
        # For Absorption, we prioritize the magnitude R (V) to ensure positive intensity
        abs_priority = ["R (V)", "X (V) Phased", "X (V) Phased Average", "Phased (V)", "X (V)"]

        traces = []

        # 1. Load Blank/Baseline
        wl_b, int_b = self.load_raw_data(data_files.get("blank_file"), priority=abs_priority)

        # 2. Identify Sample Trace
        samples = [(data_files.get("sample_file"), label)]

        # 3. Process each sample into Absorbance
        for rel_path, label in samples:
            wl_s, int_s = self.load_raw_data(rel_path, priority=abs_priority)
            if wl_s is not None:
                abs_vals = self._calculate_absorbance(wl_s, int_s, wl_b, int_b)
                traces.append({
                    "wavelengths": wl_s,
                    "absorbance": abs_vals,
                    "label": label
                })

        return traces

    def _calculate_absorbance(self, wl_s, int_s, wl_b, int_b):
        """Absorbance A = -log10(V_sample / V_blank) in OD (cmf.absorbance_from_ratio).

        The blank is interpolated onto the sample wavelengths. A blank is
        required: without one, -log10(V_sample) depends on the detector gain
        and is not an absorbance. Signals are used as measured (no absolute
        value), so a negative point becomes a gap.
        """
        if wl_s is None or int_s is None:
            return None
        if wl_b is None or int_b is None:
            raise ValueError(
                "Absorption needs a blank (I0) scan: the experiment has no blank file, or it could not be read."
            )

        i0 = np.interp(wl_s, wl_b, int_b)
        with np.errstate(divide='ignore', invalid='ignore'):
            ratio = np.asarray(int_s, dtype=float) / i0
        return self.absorbance_from_ratio(ratio, "(Absorption)")

    def _process_trace(
        self,
        wl: np.ndarray,
        ab: np.ndarray,
        settings: dict,
        trace_idx: int,
    ):
        """
        Apply all active analysis options to one trace.
        Returns (x, y) arrays ready for ax.plot().
        """
        x = wl.copy()
        y = ab.copy()

        # Smooth the complete trace before applying wavelength boundaries.
        if settings.get("smooth_data"):
            win = int(settings.get("smooth_window", self.SMOOTH_WINDOW))
            poly = int(settings.get("smooth_poly", self.SMOOTH_POLY))

            # Savitzky-Golay requirements: win > poly
            if poly >= win:
                poly = win - 1

            if len(y) > win:
                y = savgol_filter(y, window_length=win, polyorder=poly)

        # 0. Wavelength Cutoff (nm)
        w_min = settings.get("min_wavelength", 0.0)
        w_max = settings.get("max_wavelength", 10000.0)
        mask = (x >= w_min) & (x <= w_max)
        x = x[mask]
        y = y[mask]

        if len(x) == 0:
            return x, y

        # 3. Normalize (before offset so scale is clean)
        if settings.get("normalize_to_peak"):
            finite = np.abs(y[np.isfinite(y)])  # NaN gaps must not disable normalising
            peak = finite.max() if finite.size else 0.0
            if peak > 0:
                y = y / peak

        # 3.5 Scaling Factor
        scaling = settings.get("scaling_factor", 1.0)
        y = y * scaling

        # 4. Vertical offset between traces
        if settings.get("offset_traces"):
            y = y + trace_idx * self.OFFSET_STEP

        # 5. Convert x to eV  (done last so x limits / labels are set once)
        if settings.get("convert_to_ev"):
            with np.errstate(divide="ignore", invalid="ignore"):
                x = nm_to_ev(x)

        return x, y

    # ── main entry point ──────────────────────────────────────────────────────

    def generate_plot(self, figure, ax=None, path=None, **kwargs) -> bool:
        """Draw all traces onto *figure* according to the current settings."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data).copy() # Copy to avoid mutating original
            json_path = path or self.data_path

            if ax is None:
                ax = figure.add_subplot(111)

            use_ev = settings.get("convert_to_ev", False)

            # Title handling
            if settings.get("show_title", True):
                title = settings.get("plot_title", "")
                if title and title != "False":
                    ax.set_title(title, pad=15)
            
            traces = self._load_traces(json_data, json_path, settings)
            if not traces:
                return False

            # Add vertical reference lines if configured
            if settings.get("show_vertical_lines", True) and str(settings.get("show_vertical_lines", True)).lower() != 'false':
                v_lines = settings.get("vertical_lines") or []
                for line in (v_lines if isinstance(v_lines, list) else []):
                    # Only plot if the individual line's toggle is active
                    if not line.get("show_legend", True):
                        continue
                        
                    vx = line.get("x")
                    v_lbl = line.get("label", "")
                    if vx is not None and vx > 0:
                        # Apply unit conversion if necessary (input is assumed eV)
                        plot_x = vx if use_ev else ev_to_nm(vx)
                        ax.axvline(
                            plot_x,
                            color=line.get("color", "black"),
                            linestyle='--',
                            linewidth=1.0, alpha=0.4, label=v_lbl, zorder=1
                        )

            trace = traces[0]
            x, y = self._process_trace(trace["wavelengths"], trace["absorbance"], settings, 0)

            lw = settings.get("line_width", kwargs.get("line_width", 1.5))
            ls = "--" if settings.get("dashed_line", False) else "-"
            # Use color from analysis settings if defined, else default blue
            color = settings.get("trace_color", PRIMARY_TRACE_COLOR)
            alpha = settings.get("trace_alpha", 1.0)
            ax.plot(x, y, color=color, linewidth=lw, label=trace["label"], linestyle=ls, alpha=alpha)

            # Axis labels
            if use_ev:
                ax.set_xlabel("Photon Energy (eV)", labelpad=8)
                # eV data goes high→low from the conversion; invert so
                # energy increases left to right
                # ax.invert_xaxis()
            else:
                ax.set_xlabel("Wavelength (nm)", labelpad=8)

            if settings.get("normalize_to_peak"):
                ax.set_ylabel("Normalized Absorbance (a.u.)", labelpad=8)
            else:
                ax.set_ylabel("Absorbance (O.D.)", labelpad=8)

            # Legend
            # Respect global override for showing individual legends (Option 3)
            if kwargs.get("show_legend", settings.get("show_legend")):
                ax.legend(frameon=False, loc="upper right", fontsize=8)

            # Boxed spines (rcParams already mirrors ticks on all 4 sides)
            for spine in ax.spines.values():
                spine.set_linewidth(1.2)

            return True

        except Exception as e:
            logger.exception(f"ABSProcessor.generate_plot error for path: {path}")
            self.last_error = str(e)  # shown by the Analysis tab
            return False

    def export_data(self, save_path: str, path=None) -> bool:
        """Exports the processed data to a CSV file using pandas."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data)
            json_path = path or self.data_path
            
            traces = self._load_traces(json_data, json_path, settings)
            if not traces:
                return False

            export_dict = {}
            for i, trace in enumerate(traces):
                x, y = self._process_trace(trace["wavelengths"], trace["absorbance"], settings, i)
                
                x_label = "Energy (eV)" if settings.get("convert_to_ev") else "Wavelength (nm)"
                y_label = f"Absorption (OD)"
                if settings.get("normalize_to_peak"):
                    y_label = f"Normalized Absorption (a.u.)"

                # Add columns to dictionary
                if x_label not in export_dict:
                    export_dict[x_label] = x
                export_dict[y_label] = y

            df = pd.DataFrame(export_dict)
            df.to_csv(save_path, index=False)
            return True
        except Exception:
            logger.exception(f"ABSProcessor.export_data error for path: {path}")
            return False

# if __name__ == "__main__":
#     # This block allows you to test the processor without running the main UI.
#     class MockWindow:
#         def __init__(self):
#             # Set this to your project root or data root
#             self.base_dir = Path(__file__).parent.parent
            
#             # Example JSON structure as if it were loaded from DiscoveryTab
#             self.current_exp_json = {
#                 "core": {"technique": "Absorption"},
#                 "data_files": {
#                     "blank_file": "Data\\2026-05-06\\Blank Sample A 295K.xls",   # Replace with a real relative path to test
#                     "sample_file": "Data\\2026-05-06\\Transmission Sample A 16K.xls",  # Replace with a real relative path to test
#                 },
#                 "analysis_settings": {
#                     "smooth_data": True,
#                     "show_legend": True,
#                     "convert_to_ev": False
#                 }
#             }
#         def save_current_json(self): pass

#     # Create dummy data if no files provided
#     win = MockWindow()
#     processor = ABSProcessor(win)

#     fig = plt.figure(figsize=(6, 5))
#     success = processor.generate_plot(fig)
    
#     if success:
#         plt.show()
