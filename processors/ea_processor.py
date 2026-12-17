import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.signal import savgol_filter
from pathlib import Path
from processors.public.read_colton_files import read_data_simple, read_voltage_series_data
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
import processors.public.colton_math_functions as cmf
from utils.app_logger import logger # Import the global logger
from utils.project_manager import ProjectManager
from processors.base_processor import BaseProcessor
from utils.constants import nm_to_ev, ev_to_nm

# ──────────────────────────────────────────────────────────────────────────────
# Colorblind-friendly, high-contrast on white
# TRACE_COLORS = ["#1f4e79", "#c0392b", "#1a7a4a"] # No longer used, using colormap

class EAProcessor(BaseProcessor): 
    SMOOTH_WINDOW = 11   # must be odd
    SMOOTH_POLY   = 3
    OFFSET_STEP   = 1.0   # mOD units added per trace index when offset is on

    def __init__(self, parent_window):
        super().__init__(parent_window)

    # ── internal helpers ──────────────────────────────────────────────────────

    def _load_traces(self, json_data, settings=None):
        """Load traces from the current experiment JSON."""
        settings = settings or {}
        self.use_reader_settings(settings)
        data_files = json_data.get("data_files", {})
        tech = json_data.get("core", {}).get("technique", "")
        
        traces = []

        # 1. Load DC Transmission (Denominator for EA)
        dc_file = data_files.get("transmission_file")
        wl_dc, int_dc = self.load_raw_data(dc_file, priority=self.DC_COLUMN_PRIORITY)   # T = lock-in R
        if wl_dc is None:
            return []
        sigma_dc = self.noise_of(dc_file)

        def ea_sigma_or_none(x, t, sigma_x):
            # 1-sigma EA error (mOD) when both scans have a noise estimate
            if sigma_x is None or sigma_dc is None:
                return None
            return cmf.ea_sigma(x, t, sigma_x, sigma_dc)

        # 2. Load AC components (Voltage or Temperature series)
        scan_list = data_files.get("voltage_scans", []) or data_files.get("temperature_scans", [])
        
        # If no series list, fall back to sample_file
        if not scan_list and data_files.get("sample_file"):
            scan_list = [{"file": data_files.get("sample_file")}]

        # 2b. Lock-in phase: per file (default) or one angle for the series
        mode = self.phase_mode(settings)
        series_phased = {}
        series_angle_deg = None
        if mode == "Per series":
            files = [
                self.rel_path_str(e.get("file")) for e in scan_list
                if e.get("scan_type") != "Voltage Series" and self.rel_path_str(e.get("file"))
            ]
            if files:
                scans = [self.load_lock_in_xy(f) for f in files]
                angle = cmf.series_phase_angle([s["x"] for s in scans], [s["y"] for s in scans])
                series_angle_deg = float(np.degrees(angle))
                for f, s in zip(files, scans):
                    x_rot, y_rot = cmf.rotate_lock_in(s["x"], s["y"], angle)
                    series_phased[f] = (s["wavelengths"], x_rot, cmf.lock_in_noise(y_rot))
                logger.info(f"EA Voltage Series: one phase angle {series_angle_deg:.2f} deg for {len(files)} scans")
        file_angles = {}

        # 3. Process each AC trace into EA signal
        for entry in scan_list:
            rel_path = entry.get("file")
            if entry.get("scan_type") == "Voltage Series":
                if isinstance(rel_path, dict):
                    rel_path = rel_path.get("path") or rel_path.get("file")
                if not rel_path:
                    logger.warning("Skipping Oscope voltage-series entry without a file path.")
                    continue
                full_path = Path(rel_path)
                if not full_path.is_absolute():
                    full_path = Path(self.parent_window.base_dir) / full_path
                try:
                    voltage_data = read_voltage_series_data(str(full_path))
                except (OSError, ValueError):
                    logger.exception(f"Could not load Oscope voltage series from {full_path}")
                    continue

                for voltage, voltage_df in voltage_data.items():
                    wavelengths = voltage_df["Digikrom Spectr.:0 (?)"].to_numpy()
                    intensity = voltage_df["X (V) Phased"].to_numpy()
                    dc_interp = self.mask_zero_dc(
                        self.interp_scan(wavelengths, wl_dc, int_dc, "DC (transmission)", f"(EA Voltage Series, {voltage:g} V)"),
                        "(EA Voltage Series)",
                    )
                    ea_vals = cmf.EA(intensity, dc_interp)
                    sigma_x = cmf.lock_in_noise(voltage_df["Y (V) Phased"].to_numpy())
                    voltage_label = f"{voltage:g} V"
                    if settings.get("legend_label"):
                        voltage_label = f"{settings['legend_label'].strip()} ({voltage_label})"
                    angle_rad = voltage_df.attrs.get("phase_angle_rad")
                    traces.append({
                        "wavelengths": wavelengths,
                        "ea": ea_vals,
                        "label": voltage_label,
                        "value": voltage,
                        # one angle for the whole Oscope file
                        "phase_angle_deg": None if angle_rad is None else float(np.degrees(angle_rad)),
                        "ea_sigma": ea_sigma_or_none(intensity, dc_interp, sigma_x),
                    })
                continue

            # Determine label
            if settings.get("legend_label"):
                base_label = settings.get("legend_label").strip()
                if len(scan_list) > 1:
                    if "voltage" in entry:
                        label = f"{base_label} ({entry['voltage']} V)"
                    elif "temperature" in entry:
                        label = f"{base_label} ({entry['temperature']} K)"
                    else:
                        label = base_label
                else:
                    label = base_label
            else:
                if "voltage" in entry:
                    label = f"{entry['voltage']} V"
                elif "temperature" in entry:
                    label = f"{entry['temperature']} K"
                else:
                    label = "EA Trace"

            if mode == "Per series" and self.rel_path_str(rel_path) in series_phased:
                wl_ac, int_ac, sigma_x = series_phased[self.rel_path_str(rel_path)]
                angle_deg = series_angle_deg
            else:
                wl_ac, int_ac = self.load_raw_data(rel_path)
                angle_deg = self.phase_angle_deg(rel_path) if wl_ac is not None else None
                sigma_x = self.noise_of(rel_path) if wl_ac is not None else None
                file_angles[label] = angle_deg
            if wl_ac is not None:
                # Interpolate DC onto AC wavelengths
                int_dc_interp = self.mask_zero_dc(
                    self.interp_scan(wl_ac, wl_dc, int_dc, "DC (transmission)", f"(EA, {label})"),
                    "(EA Voltage Series)",
                )
                # EA in mOD: cmf.EA (equations at the top of colton_math_functions.py)
                ea_vals = cmf.EA(int_ac, int_dc_interp)
                
                # Extract numeric value for colormap mapping
                val = entry.get("voltage") or entry.get("temperature") or 0

                traces.append({
                    "wavelengths": wl_ac,
                    "ea": ea_vals,
                    "label": label,
                    "value": val,
                    "phase_angle_deg": angle_deg,
                    "ea_sigma": ea_sigma_or_none(int_ac, int_dc_interp, sigma_x),
                })

        self.check_phase_angles(file_angles, "(EA Voltage Series)")
        return traces

    def _process_trace(
        self, wl: np.ndarray, ea: np.ndarray, settings: dict, trace_idx: int,
    ):
        """
        Apply all active analysis options to one trace.
        Returns (x, y) arrays ready for ax.plot().
        """
        x = wl.copy()
        y = ea.copy()

        # Smooth the complete trace before applying wavelength boundaries.
        if settings.get("smooth_data"):
            win = int(settings.get("smooth_window", self.SMOOTH_WINDOW))
            poly = int(settings.get("smooth_poly", self.SMOOTH_POLY))
            if poly >= win:
                poly = win - 1

            if len(y) > win:
                y = savgol_filter(y, window_length=win, polyorder=poly)

        # 0. Wavelength Cutoff (nm)
        w_min = settings.get("min_wavelength", 0.0)
        w_max = settings.get("max_wavelength", 10000.0)
        mask = (x >= w_min) & (x <= w_max)
        x, y = x[mask], y[mask]

        if len(x) == 0:
            return x, y

        # 3. Flip Sign (Phase correction)
        if settings.get("flip_sign"):
            y = -y

        # 4. Normalize (before offset so scale is clean)
        if settings.get("normalize_to_peak"):
            finite = np.abs(y[np.isfinite(y)])  # NaN gaps must not disable normalising
            peak = finite.max() if finite.size else 0.0
            if peak > 0:
                y = y / peak

        # 4.5 Scaling Factor
        scaling = settings.get("scaling_factor", 1.0)
        y = y * scaling

        # 5. Vertical offset between traces
        if settings.get("offset_traces"):
            y = y + trace_idx * self.OFFSET_STEP

        # 6. Convert x to eV  (done last so x limits / labels are set once)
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
            
            use_ev = settings.get("convert_to_ev", False)
            lw = settings.get("line_width", kwargs.get("line_width", 1.5))

            if ax is None:
                ax = figure.add_subplot(111)

            # Title handling
            if settings.get("show_title", True):
                title = settings.get("plot_title", "")
                if title and title != "False":
                    ax.set_title(title, pad=15)

            tech = json_data.get("core", {}).get("technique", "")
            # Get colormap for plotting
            colormap_name = settings.get("colormap_name", "viridis")
            if settings.get("reverse_colormap", False):
                colormap_name += "_r"
            
            cmap = plt.get_cmap(colormap_name)

            # Load traces once for efficiency and color mapping
            traces = self._load_traces(json_data, settings)
            num_traces = len(traces)
            if num_traces == 0:
                return False

            # Determine values for the colorbar
            vals = [t.get("value", 0) for t in traces]
            max_val = max(vals) if vals else 0
            # Anchor 0 to the 0.1 color position and Max data to the 0.9 position.
            # This uses the high-contrast middle 80% of the colormap.
            vmin = -max_val / 8.0 if max_val > 0 else -1.0
            vmax = max_val * 1.125 if max_val > 0 else 1.0
            norm = plt.Normalize(vmin=vmin, vmax=vmax)

            # Add horizontal line at Y=0 if enabled
            if settings.get("show_zero_line"):
                ax.axhline(0, color='Black', linewidth=0.8, linestyle='solid', alpha=0.6, zorder=0)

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
                        # Apply unit conversion if necessary (input is now assumed eV)
                        plot_x = vx if use_ev else ev_to_nm(vx)
                        ax.axvline(
                            plot_x,
                            color=line.get("color", "black"),
                            linestyle='--',
                            linewidth=1.0, alpha=0.4, label=v_lbl, zorder=1
                        )

            ls = "--" if settings.get("dashed_line", False) else "-"
            alpha = settings.get("trace_alpha", 1.0)
            for idx, trace in enumerate(traces):
                x, y = self._process_trace(
                    trace["wavelengths"],
                    trace["ea"],
                    settings,
                    idx,
                )
                
                # Use physical value for color if a range exists, else fallback to index
                if vmin != vmax:
                    color = cmap(norm(trace.get("value", 0)))
                else:
                    color = cmap(idx / (num_traces - 1) if num_traces > 1 else 0.5)

                ax.plot(x, y, color=color, linewidth=lw, linestyle=ls, alpha=alpha)

            # Add slender vertical colorbar on the right if enabled
            if num_traces > 1 and vmin != vmax and settings.get("show_colorbar", True):
                sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
                # pad=0.02 pulls it closer, fraction=0.04 makes it thin, aspect=30 makes it tall
                cbar = figure.colorbar(sm, ax=ax, orientation='vertical', pad=0.02, fraction=0.04, aspect=30)
                # Limit the colorbar display to the actual data range [0, Max]
                cbar.ax.set_ylim(0, max_val)
                cb_label = "Voltage (V)" if "Voltage" in tech else "Temp (K)"
                cbar.set_label(cb_label, fontsize=9)
                cbar.ax.tick_params(labelsize=8)

            # Axis labels
            if use_ev:
                ax.set_xlabel("Photon Energy (eV)", labelpad=8)
                # eV data goes high→low from the conversion; invert so
                # energy increases left to right
                # ax.invert_xaxis()
            else:
                ax.set_xlabel("Wavelength (nm)", labelpad=8)

            if settings.get("normalize_to_peak"):
                ax.set_ylabel("Normalized EA (a.u.)", labelpad=8)
            else:
                ax.set_ylabel("Electroabsorption (mOD)", labelpad=8)

            # Legend
            handles, labels = ax.get_legend_handles_labels()
            if handles and kwargs.get("show_legend", settings.get("show_legend")):
                ax.legend(handles, labels, frameon=False, loc="upper right", fontsize=8)

            # Boxed spines (rcParams already mirrors ticks on all 4 sides)
            for spine in ax.spines.values():
                spine.set_linewidth(1.2)

            return True

        except Exception as e:
            logger.exception(f"EAProcessor.generate_plot error for path: {path}")
            return False

    def export_data(self, save_path: str, path=None) -> bool:
        """Exports the processed numerical data to a CSV file."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data)
            
            traces = self._load_traces(json_data, settings)
            if not traces:
                return False

            export_dict = {}
            use_ev = settings.get("convert_to_ev", False)
            x_label = "Energy (eV)" if use_ev else "Wavelength (nm)"
            
            # Prefix for Y columns based on normalization
            y_prefix = "Normalized EA (a.u.)" if settings.get("normalize_to_peak") else "Electroabsorption (mOD)"

            for i, trace in enumerate(traces):
                x, y = self._process_trace(trace["wavelengths"], trace["ea"], settings, i)
                
                # Only add the X column once
                if x_label not in export_dict:
                    export_dict[x_label] = x
                
                # Create a unique column name for this trace (e.g., "Electroabsorption (mOD) - 100V")
                col_name = f"{y_prefix} - {trace['label']}"
                export_dict[col_name] = y

            df = pd.DataFrame(export_dict)
            df.to_csv(save_path, index=False)
            return True
        except Exception:
            logger.exception(f"EAProcessor.export_data error for path: {path}")
            return False
