import numpy as np
import matplotlib.pyplot as plt
import pandas as pd
from pathlib import Path
import json
from utils.project_manager import ProjectManager
import processors.public.colton_math_functions as cmf
from processors.public.read_colton_files import (
    DEFAULT_DUAL_LOCK_IN,
    check_dual_lock_in,
    read_data_simple,
    recorded_phase_angle_deg,
)
from utils.multi_scan_import import raw_file_exists
from utils.app_logger import logger # Import the global logger

class BaseProcessor:
    """Base class for all spectroscopic data processors to eliminate code duplication."""

    #: Columns for a DC (transmission or blank) level, best first. The lock-in
    #: magnitude R is always positive; a phased X can come out negative.
    DC_COLUMN_PRIORITY = ["R (V)", "X (V) Phased", "X (V) Phased Average", "Phased (V)", "X (V)"]

    #: Lock-in read from files recorded with two lock-ins ("830" or "810").
    #: Set per experiment from analysis_settings["dual_lock_in"] by
    #: use_reader_settings(); the default is the SR830, as before.
    dual_lock_in: str = DEFAULT_DUAL_LOCK_IN

    #: How far (nm) a wavelength may lie outside the scan it is interpolated
    #: from and still take that scan's end value: half the 0.001 nm step to
    #: which the scan files record wavelengths. Anything further is a gap.
    INTERP_EDGE_TOLERANCE_NM = 5e-4

    #: Choices for analysis_settings["phase_mode"]: phase each lock-in scan on
    #: its own (as before), or all AC scans of a series with one angle.
    PHASE_MODES = ("Per file", "Per series")

    #: A per-file phase angle this close to ±90 deg (in deg) can land on either
    #: side of the search range, which flips that scan's sign.
    PHASE_EDGE_WARNING_DEG = 80.0

    def __init__(self, parent_window, data_path=None):
        self.parent_window = parent_window
        self.data_path = Path(data_path) if data_path else None
        self._raw_traces = None  # Cache for calculated physics traces
        # Analysis settings to use instead of the experiment's own (e.g. the
        # copy stored in a Comparison basket). Never written back to the file.
        self.settings_override: dict | None = None
        # Message of the last failure in generate_plot, for the GUI to show.
        self.last_error: str | None = None
        # Caveat about the last successful plot (e.g. an assumption made about
        # the file's columns), for the GUI to show next to "Plot updated".
        self.last_warning: str | None = None
        self.apply_publication_style()

    def apply_publication_style(self):
        """Sets global Matplotlib parameters for paper-ready plots."""
        plt.rcParams.update({
            "font.family":       "serif",
            "font.serif":        ["Times New Roman"],
            "font.size":         10,
            "axes.titlesize":    10,
            "axes.labelsize":    10,
            "xtick.labelsize":   8,
            "ytick.labelsize":   8,
            "legend.fontsize":   8,
            "axes.linewidth":    1.2,
            "lines.linewidth":   1.5,
            "xtick.direction":   "in",
            "ytick.direction":   "in",
            "xtick.major.size":  5,
            "ytick.major.size":  5,
            "xtick.top":         True,   # mirror ticks → boxed look
            "ytick.right":       True,
            "savefig.dpi":       300,
            "axes.grid":         False,
            "figure.facecolor":  "white",
            "axes.facecolor":    "white",
        })

    def get_json_data(self, path=None):
        """Helper to get experiment JSON data either from a path or current session.

        If ``settings_override`` is set, the returned dict is a shallow copy
        whose ``analysis_settings`` is the override; the session data and the
        file are left untouched.
        """
        target_path = path or self.data_path
        if target_path:
            try:
                with open(target_path, 'r') as f:
                    data = json.load(f)
            except Exception as e:
                logger.exception(f"BaseProcessor: Error loading JSON from {target_path}")
                return {}
        else:
            data = ProjectManager.Session.get_data()

        if self.settings_override is not None and data:
            data = dict(data)
            data["analysis_settings"] = self.settings_override
        return data

    @staticmethod
    def absorbance_from_ratio(ratio, context: str = "") -> np.ndarray:
        """Absorbance in OD from I / I0: ``cmf.absorbance_from_ratio``, plus a log entry.

        The formula lives with the other physics equations in
        processors/public/colton_math_functions.py. Points where A is
        undefined (I/I0 <= 0 or not finite) are NaN, i.e. a gap in the plot,
        and are counted in the log.
        """
        ratio = np.asarray(ratio, dtype=float)
        absorbance = cmf.absorbance_from_ratio(ratio)
        valid = np.isfinite(ratio) & (ratio > 0)
        n_bad = int(np.count_nonzero(~valid))
        if n_bad:
            logger.warning(
                f"Absorbance undefined at {n_bad} of {ratio.size} points (I/I0 <= 0 or not finite); "
                f"shown as gaps. {context}".rstrip()
            )
        return absorbance

    @staticmethod
    def mask_zero_dc(dc, context: str = "") -> np.ndarray:
        """Return the DC (transmission) signal with zero or non-finite points set to NaN.

        EA and CD divide the AC signal by the DC signal; where DC = 0 the
        result is undefined, so those points become NaN (a gap) instead of
        ±inf or a made-up value. Valid points are returned unchanged.
        """
        dc = np.asarray(dc, dtype=float)
        bad = ~np.isfinite(dc) | (dc == 0)
        # NaN points are already gaps (e.g. outside the scan, warned about
        # by interp_scan); only newly masked zero or infinite points are counted.
        n_new = int(np.count_nonzero((dc == 0) | np.isinf(dc)))
        if n_new:
            logger.warning(
                f"DC signal is zero or infinite at {n_new} of {dc.size} points; "
                f"shown as gaps. {context}".rstrip()
            )
        return np.where(bad, np.nan, dc)

    def get_settings(self, json_data=None) -> dict:
        """Get analysis settings from provided JSON data or fallback to session."""
        data = json_data if json_data is not None else self.get_json_data()
        return data.get("analysis_settings", {})

    def use_reader_settings(self, settings) -> None:
        """Take reader options from the experiment's analysis_settings.

        ``dual_lock_in``: "830" (default) or "810", the lock-in to read from
        files recorded with two. An unknown value raises ValueError.
        """
        choice = (settings or {}).get("dual_lock_in", DEFAULT_DUAL_LOCK_IN)
        self.dual_lock_in = check_dual_lock_in(choice)

    def add_warning(self, message: str) -> None:
        """Log a caveat and add it to last_warning, which the GUI shows."""
        logger.warning(message)
        previous = getattr(self, "last_warning", None)
        self.last_warning = f"{previous}\n{message}" if previous else message

    def interp_scan(self, wl_target, wl_source, values_source, what: str, context: str = "", warn: bool = True):
        """Interpolate one scan onto another scan's wavelengths, in nm.

        Linear interpolation, as before, with three safeguards:
        the source is sorted by wavelength (np.interp silently returns wrong
        values for a decreasing scan) and its non-finite points are dropped;
        target wavelengths outside the source's range (beyond
        INTERP_EDGE_TOLERANCE_NM) become NaN instead of repeating the end
        value, with a warning saying how many; and if no target wavelength
        lies inside the source's range, ValueError is raised.

        what: names the source scan in messages, e.g. "DC (transmission)".
        warn: False when the same interpolation was already done (and warned
        about) for the values, e.g. to put an uncertainty on the same grid.
        """
        x_t = np.asarray(wl_target, dtype=float)
        x_s = np.asarray(wl_source, dtype=float).ravel()
        y_s = np.asarray(values_source, dtype=float).ravel()
        if x_s.shape != y_s.shape:
            raise ValueError(f"{what} scan has {x_s.size} wavelengths but {y_s.size} values. {context}".rstrip())
        good = np.isfinite(x_s) & np.isfinite(y_s)
        x_s, y_s = x_s[good], y_s[good]
        if x_s.size == 0:
            raise ValueError(f"{what} scan has no finite points to interpolate. {context}".rstrip())
        order = np.argsort(x_s, kind="stable")
        x_s, y_s = x_s[order], y_s[order]

        lo, hi = x_s[0], x_s[-1]
        tol = self.INTERP_EDGE_TOLERANCE_NM
        inside = (x_t >= lo - tol) & (x_t <= hi + tol)
        if not np.any(inside):
            raise ValueError(
                f"{what} scan ({lo:g}-{hi:g} nm) does not overlap the wavelengths it is needed at "
                f"({np.nanmin(x_t):g}-{np.nanmax(x_t):g} nm). {context}".rstrip()
            )
        out = np.where(inside, np.interp(x_t, x_s, y_s), np.nan)
        n_out = int(np.count_nonzero(~inside & np.isfinite(x_t)))
        if n_out and warn:
            self.add_warning(
                f"{n_out} of {x_t.size} points lie outside the {what} scan ({lo:g}-{hi:g} nm) "
                f"and are shown as gaps. {context}".rstrip()
            )
        return out

    @classmethod
    def phase_mode(cls, settings) -> str:
        """analysis_settings["phase_mode"], checked; "Per file" when not set."""
        mode = (settings or {}).get("phase_mode", cls.PHASE_MODES[0])
        if mode not in cls.PHASE_MODES:
            raise ValueError(f"Unknown phase mode {mode!r}; choose one of {cls.PHASE_MODES}.")
        return mode

    @staticmethod
    def rel_path_str(rel_path) -> str | None:
        """A data-file reference from the experiment JSON as a string (dict, Path or str)."""
        if isinstance(rel_path, dict):
            rel_path = rel_path.get("path") or rel_path.get("file")
        if isinstance(rel_path, Path):
            rel_path = str(rel_path)
        return rel_path or None

    def load_lock_in_xy(self, rel_path) -> dict:
        """Raw lock-in columns of a scan: wavelengths (nm), X and Y (V), angle (deg).

        ``angle_deg`` is the angle phase_data found for this file alone.
        Raises FileNotFoundError if the file is missing and ValueError if it
        cannot be read or has no X and Y columns.
        """
        rel = self.rel_path_str(rel_path)
        if rel is None:
            raise ValueError("A lock-in scan entry has no file path.")
        full_path = Path(self.parent_window.base_dir) / Path(rel)
        if not raw_file_exists(full_path):
            raise FileNotFoundError(f"Data file not found: {full_path}")
        data = read_data_simple(str(full_path), lock_in=self.dual_lock_in)
        if not data:
            raise ValueError(f"Could not read {rel}.")
        wl_key = next((k for k in data if any(x in k for x in ["Spectr", "Wavelength", "Energy", "nm", "eV"])), None)
        missing = [k for k, v in (("wavelength", wl_key), ("X (V)", "X (V)" in data or None),
                                  ("Y (V)", "Y (V)" in data or None)) if v is None]
        if missing:
            raise ValueError(f"{rel} has no {', '.join(missing)} column; columns: {list(data)}")
        return {
            "wavelengths": np.asarray(data[wl_key], dtype=float),
            "x": np.asarray(data["X (V)"], dtype=float),
            "y": np.asarray(data["Y (V)"], dtype=float),
            "angle_deg": recorded_phase_angle_deg(str(full_path), self.dual_lock_in),
        }

    def phase_angle_deg(self, rel_path) -> float | None:
        """Phase angle (deg) applied to a file on its own, to record with its trace.

        Only records what load_raw_data used; it never decides whether data
        load. None when the file has no lock-in X and Y columns (nothing was
        phased) or when there is no file on disk to look at (data supplied
        another way, as in tests); a missing file is reported by load_raw_data.
        """
        rel = self.rel_path_str(rel_path)
        parent = getattr(self, "parent_window", None)
        if rel is None or parent is None:
            return None
        try:
            return recorded_phase_angle_deg(str(Path(parent.base_dir) / Path(rel)), self.dual_lock_in)
        except FileNotFoundError:
            return None

    def noise_of(self, rel_path) -> float | None:
        """Per-point noise (1 sigma, V) of a lock-in scan, from its phased Y.

        cmf.lock_in_noise on the file's 'Y (V) Phased' column (see there for
        the assumptions). None when the file has no phased Y (no lock-in
        quadrature to estimate from) or there is no file on disk to look at.
        """
        rel = self.rel_path_str(rel_path)
        parent = getattr(self, "parent_window", None)
        if rel is None or parent is None:
            return None
        full_path = Path(parent.base_dir) / Path(rel)
        if not raw_file_exists(full_path):
            return None
        data = read_data_simple(str(full_path), lock_in=self.dual_lock_in)
        if not data or "Y (V) Phased" not in data:
            return None
        return cmf.lock_in_noise(data["Y (V) Phased"])

    def check_phase_angles(self, angles: dict, context: str = "") -> None:
        """Warn about per-file phase angles near ±90 deg (label -> angle in deg)."""
        near = {k: a for k, a in angles.items() if a is not None and abs(a) >= self.PHASE_EDGE_WARNING_DEG}
        if near:
            listed = ", ".join(f"{k}: {a:.1f} deg" for k, a in near.items())
            self.add_warning(
                f"Phase angle near ±90 deg ({listed}); phasing each file on its own can flip "
                f"the sign of such a scan. Phase Mode 'Per series' uses one angle. {context}".rstrip()
            )

    def load_raw_data(self, rel_path, priority=None):
        """Standardized data loader for all children.

        Files recorded with two lock-ins are read with ``self.dual_lock_in``.
        """
        rel_path = self.rel_path_str(rel_path)
        if not rel_path:
            return None, None
        
        full_path = Path(self.parent_window.base_dir) / Path(rel_path)
        if not raw_file_exists(full_path):  # plain file or '<file>|scan<N>'
            logger.warning(f"Data file not found: {full_path}")
            return None, None

        try:
            data_dict = read_data_simple(str(full_path), lock_in=self.dual_lock_in)
            if not data_dict:
                logger.warning(f"File loaded but contained no data: {rel_path}")
                return None, None

            # More flexible wavelength detection
            wl_key = next((k for k in data_dict.keys() if any(x in k for x in ["Spectr", "Wavelength", "Energy", "nm", "eV"])), None)
            
            # Default priority list: We want signed data (Phased X) over unsigned magnitude (R)
            search_priority = priority or ["X (V) Phased", "X (V) Phased Average", "Phased (V)", "R (V)", "X (V)"]
            int_key = next((p for p in search_priority if p in data_dict), None)

            if wl_key and int_key:
                return data_dict[wl_key], data_dict[int_key]
            
            logger.warning(f"Could not find required columns in {rel_path}. Keys found: {list(data_dict.keys())}")
        except Exception as e:
            logger.exception(f"Error loading raw data from {rel_path}")
        return None, None

    @staticmethod
    def _write_series_csv(
        save_path: str,
        x_label: str,
        y_label: str,
        processed: list[tuple[str, np.ndarray, np.ndarray]],
    ) -> None:
        """Write processed ``(label, x, y)`` traces to one CSV file.

        ``x_label`` and ``y_label`` name the columns and must include the units.
        Traces on an identical x grid share one x column. Otherwise each trace
        gets its own x column, so no value is paired with the wrong x.
        Repeated labels are numbered so no trace overwrites another.
        """
        if not any(len(x) for _, x, _ in processed):
            raise ValueError("No data points to export; check the wavelength limits.")

        labels = []
        for label, _, _ in processed:
            unique, count = label, 2
            while unique in labels:
                unique = f"{label} #{count}"
                count += 1
            labels.append(unique)

        first_x = processed[0][1]
        common_x = all(
            np.array_equal(x, first_x, equal_nan=True) for _, x, _ in processed
        )
        columns = {x_label: first_x} if common_x else {}
        for label, (_, x, y) in zip(labels, processed):
            if not common_x:
                columns[f"{x_label} - {label}"] = x
            columns[f"{y_label} - {label}"] = y

        # Series pad shorter traces with blanks when the lengths differ.
        pd.DataFrame({key: pd.Series(v) for key, v in columns.items()}).to_csv(
            save_path, index=False
        )

    def save_fixed_plot(self, figure, file_path: str):
        """Common export logic for all processors."""
        orig_size = figure.get_size_inches()
        figure.set_size_inches(3.5, 2.8)
        plt.rcParams["font.size"] = 8
        figure.savefig(file_path, dpi=600, bbox_inches="tight", facecolor="white")
        figure.set_size_inches(orig_size)
        plt.rcParams["font.size"] = 10