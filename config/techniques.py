from utils.constants import HC_EV_NM

# ──────────────────────────────────────────────────────────────────────────────
#  Technique definitions
# ──────────────────────────────────────────────────────────────────────────────

TECHNIQUE_CONFIG = {

    # ── Absorption ────────────────────────────────────────────────────────────
    "Absorption": {
        "badge_color":      "#1a4a6a",
        "badge_text_color": "#7ec8e3",
        "scan_types": ["Blank", "Transmission", "None"],
        "json_key_map": {
            "Blank":        "blank_file",
            "Transmission": "sample_file",
            "None":         "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "temperature", "label": "Temperature (K)",
                "min": 0, "max": 450, "default": 295, "step": 1, "decimals": 0,
            },
        ],
        "local_param": None,
        "analysis_options": [
            "show_title",
            "plot_title",
            "sample_label",
            "line_width",
            "scaling_factor",
            "trace_color",
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "convert_to_ev",
            "show_vertical_lines",
            "vertical_lines",
            "min_wavelength",
            "max_wavelength",
            "normalize_to_peak",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Absorption — Temperature Series ───────────────────────────────────────
    "ABS Temp Series": {
        "badge_color":      "#1a4a6a",
        "badge_text_color": "#7ec8e3",
        "scan_types": ["Blank", "Transmission", "None"],
        "json_key_map": {
            "Blank":        "blank_file",
            "Transmission": "sample_file",
            "None":         "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
        ],
        "local_param": {
            "key": "temperature", "label": "Temperature (K)",
            "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            "active_scan_types": ["Transmission"],
        },
        "analysis_options": [
            "show_title",
            "plot_title",
            "line_width",
            "scaling_factor",
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "convert_to_ev",
            "normalize_to_peak",
            "min_wavelength",
            "max_wavelength",
            "show_colorbar",
            "colormap_name",
            "show_zero_line",
            "show_vertical_lines",
            "vertical_lines",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Electro-Absorption — Voltage Series ───────────────────────────────────
    "EA Voltage Series": {
        "badge_color":      "#4a2a1a",
        "badge_text_color": "#e3a87e",
        "scan_types": ["Blank", "Transmission", "Voltage", "Voltage Series", "None"],
        "series_scan_types": ["Voltage Series"],
        "json_key_map": {
            "Blank":        "blank_file",
            "Transmission": "transmission_file",
            "None":         "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "temperature", "label": "Temperature (K)",
                "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            },
        ],
        "local_param": {
            "key": "voltage", "label": "Voltage (V)",
            "min": -9999, "max": 9999, "default": 0, "step": 1, "decimals": 0,
            "active_scan_types": ["Voltage"],
        },
        "analysis_options": [
            "show_title",
            "plot_title",
            "line_width",
            "scaling_factor",
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "flip_sign",
            "phase_mode",
            "convert_to_ev",
            "min_wavelength",
            "max_wavelength",
            "show_colorbar",
            "colormap_name",
            "show_zero_line",
            "show_vertical_lines",
            "vertical_lines",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Electro-Absorption — Temperature Series ───────────────────────────────
    "EA Temp Series": {
        "badge_color":      "#4a2a1a",
        "badge_text_color": "#e3a87e",
        "scan_types": ["Blank", "Transmission", "Voltage", "None"],
        "json_key_map": {
            "Blank":        "blank_file",
            "Transmission": "transmission_file",
            "None":         "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "voltage", "label": "Voltage (V)",
                "min": -9999, "max": 9999, "default": 0, "step": 1, "decimals": 0,
            }
        ],
        "local_param": {
            "key": "temperature", "label": "Temperature (K)",
            "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            "active_scan_types": ["Voltage", "Transmission"],
        },
        "analysis_options": [
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "line_width",
            "scaling_factor",
            "flip_sign",
            "convert_to_ev",
            "min_wavelength",
            "max_wavelength",
            "normalize_to_peak",
            "show_legend",
            "show_colorbar",
            "colormap_name",
            "show_zero_line",
            "show_vertical_lines",
            "vertical_lines",
            "show_legend",
            "legend_label",
            "overlay_absorption",
        ],
    },

    # ── Circular Dichroism (CD) ───────────────────────────────────────────────
    "Circular Dichroism (CD)": {
        "badge_color":      "#1a4a2a",
        "badge_text_color": "#7ee3a8",
        "scan_types": ["Trans", "CD", "Blank", "None"],
        "json_key_map": {
            "Trans": "trans_file",
            "CD":    "cd_file",
            "Blank": "blank_file",
            "None":  "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "temperature", "label": "Temperature (K)",
                "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            },
            {
                "key": "pem_retardation", "label": "PEM Retardation",
                "min": 0.0, "max": 5.0, "default": 0.25, "step": 0.01, "decimals": 2,
            },
            {
                "key": "rotation", "label": "Sample Rotation (°)",
                "min": 0, "max": 360, "default": 0, "step": 1, "decimals": 0,
            },
        ],
        "local_param": None,
        "analysis_options": [
            "show_title",
            "plot_title",
            "sample_label",
            "line_width",
            "scaling_factor",
            "trace_color",
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "convert_to_ev",
            "show_vertical_lines",
            "vertical_lines",
            "min_wavelength",
            "max_wavelength",
            "flip_sign",
            "normalize_to_peak",
            "show_gcd",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Circular Dichroism — Temperature Series ───────────────────────────────
    "CD Series": {
        "badge_color":      "#1a4a2a",
        "badge_text_color": "#7ee3a8",
        "scan_types": ["Trans", "CD", "Blank", "None"],
        "json_key_map": {
            "Trans": "trans_file",
            "CD":    "cd_file",
            "Blank": "blank_file",
            "None":  "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "pem_retardation", "label": "PEM Retardation",
                "min": 0.0, "max": 5.0, "default": 0.25, "step": 0.01, "decimals": 2,
            },
            {
                "key": "rotation", "label": "Sample Rotation (°)",
                "min": 0, "max": 360, "default": 0, "step": 1, "decimals": 0,
            },
        ],
        "local_param": {
            "key": "temperature", "label": "Temperature (K)",
            "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            "active_scan_types": ["Trans", "CD"],
        },
        "analysis_options": [
            "show_title",
            "plot_title",
            "line_width",
            "scaling_factor",
            "smooth_data",
            "smooth_window",
            "smooth_poly",
            "convert_to_ev",
            "flip_sign",
            "normalize_to_peak",
            "show_gcd",
            "min_wavelength",
            "max_wavelength",
            "show_colorbar",
            "colormap_name",
            "show_zero_line",
            "show_vertical_lines",
            "vertical_lines",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Photoluminescence ─────────────────────────────────────────────────────
    "Photoluminescence (PL)": {
        "badge_color":      "#2a1a4a",
        "badge_text_color": "#b87ee3",
        "scan_types": ["Background", "Sample", "Reference", "None"],
        "json_key_map": {
            "Background": "background_file",
            "Sample":     "sample_file",
            "Reference":  "reference_file",
            "None":       "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "temperature", "label": "Temperature (K)",
                "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0,
            },
        ],
        "local_param": None,
        "analysis_options": [
            "smooth_data",
            "convert_to_ev",
            "normalize_to_peak",
            "offset_traces",
            "show_legend",
            "legend_label",
        ],
    },

    # ── Impedance Calibration ─────────────────────────────────────────────────
    "Impedance Calibration": {
        "badge_color":      "#4a3a1e",
        "badge_text_color": "#f0e6d5",
        "scan_types": ["None", "Open", "Short", "Load", "Known Load", "Sample", "Sample 2"],
        "json_key_map": {
            "Open":       "open_file",
            "Short":      "short_file",
            "Load":       "load_file",
            "Known Load": "known_load_file",
            "Sample":     "sample_file",
            "Sample 2":   "sample2_file",
            "None":       "none_files",
        },
        "global_params": [
            {
                "key": "author", "label": "Author", "type": "text", "default": "",
            },
            {
                "key": "circuit_model", "label": "Circuit Model", "type": "combo",
                "options": ["Parallel", "Series"], "default": "Parallel",
            },
        ],
        "local_param": None,
        "analysis_options": [
            "show_open_scan",
            "open_color",
            "open_alpha",
            "show_short_scan",
            "short_color",
            "short_alpha",
            "show_load_scan",
            "load_color",
            "load_alpha",
            "show_known_load_scan",
            "known_load_color",
            "known_load_alpha",
            "show_sample_scan",
            "sample_color",
            "sample_alpha",
            "show_sample2_scan",
            "sample2_color",
            "sample2_alpha",
            "show_calibrated_sample_scan",
            "calibrated_sample_color",
            "calibrated_sample_alpha",
            "impedance_display_mode",
            "show_legend",
            "line_width",
            "min_frequency",
            "max_frequency",
        ],
    },
}

# ──────────────────────────────────────────────────────────────────────────────
# Format: "Type": (Dark_Hex, Light_Hex)
SCAN_TYPE_COLORS = {
    "Blank":        ("#2d4a3e", "#d5e8df"),  # Soft Green
    "Transmission": ("#2b3d5c", "#d5e1f0"),  # Soft Blue
    "Reference":    ("#3d2b4a", "#e8d5f0"),  # Soft Purple
    "Voltage":      ("#4a3a1e", "#f0e6d5"),  # Soft Gold/Tan
    "Voltage Series": ("#5a3a1e", "#f0d8c0"),
    "Background":   ("#1e3a4a", "#d5e4f0"),  # Soft Deep Blue
    "Sample":       ("#2b3d5c", "#d5e1f0"),  # Soft Blue
    "Open":         ("#4a2a1a", "#e3a87e"),
    "Short":        ("#1a4a2a", "#7ee3a8"),
    "Load":         ("#1a4a6a", "#7ec8e3"),
    "Known Load":   ("#4a1a4a", "#e37ee3"),
    "Sample 2":     ("#5a3a1e", "#f0b27e"),
    "None":         ("#2a2a2a", "#f3f2f2"),  # Dark Gray / Light Gray
}

# ──────────────────────────────────────────────────────────────────────────────
# Predefined single colors for plotting
# ──────────────────────────────────────────────────────────────────────────────
TRACE_COLORS = [
    "black",
    "red",
    "blue",
    "green",
    "orange",
    "purple",
    "brown",
    "pink",
    "gray",
]

# ──────────────────────────────────────────────────────────────────────────────
# Predefined color gradients for plotting
# These correspond to common colormaps in libraries like Matplotlib
# ──────────────────────────────────────────────────────────────────────────────
COLOR_GRADIENTS = [
    "viridis",
    "plasma",
    "inferno",
    "ocean",
    "winter",
    "magma",
    "cividis",
    "Greys",
    "Purples",
    "Blues",
    "Greens",
    "Oranges",
    "Reds",
    "YlOrBr",
    "YlGnBu",
    "PuBuGn",
    "BuGn",
    "GnBu",
    "YlOrRd",
    "PuRd",
    "RdPu",
    "BuPu",
    "OrRd",
]

# ──────────────────────────────────────────────────────────────────────────────
# Human-readable labels and tooltips for every possible analysis option key.
# analysis_tab.py reads this dict to build the dynamic options toolbar so you
# never have to hard-code labels in two places.
# ──────────────────────────────────────────────────────────────────────────────
ANALYSIS_OPTION_META: dict[str, dict] = {
    "smooth_data": {
        "label":   "Smooth Data",
        "tooltip": "Apply Savitzky-Golay smoothing to reduce noise",
        "category": "Preprocessing",
    },
    "flip_y": {
        "label":   "Flip Y-axis",
        "tooltip": "Invert the y-axis — multiply all y values by −1",
        "category": "Data Correction",
    },
    "flip_sign": {
        "label":   "Flip Sign",
        "tooltip": "Flip the sign of the differential signal",
        "category": "Preprocessing",
    },
    "phase_mode": {
        "label":   "Phase Mode",
        "tooltip": (
            "Lock-in phase: 'Per file' finds an angle for each scan on its own (as before); "
            "'Per series' uses one angle for all voltage scans, set mostly by the strongest. "
            "Each trace records the angle used."
        ),
        "type":    "combo",
        "options": ["Per file", "Per series"],
        "default": "Per file",
        "category": "Preprocessing",
    },
    "smooth_window": {
        "label":   "Smooth Window",
        "tooltip": "Number of points for Savitzky-Golay (must be odd)",
        "type":    "numeric",
        "min":     3,
        "max":     999,
        "default": 11,
        "step":    2,
        "decimals": 0,
        "category": "Preprocessing",
    },
    "smooth_poly": {
        "label":   "Smooth Poly",
        "tooltip": "Polynomial order for Savitzky-Golay",
        "type":    "numeric",
        "min":     1,
        "max":     39,
        "default": 3,
        "step":    1,
        "decimals": 0,
        "category": "Preprocessing",
    },
    "convert_to_ev": {
        "label":   "nm → eV",
        "tooltip": f"Convert the wavelength axis to photon energy using E = hc / λ with hc = {HC_EV_NM} eV·nm",
        "category": "Axes",
    },
    "normalize_to_peak": {
        "label":   "Normalize to Peak",
        "tooltip": "Scale each trace so its absolute maximum equals 1",
        "category": "Preprocessing",
    },
    "show_gcd": {
        "label":   "Show gCD",
        "tooltip": "Plot circular dichroism divided by absorbance; requires a Blank scan",
        "category": "Preprocessing",
    },
    "offset_traces": {
        "label":   "Offset Traces",
        "tooltip": "Add an incremental vertical offset between overlaid traces for clarity",
        "category": "Axes",
    },
    "show_legend": {
        "label":   "Legend",
        "tooltip": "Display a legend labelling each trace",
        "category": "Visualization",
        "default":  True,
    },
    "legend_label": {
        "label":   "Sample Label",
        "tooltip": "Custom sample label for the data curve in the legend",
        "type":    "text",
        "category": "Visualization",
    },
    "show_title": {
        "label":   "Show Title",
        "tooltip": "Toggle the plot title on or off",
        "category": "Visualization",
    },
    "plot_title": {
        "label":   "Edit Title",
        "tooltip": "Custom text for the plot title",
        "type":    "text",
        "category": "Visualization",
    },
    "sample_label": {
        "label":   "Sample Label",
        "tooltip": "Custom label for the sample in the legend",
        "type":    "text",
        "category": "Visualization",
    },
    "line_width": {
        "label":   "Line Width",
        "tooltip": "Set the thickness of the plot lines",
        "type":    "numeric",
        "min":     0.1,
        "max":     10.0,
        "default": 1.5,
        "category": "Visualization",
    },
    "scaling_factor": {
        "label":   "Scaling Factor",
        "tooltip": "Multiply the absorbance values by this factor",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     10.0,
        "default": 1.0,
        "step":    0.01,
        "category": "Preprocessing",
    },
    "min_wavelength": {
        "label":   "Min Wavelength (nm)",
        "tooltip": "Exclude data points below this wavelength value",
        "type":    "numeric",
        "min":     0.0,
        "max":     10000.0,
        "default": 0.0,
        "category": "Preprocessing",
    },
    "max_wavelength": {
        "label":   "Max Wavelength (nm)",
        "tooltip": "Exclude data points above this wavelength value",
        "type":    "numeric",
        "min":     0.0,
        "max":     10000.0,
        "default": 5000.0,
        "category": "Preprocessing",
    },
    "min_frequency": {
        "label":   "Min Frequency (Hz)",
        "tooltip": "Exclude data points below this frequency value",
        "type":    "numeric",
        "min":     0.0,
        "max":     1000000000.0,
        "default": 0.0,
        "category": "Preprocessing",
    },
    "max_frequency": {
        "label":   "Max Frequency (Hz)",
        "tooltip": "Exclude data points above this frequency value",
        "type":    "numeric",
        "min":     0.0,
        "max":     1000000000.0,
        "default": 100000000.0,
        "category": "Preprocessing",
    },
    "trace_color": {
        "label":   "Trace Color",
        "tooltip": "Select the color for the plot line",
        "type":    "combo",
        "options": TRACE_COLORS,
        "category": "Visualization",
    },
    "show_colorbar": {
        "label":   "Colorbar",
        "tooltip": "Toggle the intensity/temperature colorbar on the right",
        "category": "Visualization",
    },
    "colormap_name": {
        "label":   "Color",
        "tooltip": "Select a color gradient for plotting multiple traces in a series.",
        "type":    "combo",
        "options": COLOR_GRADIENTS,
        "category": "Visualization",
    },
    "show_zero_line": {
        "label":   "Show Zero Line",
        "tooltip": "Draw a horizontal reference line at Y=0",
        "category": "Visualization",
    },
    "show_vertical_lines": {
        "label":   "Show Reference Lines",
        "tooltip": "Toggle the display of all vertical reference markers",
        "category": "Visualization",
        "default": True,
    },
    "vertical_lines": {
        "label":   "Reference Lines",
        "tooltip": "Add vertical markers at specific energy values (eV)",
        "type":    "list_of_dicts",
        "category": "Visualization",
    },
    "overlay_absorption": {
        "label":   "Overlay Absorption",
        "tooltip": "Calculate ground-state absorbance from Blank/Transmission and plot on a secondary axis behind EA",
        "category": "Visualization",
    },
    "show_open_scan": {
        "label":   "Show Open Scan",
        "tooltip": "Toggle the display of the Open scan",
        "category": "Scans",
        "default": True,
    },
    "show_short_scan": {
        "label":   "Show Short Scan",
        "tooltip": "Toggle the display of the Short scan",
        "category": "Scans",
        "default": True,
    },
    "show_load_scan": {
        "label":   "Show Load Scan",
        "tooltip": "Toggle the display of the Load scan",
        "category": "Scans",
        "default": True,
    },
    "show_known_load_scan": {
        "label":   "Show Known Load Scan",
        "tooltip": "Toggle the display of the Known Load scan",
        "category": "Scans",
        "default": True,
    },
    "show_sample_scan": {
        "label":   "Show Sample Scan",
        "tooltip": "Toggle the display of the Sample scan",
        "category": "Scans",
        "default": True,
    },
    "show_sample2_scan": {
        "label":   "Show Sample 2 Scan",
        "tooltip": "Toggle the display of the Sample 2 scan",
        "category": "Scans",
        "default": True,
    },
    "show_calibrated_sample_scan": {
        "label":   "Show Calibrated Sample Scan",
        "tooltip": "Display the calibrated sample impedance derived from the complex impedance equation",
        "category": "Scans",
        "default": False,
    },
    "open_color": {
        "label":   "Open Color",
        "tooltip": "Select color for Open scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "black",
        "category": "Scans",
    },
    "open_alpha": {
        "label":   "Open Alpha",
        "tooltip": "Opacity for Open scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "short_color": {
        "label":   "Short Color",
        "tooltip": "Select color for Short scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "black",
        "category": "Scans",
    },
    "short_alpha": {
        "label":   "Short Alpha",
        "tooltip": "Opacity for Short scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "load_color": {
        "label":   "Load Color",
        "tooltip": "Select color for Load scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "green",
        "category": "Scans",
    },
    "load_alpha": {
        "label":   "Load Alpha",
        "tooltip": "Opacity for Load scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "known_load_color": {
        "label":   "Known Load Color",
        "tooltip": "Select color for Known Load scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "red",
        "category": "Scans",
    },
    "known_load_alpha": {
        "label":   "Known Load Alpha",
        "tooltip": "Opacity for Known Load scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "sample_color": {
        "label":   "Sample Color",
        "tooltip": "Select color for Sample scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "blue",
        "category": "Scans",
    },
    "sample_alpha": {
        "label":   "Sample Alpha",
        "tooltip": "Opacity for Sample scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "sample2_color": {
        "label":   "Sample 2 Color",
        "tooltip": "Select color for Sample 2 scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "brown",
        "category": "Scans",
    },
    "sample2_alpha": {
        "label":   "Sample 2 Alpha",
        "tooltip": "Opacity for Sample 2 scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "calibrated_sample_color": {
        "label":   "Calibrated Sample Color",
        "tooltip": "Select color for Calibrated Sample scan trace",
        "type":    "combo",
        "options": TRACE_COLORS,
        "default": "black",
        "category": "Scans",
    },
    "calibrated_sample_alpha": {
        "label":   "Calibrated Sample Alpha",
        "tooltip": "Opacity for Calibrated Sample scan trace",
        "type":    "slider_numeric",
        "min":     0.0,
        "max":     1.0,
        "default": 0.7,
        "step":    0.05,
        "decimals": 2,
        "category": "Scans",
    },
    "impedance_display_mode": {
        "label":   "Plot Mode",
        "tooltip": "Choose whether impedance or calculated capacitance is shown in the impedance dashboard.",
        "category": "Display",
        "type":    "combo",
        "options": ["Impedance", "Capacitance"],
        "default": "Impedance",
    },
}