import numpy as np
import pandas as pd
from scipy.signal import savgol_filter
from pathlib import Path

import processors.public.colton_math_functions as cmf
from processors.base_processor import BaseProcessor
from utils.app_logger import logger
from utils.constants import nm_to_ev, ev_to_nm


PRIMARY_TRACE_COLOR = "#1f4e79"


class CDProcessor(BaseProcessor):
    SMOOTH_WINDOW = 11
    SMOOTH_POLY = 3
    OFFSET_STEP = 0.15

    def __init__(self, parent_window):
        super().__init__(parent_window)

    def _load_traces(self, json_data, json_path=None, settings=None):
        """Load the Trans (DC) and CD (AC) files and calculate CD traces."""
        settings = settings or {}
        self.use_reader_settings(settings)
        data_files = json_data.get("data_files", {})

        target_path = json_path or self.data_path
        default_label = Path(target_path).parent.parent.name if target_path else "Sample"
        label = settings.get("legend_label", "").strip()
        if not label:
            label = default_label

        trans_file = (
            data_files.get("trans_file")
            or data_files.get("transmission_file")
            or data_files.get("background_file")
        )
        cd_file = data_files.get("cd_file") or data_files.get("sample_file")
        if not trans_file or not cd_file:
            logger.warning("Circular Dichroism processing requires both Trans and CD input files.")
            return []

        trans_priority = ["R (V)", "X (V) Phased", "X (V)"]
        cd_priority = ["X (V) Phased", "X (V) Phased Average", "Phased (V)", "X (V)"]

        wl_trans, trans_dc = self.load_raw_data(trans_file, priority=trans_priority)
        wl_cd, cd_ac = self.load_raw_data(cd_file, priority=cd_priority)
        if wl_trans is None or trans_dc is None or wl_cd is None or cd_ac is None:
            logger.warning("Could not load both Trans and CD data for Circular Dichroism processing.")
            return []

        cd_values = self._calculate_circular_dichroism(
            wl_cd, cd_ac, wl_trans, trans_dc
        )
        # 1-sigma errors from each lock-in scan's noise (None if unknown)
        sigma_cd_ac, sigma_trans = self.noise_of(cd_file), self.noise_of(trans_file)
        cd_err = None
        if sigma_cd_ac is not None and sigma_trans is not None:
            trans_on_cd = self.interp_scan(wl_cd, wl_trans, trans_dc, "Trans (DC)", warn=False)
            cd_err = cmf.cd_sigma(cd_ac, trans_on_cd, sigma_cd_ac, sigma_trans)
        if settings.get("show_gcd"):
            wl_blank, blank_dc = self.load_raw_data(
                data_files.get("blank_file"),
                priority=trans_priority,
            )
            if wl_blank is None or blank_dc is None:
                logger.warning("gCD processing requires a readable Blank input file.")
                return []
            theta = cd_values
            cd_values = self._calculate_gcd(
                wl_cd,
                cd_values,
                wl_trans,
                trans_dc,
                wl_blank,
                blank_dc,
            )
            sigma_blank = self.noise_of(data_files.get("blank_file"))
            if cd_err is not None and sigma_blank is not None:
                v_t = self.interp_scan(wl_cd, wl_trans, trans_dc, "Trans (DC)", warn=False)
                v_b = self.interp_scan(wl_cd, wl_blank, blank_dc, "blank", warn=False)
                with np.errstate(divide="ignore", invalid="ignore"):
                    absorbance = cmf.absorbance_from_ratio(v_t / v_b)
                a_err = cmf.absorbance_sigma(v_t, v_b, sigma_trans, sigma_blank)
                cd_err = cmf.gcd_sigma(theta, cd_err, absorbance, a_err)
            else:
                cd_err = None

        return [{
            "wavelengths": wl_cd,
            "cd": cd_values,
            "cd_sigma": cd_err,   # same unit as "cd": mdeg, or dimensionless for gCD
            "label": label,
        }]

    def _calculate_circular_dichroism(self, wl_cd, cd_ac, wl_trans, trans_dc):
        """Calculate CD in mdeg using CD as AC and Trans as DC."""
        if wl_cd is None or cd_ac is None or wl_trans is None or trans_dc is None:
            return None

        trans_dc_interp = self.mask_zero_dc(
            self.interp_scan(wl_cd, wl_trans, trans_dc, "Trans (DC)", "(CD)"), "(CD)"
        )
        return cmf.circular_dichrosim(cd_ac, trans_dc_interp)

    def _calculate_gcd(self, wl_cd, cd_values, wl_trans, trans_dc, wl_blank, blank_dc):
        """Dissymmetry factor g = ΔA / A (cmf.dissymmetry_factor) from CD in mdeg.

        A = -log10(V_trans / V_blank) from the Trans and Blank scans,
        interpolated onto the CD wavelengths, signals used as measured.
        """
        trans_interp = self.interp_scan(wl_cd, wl_trans, trans_dc, "Trans (DC)", "(gCD)")
        blank_interp = self.interp_scan(wl_cd, wl_blank, blank_dc, "blank", "(gCD)")
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = trans_interp / blank_interp
        absorbance = self.absorbance_from_ratio(ratio, "(gCD)")
        return cmf.dissymmetry_factor(cd_values, absorbance)

    def _process_trace(
        self,
        wl: np.ndarray,
        cd: np.ndarray,
        settings: dict,
        trace_idx: int,
    ):
        """Apply active analysis options and return arrays ready for plotting."""
        x = wl.copy()
        y = cd.copy()

        if settings.get("smooth_data"):
            win = int(settings.get("smooth_window", self.SMOOTH_WINDOW))
            poly = int(settings.get("smooth_poly", self.SMOOTH_POLY))
            if poly >= win:
                poly = win - 1
            if len(y) > win:
                y = savgol_filter(y, window_length=win, polyorder=poly)

        w_min = settings.get("min_wavelength", 0.0)
        w_max = settings.get("max_wavelength", 10000.0)
        mask = (x >= w_min) & (x <= w_max)
        x = x[mask]
        y = y[mask]
        if len(x) == 0:
            return x, y

        if settings.get("flip_sign"):
            y = -y

        if settings.get("normalize_to_peak"):
            finite = np.abs(y[np.isfinite(y)])  # NaN gaps must not disable normalising
            peak = finite.max() if finite.size else 0.0
            if peak > 0:
                y = y / peak

        y = y * settings.get("scaling_factor", 1.0)
        if settings.get("offset_traces"):
            y = y + trace_idx * self.OFFSET_STEP

        if settings.get("convert_to_ev"):
            with np.errstate(divide="ignore", invalid="ignore"):
                x = nm_to_ev(x)

        return x, y

    def generate_plot(self, figure, ax=None, path=None, **kwargs) -> bool:
        """Draw the calculated CD trace using the current analysis settings."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data).copy()
            json_path = path or self.data_path

            if ax is None:
                ax = figure.add_subplot(111)

            use_ev = settings.get("convert_to_ev", False)
            if settings.get("show_title", True):
                title = settings.get("plot_title", "")
                if title and title != "False":
                    ax.set_title(title, pad=15)

            traces = self._load_traces(json_data, json_path, settings)
            if not traces:
                return False

            if settings.get("show_vertical_lines", True) and str(
                settings.get("show_vertical_lines", True)
            ).lower() != "false":
                v_lines = settings.get("vertical_lines") or []
                for line in (v_lines if isinstance(v_lines, list) else []):
                    if not line.get("show_legend", True):
                        continue

                    vx = line.get("x")
                    label = line.get("label", "")
                    if vx is not None and vx > 0:
                        plot_x = vx if use_ev else ev_to_nm(vx)
                        ax.axvline(
                            plot_x,
                            color=line.get("color", "black"),
                            linestyle="--",
                            linewidth=1.0,
                            alpha=0.4,
                            label=label,
                            zorder=1,
                        )

            trace = traces[0]
            x, y = self._process_trace(
                trace["wavelengths"],
                trace["cd"],
                settings,
                0,
            )
            line_width = settings.get("line_width", kwargs.get("line_width", 1.5))
            line_style = "--" if settings.get("dashed_line", False) else "-"
            color = settings.get("trace_color", PRIMARY_TRACE_COLOR)
            alpha = settings.get("trace_alpha", 1.0)
            ax.plot(
                x,
                y,
                color=color,
                linewidth=line_width,
                label=trace["label"],
                linestyle=line_style,
                alpha=alpha,
            )

            if use_ev:
                ax.set_xlabel("Photon Energy (eV)", labelpad=8)
            else:
                ax.set_xlabel("Wavelength (nm)", labelpad=8)

            if settings.get("show_gcd"):
                ax.set_ylabel("gCD", labelpad=8)
            elif settings.get("normalize_to_peak"):
                ax.set_ylabel("Normalized Circular Dichroism (a.u.)", labelpad=8)
            else:
                ax.set_ylabel("Circular Dichroism (mdeg)", labelpad=8)

            if kwargs.get("show_legend", settings.get("show_legend")):
                ax.legend(frameon=False, loc="upper right", fontsize=8)

            for spine in ax.spines.values():
                spine.set_linewidth(1.2)

            return True

        except Exception:
            logger.exception(f"CDProcessor.generate_plot error for path: {path}")
            return False

    def export_data(self, save_path: str, path=None) -> bool:
        """Export the processed CD trace to CSV."""
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data)
            json_path = path or self.data_path

            traces = self._load_traces(json_data, json_path, settings)
            if not traces:
                return False

            export_dict = {}
            for index, trace in enumerate(traces):
                x, y = self._process_trace(
                    trace["wavelengths"],
                    trace["cd"],
                    settings,
                    index,
                )
                x_label = "Energy (eV)" if settings.get("convert_to_ev") else "Wavelength (nm)"
                y_label = "Circular Dichroism (mdeg)"
                if settings.get("show_gcd"):
                    y_label = "gCD"
                elif settings.get("normalize_to_peak"):
                    y_label = "Normalized Circular Dichroism (a.u.)"

                if x_label not in export_dict:
                    export_dict[x_label] = x
                export_dict[y_label] = y

            pd.DataFrame(export_dict).to_csv(save_path, index=False)
            return True
        except Exception:
            logger.exception(f"CDProcessor.export_data error for path: {path}")
            return False
