import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import savgol_filter
import processors.public.colton_math_functions as cmf
from utils.project_manager import ProjectManager
from processors.base_processor import BaseProcessor

class EAProcessor(BaseProcessor): 
    SMOOTH_WINDOW = 11   # must be odd
    SMOOTH_POLY   = 3
    OFFSET_STEP   = 1.0   # mOD units added per trace index when offset is on

    def __init__(self, parent_window):
        super().__init__(parent_window)

    # ── internal helpers ──────────────────────────────────────────────────────

    def _load_data(self, rel_path):
        """Helper wrapper for BaseProcessor.load_raw_data with EA-specific logic."""
        wl, intensity = self.load_raw_data(rel_path)
        return wl, intensity

    def _load_traces(self):
        """Load traces from the current experiment JSON."""
        json_data = ProjectManager.Session.get_data()
        data_files = json_data.get("data_files", {})
        tech = json_data.get("core", {}).get("technique", "")
        
        traces = []

        # 1. Load DC Transmission (Denominator for EA)
        dc_file = data_files.get("transmission_file")
        wl_dc, int_dc = self._load_data(dc_file)
        if wl_dc is None:
            return []

        # 2. Load AC components (Voltage or Temperature series)
        scan_list = data_files.get("voltage_scans", []) or data_files.get("temperature_scans", [])
        
        # If no series list, fall back to sample_file
        if not scan_list and data_files.get("sample_file"):
            scan_list = [{"file": data_files.get("sample_file")}]

        # 3. Process each AC trace into EA signal
        for entry in scan_list:
            rel_path = entry.get("file")
            # Determine label
            if "voltage" in entry:
                label = f"{entry['voltage']} V"
            elif "temperature" in entry:
                label = f"{entry['temperature']} K"
            else:
                label = "EA Trace"

            wl_ac, int_ac = self._load_data(rel_path)
            if wl_ac is not None:
                # Interpolate DC onto AC wavelengths
                int_dc_interp = np.interp(wl_ac, wl_dc, int_dc)
                # Use public math function: EA = -log(1 + AC/DC) * 1000
                ea_vals = cmf.EA(int_ac, int_dc_interp)
                
                # Extract numeric value for colormap mapping
                val = entry.get("voltage") or entry.get("temperature") or 0

                traces.append({
                    "wavelengths": wl_ac,
                    "ea": ea_vals,
                    "label": label,
                    "value": val
                })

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

        # 1. Smooth
        if settings.get("smooth_data"):
            win = self.SMOOTH_WINDOW
            if len(y) > win:
                y = savgol_filter(y, window_length=win, polyorder=self.SMOOTH_POLY)

        # 3. Flip Sign (Phase correction)
        if settings.get("flip_sign"):
            y = -y

        # 4. Normalize (before offset so scale is clean)
        if settings.get("normalize_to_peak"):
            peak = np.max(np.abs(y))
            if peak > 0:
                y = y / peak

        # 5. Vertical offset between traces
        if settings.get("offset_traces"):
            y = y + trace_idx * self.OFFSET_STEP

        # 6. Convert x to eV  (done last so x limits / labels are set once)
        if settings.get("convert_to_ev"):
            with np.errstate(divide="ignore", invalid="ignore"):
                x = np.where(x > 0, 1240.0 / x, np.nan)

        return x, y

    # ── main entry point ──────────────────────────────────────────────────────

    def generate_plot(self, figure) -> bool:
        """Draw all traces onto *figure* according to the current settings."""
        try:
            settings = self.get_settings()
            ax = figure.add_subplot(111)

            use_ev = settings.get("convert_to_ev", False)

            # Get sample and experiment names for the title
            json_data = ProjectManager.Session.get_data()
            json_path = ProjectManager.Session.get_path()
            tech = json_data.get("core", {}).get("technique", "")
            if json_path:
                sample_name = json_path.parent.parent.name
            else:
                sample_name = json_data.get("core", {}).get("sample_name", "Unknown Sample")
            experiment_name = json_data.get("core", {}).get("experiment_name", "Unknown Experiment")
            ax.set_title(f"{sample_name} - {experiment_name}", pad=15)

            # Get colormap for plotting
            colormap_name = settings.get("colormap_name", "viridis") # Default to 'viridis'
            cmap = plt.get_cmap(colormap_name)

            # Lazy-load physics traces into memory
            if self._raw_traces is None:
                self._raw_traces = self._load_traces()
            
            num_traces = len(self._raw_traces)
            if num_traces == 0:
                return False

            vals = [t.get("value", 0) for t in self._raw_traces]
            vmin, vmax = min(vals), max(vals)
            norm = plt.Normalize(vmin=vmin, vmax=vmax)
            for idx, trace in enumerate(self._raw_traces):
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

                ax.plot(x, y, color=color, linewidth=1.5, label=trace["label"])

            # Add slender vertical colorbar on the right if enabled
            if num_traces > 1 and vmin != vmax and settings.get("show_colorbar", True):
                sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
                # pad=0.02 pulls it closer, fraction=0.04 makes it thin, aspect=30 makes it tall
                cbar = figure.colorbar(sm, ax=ax, orientation='vertical', pad=0.02, fraction=0.04, aspect=30)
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
            if settings.get("show_legend"):
                ax.legend(frameon=False, loc="upper right")

            # Boxed spines (rcParams already mirrors ticks on all 4 sides)
            for spine in ax.spines.values():
                spine.set_linewidth(1.2)

            return True

        except Exception as e:
            print(f"EAProcessor.generate_plot error: {e}")
            return False








    # ── publication export ────────────────────────────────────────────────────
    def save_fixed_plot(self, figure, file_path: str):
        """
        Re-draws the figure at strict journal dimensions and saves.
        Single-column width = 3.5 in  |  height = 2.8 in  (4:3 ratio)
        """
        orig_size = figure.get_size_inches()
        figure.set_size_inches(3.5, 2.8)
        plt.rcParams["font.size"] = 8

        figure.savefig(
            file_path, dpi=600, bbox_inches="tight", facecolor="white"
        )

        # Restore UI state
        figure.set_size_inches(orig_size)
        plt.rcParams["font.size"] = 10
