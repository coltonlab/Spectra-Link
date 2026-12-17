import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from processors.cd_processor import CDProcessor
from utils.app_logger import logger
from utils.constants import ev_to_nm


class CDSeriesProcessor(CDProcessor):
    """Processor for paired Trans/DC and CD/AC temperature scans."""

    def _load_traces(self, json_data, settings=None):
        settings = settings or {}
        self.use_reader_settings(settings)
        data_files = json_data.get("data_files", {})
        scan_list = data_files.get("temperature_scans", [])
        if not scan_list:
            logger.warning("CD Series has no temperature scans.")
            return []

        wl_blank = blank_dc = None
        if settings.get("show_gcd"):
            wl_blank, blank_dc = self.load_raw_data(
                data_files.get("blank_file"),
                priority=["R (V)", "X (V) Phased", "X (V)"],
            )
            if wl_blank is None or blank_dc is None:
                logger.warning("gCD processing requires a readable Blank input file.")
                return []

        groups = {}
        for entry in scan_list:
            try:
                temperature = float(entry.get("temperature", 0))
            except (TypeError, ValueError):
                logger.warning("Skipping CD Series entry with an invalid temperature.")
                continue

            scan_type = entry.get("scan_type") or entry.get("type")
            file_value = entry.get("file")
            file_path = file_value
            if isinstance(file_value, dict):
                file_path = file_value.get("path") or file_value.get("file")

            if not scan_type and file_path:
                lowered_path = str(file_path).lower()
                if "trans" in lowered_path or "dc" in lowered_path:
                    scan_type = "Trans"
                elif "cd" in lowered_path or "ac" in lowered_path:
                    scan_type = "CD"

            if scan_type in ("Trans", "CD") and file_value:
                groups.setdefault(temperature, {})[scan_type] = file_value

        traces = []
        base_label = settings.get("legend_label", "").strip()
        for temperature in sorted(groups):
            pair = groups[temperature]
            trans_file = pair.get("Trans")
            cd_file = pair.get("CD")
            if not trans_file or not cd_file:
                logger.warning(
                    "Skipping CD Series temperature %s K: both Trans and CD files are required.",
                    temperature,
                )
                continue

            wl_trans, trans_dc = self.load_raw_data(
                trans_file,
                priority=["R (V)", "X (V) Phased", "X (V)"],
            )
            wl_cd, cd_ac = self.load_raw_data(
                cd_file,
                priority=["X (V) Phased", "X (V) Phased Average", "Phased (V)", "X (V)"],
            )
            if wl_trans is None or trans_dc is None or wl_cd is None or cd_ac is None:
                logger.warning(
                    "Skipping CD Series temperature %s K: could not load both scans.",
                    temperature,
                )
                continue

            cd_values = self._calculate_circular_dichroism(
                wl_cd, cd_ac, wl_trans, trans_dc
            )
            if settings.get("show_gcd"):
                cd_values = self._calculate_gcd(
                    wl_cd,
                    cd_values,
                    wl_trans,
                    trans_dc,
                    wl_blank,
                    blank_dc,
                )
            label = base_label
            if label and len(groups) > 1:
                label = f"{label} ({temperature:g} K)"
            elif not label:
                label = f"{temperature:g} K"

            traces.append({
                "wavelengths": wl_cd,
                "cd": cd_values,
                "label": label,
                "value": temperature,
            })

        return traces

    def generate_plot(self, figure, ax=None, path=None, **kwargs) -> bool:
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data).copy()
            use_ev = settings.get("convert_to_ev", False)
            line_width = settings.get("line_width", kwargs.get("line_width", 1.5))
            if ax is None:
                ax = figure.add_subplot(111)

            if settings.get("show_title", True):
                title = settings.get("plot_title", "")
                if title and title != "False":
                    ax.set_title(title, pad=15)

            traces = self._load_traces(json_data, settings)
            if not traces:
                return False

            values = [trace["value"] for trace in traces]
            max_value = max(values)
            vmin = -max_value / 8.0 if max_value > 0 else -1.0
            vmax = max_value * 1.125 if max_value > 0 else 1.0
            colormap_name = settings.get("colormap_name", "viridis")
            if settings.get("reverse_colormap", False):
                colormap_name += "_r"
            cmap = plt.get_cmap(colormap_name)
            norm = plt.Normalize(vmin=vmin, vmax=vmax)

            if settings.get("show_zero_line"):
                ax.axhline(0, color="black", linewidth=0.8, alpha=0.6, zorder=0)

            if settings.get("show_vertical_lines", True) and str(
                settings.get("show_vertical_lines", True)
            ).lower() != "false":
                for line in settings.get("vertical_lines") or []:
                    if not line.get("show_legend", True):
                        continue
                    wavelength = line.get("x")
                    if wavelength is not None and wavelength > 0:
                        x_line = wavelength if use_ev else ev_to_nm(wavelength)
                        ax.axvline(
                            x_line,
                            color=line.get("color", "black"),
                            linestyle="--",
                            linewidth=1.0,
                            alpha=0.4,
                            label=line.get("label", ""),
                            zorder=1,
                        )

            line_style = "--" if settings.get("dashed_line", False) else "-"
            alpha = settings.get("trace_alpha", 1.0)
            for index, trace in enumerate(traces):
                x, y = self._process_trace(
                    trace["wavelengths"],
                    trace["cd"],
                    settings,
                    index,
                )
                color = cmap(norm(trace["value"])) if vmin != vmax else cmap(
                    index / (len(traces) - 1) if len(traces) > 1 else 0.5
                )
                ax.plot(
                    x,
                    y,
                    color=color,
                    linewidth=line_width,
                    label=trace["label"],
                    linestyle=line_style,
                    alpha=alpha,
                )

            if len(traces) > 1 and vmin != vmax and settings.get("show_colorbar", True):
                scalar_map = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
                colorbar = figure.colorbar(
                    scalar_map,
                    ax=ax,
                    orientation="vertical",
                    pad=0.02,
                    fraction=0.04,
                    aspect=30,
                )
                colorbar.ax.set_ylim(0, max_value)
                colorbar.set_label("Temperature (K)", fontsize=9)
                colorbar.ax.tick_params(labelsize=8)

            ax.set_xlabel(
                "Photon Energy (eV)" if use_ev else "Wavelength (nm)",
                labelpad=8,
            )
            if settings.get("show_gcd"):
                y_label = "gCD"
            elif settings.get("normalize_to_peak"):
                y_label = "Normalized Circular Dichroism (a.u.)"
            else:
                y_label = "Circular Dichroism (mdeg)"
            ax.set_ylabel(y_label, labelpad=8)
            if kwargs.get("show_legend", settings.get("show_legend")):
                ax.legend(frameon=False, loc="upper right", fontsize=8)
            for spine in ax.spines.values():
                spine.set_linewidth(1.2)
            return True
        except Exception:
            logger.exception(f"CDSeriesProcessor.generate_plot error for path: {path}")
            return False

    def export_data(self, save_path: str, path=None) -> bool:
        try:
            json_data = self.get_json_data(path)
            settings = self.get_settings(json_data)
            traces = self._load_traces(json_data, settings)
            if not traces:
                return False

            x_label = "Energy (eV)" if settings.get("convert_to_ev") else "Wavelength (nm)"
            if settings.get("show_gcd"):
                y_label = "gCD"
            elif settings.get("normalize_to_peak"):
                y_label = "Normalized Circular Dichroism (a.u.)"
            else:
                y_label = "Circular Dichroism (mdeg)"
            processed = [
                (
                    trace,
                    *self._process_trace(
                        trace["wavelengths"],
                        trace["cd"],
                        settings,
                        index,
                    ),
                )
                for index, trace in enumerate(traces)
            ]

            export_dict = {}
            common_x = all(
                len(x) == len(processed[0][1])
                and np.array_equal(x, processed[0][1])
                for _, x, _ in processed[1:]
            )
            if common_x:
                export_dict[x_label] = processed[0][1]
                for trace, _, y in processed:
                    export_dict[f"{y_label} - {trace['label']}"] = y
            else:
                for trace, x, y in processed:
                    export_dict[f"{x_label} - {trace['label']}"] = x
                    export_dict[f"{y_label} - {trace['label']}"] = y

            dataframe = pd.DataFrame({
                key: pd.Series(values) for key, values in export_dict.items()
            })
            dataframe.to_csv(save_path, index=False)
            return True
        except Exception:
            logger.exception(f"CDSeriesProcessor.export_data error for path: {path}")
            return False
