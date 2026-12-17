import numpy as np
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QSlider,
    QLabel,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QScrollArea,
    QSpinBox,
    QMessageBox,
)
from PyQt6.QtCore import Qt, QTimer

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure

from modeling_engines.base_modeling_dashboard import BaseModelingDashboard
from modeling_engines.fit_params import (
    bind_param_row,
    check_initial_guess,
    covariance_from_least_squares,
    describe_fit_quality,
    fit_record,
    format_value,
    param_stderr,
    param_value,
    set_param_value,
)
from modeling_engines.ea_absorption_fitter.math import (
    asymmetric_exciton,
    evaluate_total_model,
    linear_bg,
    normalize_section_counts,
    sigmoid_step,
)


class MplCanvas(FigureCanvas):
    def __init__(self, parent=None, width=6, height=5, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        self.axes = fig.add_subplot(111)
        super().__init__(fig)


class EAAbsorptionFitterDashboard(BaseModelingDashboard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = getattr(parent, 'parent_window', None)

        self.x_data = None
        self.y_data = None
        self.metadata = {}
        self._is_loading = False
        self.plot_mode = "standard"
        self.ax2 = None
        self.setAcceptDrops(True)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(1000)
        self.save_timer.timeout.connect(self.save_parameters_to_session)

        self.slider_registry = {}
        self.undo_stack = []
        self.last_fit = None   # fit_record() of the last fit, saved with the experiment
        self.build_ui()

    def build_ui(self):
        self.bandgap_sections = []
        self.exciton_sections = []

        main_layout = QHBoxLayout(self)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_content = QWidget()
        controls_layout = QVBoxLayout(scroll_content)

        data_group = QGroupBox("Data Boundaries")
        data_lay = QVBoxLayout()
        range_lay = QHBoxLayout()
        range_lay.addWidget(QLabel("Min E (eV):"))
        self.spin_min_e = QDoubleSpinBox()
        self.spin_min_e.setRange(1.0, 4.5)
        self.spin_min_e.setValue(2.2)
        self.spin_min_e.setSingleStep(0.05)
        self.spin_min_e.valueChanged.connect(self.update_plots)
        range_lay.addWidget(self.spin_min_e)

        range_lay.addWidget(QLabel("Max E (eV):"))
        self.spin_max_e = QDoubleSpinBox()
        self.spin_max_e.setRange(1.0, 4.5)
        self.spin_max_e.setValue(3.1)
        self.spin_max_e.setSingleStep(0.05)
        self.spin_max_e.valueChanged.connect(self.update_plots)
        range_lay.addWidget(self.spin_max_e)
        data_lay.addLayout(range_lay)
        data_group.setLayout(data_lay)
        controls_layout.addWidget(data_group)

        structure_group = QGroupBox("Model Structure")
        structure_lay = QVBoxLayout()

        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Bandgap Continuum Count:"))
        self.bandgap_count_spin = QSpinBox()
        self.bandgap_count_spin.setRange(0, 6)
        self.bandgap_count_spin.setValue(1)
        self.bandgap_count_spin.valueChanged.connect(self.rebuild_bandgap_sections)
        count_row.addWidget(self.bandgap_count_spin)
        structure_lay.addLayout(count_row)

        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Exciton Peak Count:"))
        self.exciton_count_spin = QSpinBox()
        self.exciton_count_spin.setRange(0, 6)
        self.exciton_count_spin.setValue(2)
        self.exciton_count_spin.valueChanged.connect(self.rebuild_exciton_sections)
        count_row.addWidget(self.exciton_count_spin)
        structure_lay.addLayout(count_row)

        structure_group.setLayout(structure_lay)
        controls_layout.addWidget(structure_group)

        self.bandgap_sections_widget = QWidget()
        self.bandgap_sections_layout = QVBoxLayout(self.bandgap_sections_widget)
        controls_layout.addWidget(self.bandgap_sections_widget)

        self.exciton_sections_widget = QWidget()
        self.exciton_sections_layout = QVBoxLayout(self.exciton_sections_widget)
        controls_layout.addWidget(self.exciton_sections_widget)

        self.rebuild_bandgap_sections(self.bandgap_count_spin.value())
        self.rebuild_exciton_sections(self.exciton_count_spin.value())

        self.deriv_mix_group = QGroupBox("Derivative Scaling")
        self.deriv_mix_layout = QVBoxLayout(self.deriv_mix_group)
        self.deriv_section_controls = []

        self.deriv_section_widget = QWidget()
        self.deriv_section_layout = QVBoxLayout(self.deriv_section_widget)
        self.deriv_mix_layout.addWidget(self.deriv_section_widget)

        self.ea_voltage_combo = QComboBox()
        self.ea_voltage_combo.currentIndexChanged.connect(self._on_ea_voltage_changed)
        self.deriv_mix_layout.addWidget(QLabel("EA voltage to display:"))
        self.deriv_mix_layout.addWidget(self.ea_voltage_combo)

        controls_layout.addWidget(self.deriv_mix_group)
        self.deriv_mix_group.setVisible(False)

        self._rebuild_derivative_section_controls()

        self.global_fit_weight_group = QGroupBox("Global Fit Weighting")
        self.global_fit_weight_layout = QVBoxLayout(self.global_fit_weight_group)

        abs_weight_row = QHBoxLayout()
        abs_weight_row.addWidget(QLabel("ABS weight:"))
        self.global_abs_weight = QDoubleSpinBox()
        self.global_abs_weight.setRange(0.01, 1000.0)
        self.global_abs_weight.setDecimals(3)
        self.global_abs_weight.setValue(1.0)
        abs_weight_row.addWidget(self.global_abs_weight)
        self.global_fit_weight_layout.addLayout(abs_weight_row)

        ea_weight_row = QHBoxLayout()
        ea_weight_row.addWidget(QLabel("EA weight:"))
        self.global_ea_weight = QDoubleSpinBox()
        self.global_ea_weight.setRange(0.01, 1000.0)
        self.global_ea_weight.setDecimals(3)
        self.global_ea_weight.setValue(1.0)
        ea_weight_row.addWidget(self.global_ea_weight)
        self.global_fit_weight_layout.addLayout(ea_weight_row)

        controls_layout.addWidget(self.global_fit_weight_group)

        self.btn_fit = QPushButton("Run Scipy Math Optimization")
        self.btn_fit.setStyleSheet("font-weight: bold; background-color: #2E7D32; color: white; padding: 10px;")
        self.btn_fit.clicked.connect(self.execute_fit)
        self._refresh_fit_button_state()
        controls_layout.addWidget(self.btn_fit)

        self.btn_global_fit = QPushButton("Run Global Optimization")
        self.btn_global_fit.setStyleSheet("font-weight: bold; background-color: #1565C0; color: white; padding: 10px;")
        self.btn_global_fit.clicked.connect(self.execute_global_fit)
        controls_layout.addWidget(self.btn_global_fit)

        self.btn_undo = QPushButton("Undo Last Fit")
        self.btn_undo.setStyleSheet("font-weight: bold; background-color: #B71C1C; color: white; padding: 10px;")
        self.btn_undo.clicked.connect(self.undo_last_fit)
        controls_layout.addWidget(self.btn_undo)

        self.btn_toggle_plot = QPushButton("Toggle Derivative Plot")
        self.btn_toggle_plot.clicked.connect(self.toggle_plot_mode)
        controls_layout.addWidget(self.btn_toggle_plot)

        self._apply_plot_mode_visibility()

        self.lbl_results = QLabel("Adjust parameters visually. Watch the Urbach E slider alter the low-energy shoulder.")
        self.lbl_results.setWordWrap(True)
        controls_layout.addWidget(self.lbl_results)
        controls_layout.addStretch()

        scroll_area.setWidget(scroll_content)
        main_layout.addWidget(scroll_area, stretch=1)

        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)

        self.canvas = MplCanvas(self, width=7, height=6)
        self.toolbar = NavigationToolbar(self.canvas, self)

        right_layout.addWidget(self.toolbar)
        right_layout.addWidget(self.canvas)

        main_layout.addWidget(right_widget, stretch=2)

    def create_slider_row(self, parent_layout, label_text, s_min, s_max, s_init, scale):
        row = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setMinimumWidth(100)
        row.addWidget(lbl)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(s_min, s_max)
        slider.setValue(s_init)

        val_lbl = QLabel()
        val_lbl.setMinimumWidth(110)
        lock_cb = QCheckBox("Lock")

        d = {"slider": slider, "scale": scale, "label": val_lbl, "lock": lock_cb}
        # The exact value lives in d["value"]; bind before connecting update_plots.
        bind_param_row(d, s_init * scale, name=label_text.rstrip(":"))
        slider.valueChanged.connect(self.update_plots)
        lock_cb.toggled.connect(self.update_plots)

        row.addWidget(slider)
        row.addWidget(val_lbl)
        row.addWidget(lock_cb)
        parent_layout.addLayout(row)
        return d

    def capture_bandgap_state(self):
        state = []
        for section in self.bandgap_sections:
            state.append({
                "enabled": section["group"].isChecked(),
                "values": {
                    key: self.get_val(section[key])
                    for key in ("m", "b", "amp", "eg", "dx")
                },
                "errors": {
                    key: param_stderr(section[key])
                    for key in ("m", "b", "amp", "eg", "dx")
                },
                "locks": {
                    key: section[key]["lock"].isChecked()
                    for key in ("m", "b", "amp", "eg", "dx")
                    if key in section
                }
            })
        return state

    def capture_exciton_state(self):
        state = []
        for section in self.exciton_sections:
            state.append({
                "enabled": section["group"].isChecked(),
                "values": {
                    key: self.get_val(section[key])
                    for key in ("amp", "cen", "wid", "eta", "asym")
                },
                "errors": {
                    key: param_stderr(section[key])
                    for key in ("amp", "cen", "wid", "eta", "asym")
                },
                "locks": {
                    key: section[key]["lock"].isChecked()
                    for key in ("amp", "cen", "wid", "eta", "asym")
                    if key in section
                }
            })
        return state

    def restore_bandgap_state(self, state):
        for idx, section_state in enumerate(state[:len(self.bandgap_sections)]):
            section = self.bandgap_sections[idx]
            section["group"].setChecked(section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in section_state.get("values", {}).items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in section_state.get("locks", {}).items():
                if key in section:
                    section[key]["lock"].setChecked(is_locked)

    def restore_exciton_state(self, state):
        for idx, section_state in enumerate(state[:len(self.exciton_sections)]):
            section = self.exciton_sections[idx]
            section["group"].setChecked(section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in section_state.get("values", {}).items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in section_state.get("locks", {}).items():
                if key in section:
                    section[key]["lock"].setChecked(is_locked)

    def rebuild_bandgap_sections(self, count):
        count, _ = normalize_section_counts(count, self.exciton_count_spin.value() if hasattr(self, 'exciton_count_spin') else 0)
        saved_state = self.capture_bandgap_state()
        self.bandgap_sections = []

        while self.bandgap_sections_layout.count():
            item = self.bandgap_sections_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for idx in range(count):
            group = QGroupBox(f"Bandgap Continuum {idx + 1}")
            group.setCheckable(True)
            group.setChecked(True)
            group.toggled.connect(self.update_plots)
            layout = QVBoxLayout()
            section = {
                "group": group,
                "m": self.create_slider_row(layout, "Slope (m):", -200, 200, 0, 0.01),
                "b": self.create_slider_row(layout, "Intercept (b):", -500, 500, 40 if idx == 0 else 30, 0.01),
                "amp": self.create_slider_row(layout, "Gap Step Amp:", 0, 400, 80 if idx == 0 else 50, 0.01),
                "eg": self.create_slider_row(layout, "Bandgap Eg (eV):", 1500, 4000, 2830 if idx == 0 else 2800 + idx * 50, 0.001),
                "dx": self.create_slider_row(layout, "Step Curve (dx):", 2, 300, 20 if idx == 0 else 15, 0.001),
            }
            section["m"]["lock"].setChecked(True)
            if idx < len(saved_state):
                section["group"].setChecked(saved_state[idx].get("enabled", True))
                errors = saved_state[idx].get("errors") or {}
                for key, value in saved_state[idx].get("values", {}).items():
                    if key in section:
                        self.set_val(section[key], value, errors.get(key))
            group.setLayout(layout)
            self.bandgap_sections_layout.addWidget(group)
            self.bandgap_sections.append(section)

        if self.bandgap_sections:
            first = self.bandgap_sections[0]
            self.bg_m = first["m"]
            self.bg_b = first["b"]
            self.step_amp = first["amp"]
            self.step_eg = first["eg"]
            self.step_dx = first["dx"]

        self._rebuild_derivative_section_controls()
        self.update_plots()

    def rebuild_exciton_sections(self, count):
        _, count = normalize_section_counts(self.bandgap_count_spin.value() if hasattr(self, 'bandgap_count_spin') else 0, count)
        saved_state = self.capture_exciton_state()
        self.exciton_sections = []

        while self.exciton_sections_layout.count():
            item = self.exciton_sections_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for idx in range(count):
            group = QGroupBox(f"Exciton Peak {idx + 1}")
            group.setCheckable(True)
            group.setChecked(idx == 0)
            group.toggled.connect(self.update_plots)
            layout = QVBoxLayout()
            section = {
                "group": group,
                "amp": self.create_slider_row(layout, "Amplitude:", 0, 500, 120 if idx == 0 else 40, 0.01),
                "cen": self.create_slider_row(layout, "Center (eV):", 1000, 4000, 2560 if idx == 0 else 2600 + idx * 40, 0.001),
                "wid": self.create_slider_row(layout, "Total Width:", 2, 200, 15 if idx == 0 else 20, 0.001),
                "eta": self.create_slider_row(layout, "Lorentz Mix (η):", 0, 100, 20 if idx == 0 else 50, 0.01),
                "asym": self.create_slider_row(layout, "Asymmetry Ratio:", -100, 100, 0, 0.01),
            }
            section["asym"]["lock"].setChecked(True)
            if idx < len(saved_state):
                section["group"].setChecked(saved_state[idx].get("enabled", idx == 0))
                errors = saved_state[idx].get("errors") or {}
                for key, value in saved_state[idx].get("values", {}).items():
                    if key in section:
                        self.set_val(section[key], value, errors.get(key))
            group.setLayout(layout)
            self.exciton_sections_layout.addWidget(group)
            self.exciton_sections.append(section)

        if self.exciton_sections:
            first = self.exciton_sections[0]
            self.p1_group = self.exciton_sections[0]["group"]
            self.p1_amp = first["amp"]
            self.p1_cen = first["cen"]
            self.p1_wid = first["wid"]
            self.p1_eta = first["eta"]
            self.p1_asym = first["asym"]

        if len(self.exciton_sections) > 1:
            second = self.exciton_sections[1]
            self.p2_group = second["group"]
            self.p2_amp = second["amp"]
            self.p2_cen = second["cen"]
            self.p2_wid = second["wid"]
            self.p2_eta = second["eta"]
            self.p2_asym = second["asym"]

        self._rebuild_derivative_section_controls()
        self.update_plots()

    def get_val(self, d):
        return param_value(d)

    def set_val(self, d, val, stderr=None):
        set_param_value(d, val, stderr)

    # Derivative weights are dimensionless multipliers of normalised derivative curves.
    DERIV_WEIGHT_BOUNDS = (-2000.0, 2000.0)

    PARAM_DISPLAY = {
        "m": "slope m", "b": "intercept b", "amp": "amplitude", "eg": "E_g (eV)",
        "dx": "step width dx (eV)", "cen": "center (eV)", "wid": "width (eV)",
        "eta": "Lorentz mix η", "asym": "asymmetry ratio",
    }

    @staticmethod
    def fit_bounds(min_e, max_e):
        """(lower, upper) fit bounds per section parameter; energies and widths in eV."""
        return {
            "m": (-10, 10), "b": (-5, 5), "amp": (0, np.inf), "eg": (min_e, max_e), "dx": (0.002, 0.3),
            "cen": (min_e, max_e), "wid": (0.002, 0.4), "eta": (0.0, 1.0), "asym": (-1.0, 1.0),
        }

    @classmethod
    def param_display_name(cls, key):
        """'bandgap_0_eg' -> 'Bandgap 1 E_g (eV)'; 'deriv_exciton_1_2nd' -> 'Exciton 2 2nd-derivative weight'."""
        parts = key.split("_")
        if parts[0] == "deriv":
            return f"{parts[1].capitalize()} {int(parts[2]) + 1} {parts[3]}-derivative weight"
        name = "_".join(parts[2:])
        return f"{parts[0].capitalize()} {int(parts[1]) + 1} {cls.PARAM_DISPLAY.get(name, name)}"

    def _fit_summary(self, title):
        record = self.last_fit
        lines = [f"<b>{title}</b> (± = 1σ standard error from the fit covariance):"]
        for key, value, err in zip(record["names"], record["values"], record["stderr"]):
            text = format_value(value, err, digits=4) if err is not None else f"{value:.4f} ± n/a"
            lines.append(f"{self.param_display_name(key)} = {text}")
        lines.append(describe_fit_quality(record))
        return "<br>".join(lines)

    def _rebuild_derivative_section_controls(self):
        if not hasattr(self, "deriv_section_layout"):
            return

        while self.deriv_section_layout.count():
            item = self.deriv_section_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.deriv_section_controls = []

        for idx, section in enumerate(self.bandgap_sections):
            label = f"Bandgap {idx + 1}"
            section_group = QGroupBox(label)
            section_group.setCheckable(True)
            section_group.setChecked(True)
            section_group.toggled.connect(self.update_plots)
            section_layout = QVBoxLayout(section_group)
            controls = {
                "0th": self.create_slider_row(section_layout, "0th:", -500, 500, 0, 0.01),
                "1st": self.create_slider_row(section_layout, "1st:", -500, 500, 100, 0.01),
                "2nd": self.create_slider_row(section_layout, "2nd:", -500, 500, 100, 0.01),
            }
            section_group.setLayout(section_layout)
            self.deriv_section_layout.addWidget(section_group)
            self.deriv_section_controls.append({
                "type": "bandgap",
                "index": idx,
                "widget": section_group,
                "enabled": section_group.isChecked(),
                "scales": controls,
            })

        for idx, section in enumerate(self.exciton_sections):
            label = f"Exciton {idx + 1}"
            section_group = QGroupBox(label)
            section_group.setCheckable(True)
            section_group.setChecked(True)
            section_group.toggled.connect(self.update_plots)
            section_layout = QVBoxLayout(section_group)
            controls = {
                "0th": self.create_slider_row(section_layout, "0th:", -500, 500, 0, 0.01),
                "1st": self.create_slider_row(section_layout, "1st:", -500, 500, 100, 0.01),
                "2nd": self.create_slider_row(section_layout, "2nd:", -500, 500, 100, 0.01),
            }
            section_group.setLayout(section_layout)
            self.deriv_section_layout.addWidget(section_group)
            self.deriv_section_controls.append({
                "type": "exciton",
                "index": idx,
                "widget": section_group,
                "enabled": section_group.isChecked(),
                "scales": controls,
            })

    def _get_derivative_section_values(self, section_type, index):
        for entry in self.deriv_section_controls:
            if entry["type"] == section_type and entry["index"] == index:
                return entry["scales"]
        return {}

    def _get_derivative_section_weight(self, section_type, index, order):
        controls = self._get_derivative_section_values(section_type, index)
        if order not in controls:
            return 0.0
        return self.get_val(controls[order])

    def capture_state_snapshot(self):
        def capture_section_state(sections):
            out = []
            for section in sections:
                values = {}
                errors = {}
                locks = {}
                for key in section.keys():
                    if key == "group":
                        continue
                    values[key] = self.get_val(section[key])
                    errors[key] = param_stderr(section[key])
                    locks[key] = section[key]["lock"].isChecked()
                out.append({
                    "enabled": section["group"].isChecked(),
                    "values": values,
                    "errors": errors,
                    "locks": locks,
                })
            return out

        derivative_sections = []
        for entry in self.deriv_section_controls:
            derivative_sections.append({
                "type": entry["type"],
                "index": entry["index"],
                "enabled": entry["widget"].isChecked(),
                "weights": {
                    order: self.get_val(control)
                    for order, control in entry["scales"].items()
                },
                "weight_errors": {
                    order: param_stderr(control)
                    for order, control in entry["scales"].items()
                },
            })

        return {
            "min_e": self.spin_min_e.value(),
            "max_e": self.spin_max_e.value(),
            "bandgap_count": self.bandgap_count_spin.value(),
            "exciton_count": self.exciton_count_spin.value(),
            "bandgaps": capture_section_state(self.bandgap_sections),
            "excitons": capture_section_state(self.exciton_sections),
            "derivative_sections": derivative_sections,
            "selected_ea_voltage": self.ea_voltage_combo.currentText() if hasattr(self, "ea_voltage_combo") else "",
            "plot_mode": self.plot_mode,
            "last_fit": self.last_fit,
        }

    def restore_state_snapshot(self, state):
        if not isinstance(state, dict):
            return

        self.spin_min_e.setValue(state.get("min_e", self.spin_min_e.value()))
        self.spin_max_e.setValue(state.get("max_e", self.spin_max_e.value()))
        self.bandgap_count_spin.blockSignals(True)
        self.exciton_count_spin.blockSignals(True)
        self.bandgap_count_spin.setValue(state.get("bandgap_count", self.bandgap_count_spin.value()))
        self.exciton_count_spin.setValue(state.get("exciton_count", self.exciton_count_spin.value()))
        self.bandgap_count_spin.blockSignals(False)
        self.exciton_count_spin.blockSignals(False)

        for idx, section_state in enumerate(state.get("bandgaps", [])[:len(self.bandgap_sections)]):
            section = self.bandgap_sections[idx]
            self._set_group_checked(section["group"], section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in section_state.get("values", {}).items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in section_state.get("locks", {}).items():
                if key in section:
                    section[key]["lock"].setChecked(is_locked)

        for idx, section_state in enumerate(state.get("excitons", [])[:len(self.exciton_sections)]):
            section = self.exciton_sections[idx]
            self._set_group_checked(section["group"], section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in section_state.get("values", {}).items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in section_state.get("locks", {}).items():
                if key in section:
                    section[key]["lock"].setChecked(is_locked)

        for item in self.deriv_section_controls:
            if item["type"] == "bandgap" and item["index"] < len(self.bandgap_sections):
                item["widget"].setChecked(self.bandgap_sections[item["index"]]["group"].isChecked())
            elif item["type"] == "exciton" and item["index"] < len(self.exciton_sections):
                item["widget"].setChecked(self.exciton_sections[item["index"]]["group"].isChecked())

        for entry in state.get("derivative_sections", []):
            kind = entry.get("type")
            idx = entry.get("index", 0)
            weights = entry.get("weights", {})
            if kind == "bandgap" and idx < len(self.bandgap_sections):
                controls = self._get_derivative_section_values(kind, idx)
                for order, value in weights.items():
                    if order in controls:
                        self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                for item in self.deriv_section_controls:
                    if item["type"] == kind and item["index"] == idx:
                        item["widget"].setChecked(bool(entry.get("enabled", item["widget"].isChecked())))
                        break
            elif kind == "exciton" and idx < len(self.exciton_sections):
                controls = self._get_derivative_section_values(kind, idx)
                for order, value in weights.items():
                    if order in controls:
                        self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                for item in self.deriv_section_controls:
                    if item["type"] == kind and item["index"] == idx:
                        item["widget"].setChecked(bool(entry.get("enabled", item["widget"].isChecked())))
                        break

        selected_voltage = state.get("selected_ea_voltage")
        if selected_voltage and hasattr(self, "ea_voltage_combo"):
            index = self.ea_voltage_combo.findText(str(selected_voltage))
            if index >= 0:
                self.ea_voltage_combo.setCurrentIndex(index)

        requested_mode = state.get("plot_mode", self.plot_mode)
        if requested_mode != self.plot_mode:
            self.plot_mode = requested_mode
            self.btn_toggle_plot.setText("Switch to Standard Plot" if requested_mode == "derivatives" else "Toggle Derivative Plot")
        self._apply_plot_mode_visibility()
        self.last_fit = state.get("last_fit")

        self.update_plots()

    def undo_last_fit(self):
        if not self.undo_stack:
            self.lbl_results.setText("No previous fit state to undo.")
            return

        state = self.undo_stack.pop()
        self.restore_state_snapshot(state)
        self.lbl_results.setText("Last optimization was undone.")

    def _group_is_checked(self, group, default=False):
        if group is None:
            return default
        try:
            return bool(group.isChecked())
        except (RuntimeError, ReferenceError):
            return default

    def _set_group_checked(self, group, value):
        if group is None:
            return
        try:
            group.setChecked(value)
        except (RuntimeError, ReferenceError):
            pass

    def gather_all_parameters(self):
        bandgaps = []
        for section in self.bandgap_sections:
            bandgaps.append({
                "enabled": section["group"].isChecked(),
                "m": self.get_val(section["m"]),
                "b": self.get_val(section["b"]),
                "amp": self.get_val(section["amp"]),
                "eg": self.get_val(section["eg"]),
                "dx": self.get_val(section["dx"]),
                "errors": {key: param_stderr(section[key]) for key in ("m", "b", "amp", "eg", "dx")},
                "locks": {
                    "m": section["m"]["lock"].isChecked(),
                    "b": section["b"]["lock"].isChecked(),
                    "amp": section["amp"]["lock"].isChecked(),
                    "eg": section["eg"]["lock"].isChecked(),
                    "dx": section["dx"]["lock"].isChecked(),
                },
            })

        excitons = []
        for section in self.exciton_sections:
            excitons.append({
                "enabled": section["group"].isChecked(),
                "amp": self.get_val(section["amp"]),
                "cen": self.get_val(section["cen"]),
                "wid": self.get_val(section["wid"]),
                "eta": self.get_val(section["eta"]),
                "asym": self.get_val(section["asym"]),
                "errors": {key: param_stderr(section[key]) for key in ("amp", "cen", "wid", "eta", "asym")},
                "locks": {
                    "amp": section["amp"]["lock"].isChecked(),
                    "cen": section["cen"]["lock"].isChecked(),
                    "wid": section["wid"]["lock"].isChecked(),
                    "eta": section["eta"]["lock"].isChecked(),
                    "asym": section["asym"]["lock"].isChecked(),
                },
            })

        derivative_sections = []
        for entry in self.deriv_section_controls:
            derivative_sections.append({
                "type": entry["type"],
                "index": entry["index"],
                "enabled": entry["widget"].isChecked(),
                "weights": {
                    order: self.get_val(control)
                    for order, control in entry["scales"].items()
                },
                "weight_errors": {
                    order: param_stderr(control)
                    for order, control in entry["scales"].items()
                },
            })

        return {"bandgaps": bandgaps, "excitons": excitons,
                "derivative_sections": derivative_sections,
                "selected_ea_voltage": self.ea_voltage_combo.currentText() if hasattr(self, "ea_voltage_combo") else ""}

    def apply_fit_snapshot(self, fit_data):
        if not isinstance(fit_data, dict):
            return

        self.undo_stack.append(self.capture_state_snapshot())
        if len(self.undo_stack) > 10:
            self.undo_stack.pop(0)

        params = fit_data.get("params", fit_data)
        if not isinstance(params, dict):
            return

        if "min_e" in fit_data:
            self.spin_min_e.setValue(float(fit_data["min_e"]))
        if "max_e" in fit_data:
            self.spin_max_e.setValue(float(fit_data["max_e"]))

        bandgaps = params.get("bandgaps", [])
        excitons = params.get("excitons", [])

        self.bandgap_count_spin.blockSignals(True)
        self.exciton_count_spin.blockSignals(True)
        self.bandgap_count_spin.setValue(len(bandgaps))
        self.exciton_count_spin.setValue(len(excitons))
        self.bandgap_count_spin.blockSignals(False)
        self.exciton_count_spin.blockSignals(False)

        self.rebuild_bandgap_sections(len(bandgaps))
        self.rebuild_exciton_sections(len(excitons))

        for idx, section_state in enumerate(bandgaps[: len(self.bandgap_sections)]):
            section = self.bandgap_sections[idx]
            values = section_state.get("values", section_state)
            locks = section_state.get("locks", {})
            self._set_group_checked(section["group"], section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in values.items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in locks.items():
                if key in section:
                    section[key]["lock"].setChecked(bool(is_locked))

        for idx, section_state in enumerate(excitons[: len(self.exciton_sections)]):
            section = self.exciton_sections[idx]
            values = section_state.get("values", section_state)
            locks = section_state.get("locks", {})
            self._set_group_checked(section["group"], section_state.get("enabled", True))
            errors = section_state.get("errors") or {}
            for key, value in values.items():
                if key in section:
                    self.set_val(section[key], value, errors.get(key))
            for key, is_locked in locks.items():
                if key in section:
                    section[key]["lock"].setChecked(bool(is_locked))

        for item in self.deriv_section_controls:
            if item["type"] == "bandgap" and item["index"] < len(self.bandgap_sections):
                item["widget"].setChecked(self.bandgap_sections[item["index"]]["group"].isChecked())
            elif item["type"] == "exciton" and item["index"] < len(self.exciton_sections):
                item["widget"].setChecked(self.exciton_sections[item["index"]]["group"].isChecked())

        derivative_sections = params.get("derivative_sections", [])
        for entry in derivative_sections:
            kind = entry.get("type")
            idx = int(entry.get("index", 0))
            weights = entry.get("weights", {})
            if kind == "bandgap" and idx < len(self.bandgap_sections):
                controls = self._get_derivative_section_values(kind, idx)
                for order, value in weights.items():
                    if order in controls:
                        self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                for item in self.deriv_section_controls:
                    if item["type"] == kind and item["index"] == idx:
                        item["widget"].setChecked(bool(entry.get("enabled", item["widget"].isChecked())))
                        break
            elif kind == "exciton" and idx < len(self.exciton_sections):
                controls = self._get_derivative_section_values(kind, idx)
                for order, value in weights.items():
                    if order in controls:
                        self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                for item in self.deriv_section_controls:
                    if item["type"] == kind and item["index"] == idx:
                        item["widget"].setChecked(bool(entry.get("enabled", item["widget"].isChecked())))
                        break

        if "selected_ea_voltage" in params and hasattr(self, "ea_voltage_combo"):
            index = self.ea_voltage_combo.findText(str(params["selected_ea_voltage"]))
            if index >= 0:
                self.ea_voltage_combo.setCurrentIndex(index)

        self.update_plots()

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            text = event.mimeData().text().strip()
            if text and text.lower().endswith(".json"):
                event.acceptProposedAction()

    def dropEvent(self, event):
        text = event.mimeData().text().strip()
        if not text:
            return

        from pathlib import Path
        path = Path(text)
        if not path.exists():
            QMessageBox.warning(self, "Invalid Drop", "That dragged item is not a valid experiment file.")
            return

        data = {}
        try:
            import json
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            QMessageBox.warning(self, "Invalid Drop", "Could not read the dropped experiment file.")
            return

        fit_data = data.get("analysis_settings", {}).get("ea_absorption_fitter_data")
        if not fit_data:
            QMessageBox.information(self, "No Saved EA Fit", f"{path.name} does not contain a saved EA absorption fit to copy.")
            return

        reply = QMessageBox.question(
            self,
            "Copy Fit from Sample",
            f"Copy the saved fit from '{data.get('core', {}).get('experiment_name', path.stem)}' onto the current model?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.apply_fit_snapshot(fit_data)
            QMessageBox.information(self, "Fit Copied", "The saved fit has been applied to the current model.")
            event.acceptProposedAction()
            return

        event.ignore()

    def _on_ea_voltage_changed(self, index):
        if not hasattr(self, "ea_voltage_options"):
            return
        if index < 0 or index >= self.ea_voltage_combo.count():
            return
        label = self.ea_voltage_combo.itemText(index)
        if label in self.ea_voltage_options:
            self.ea_x_data, self.ea_y_data = self.ea_voltage_options[label]
            self.update_plots()

    def _refresh_ea_voltage_options(self, metadata_dict=None):
        if not hasattr(self, "ea_voltage_combo"):
            return

        self.ea_voltage_options = {}
        self.ea_voltage_combo.blockSignals(True)
        self.ea_voltage_combo.clear()

        default_x = np.asarray(getattr(self, "ea_x_data", []), dtype=float)
        default_y = np.asarray(getattr(self, "ea_y_data", []), dtype=float)
        if default_x.size and default_y.size:
            self.ea_voltage_options["Current EA scan"] = (default_x, default_y)

        metadata = metadata_dict or getattr(self, "metadata", {})
        traces = []
        try:
            from processors.factory import get_processor
            processor = get_processor("Absorption", self.parent_window)
            data_files = metadata.get("data_files", {}).copy()
            if "transmission_file" in data_files and "sample_file" not in data_files:
                data_files["sample_file"] = data_files["transmission_file"]
            temp_metadata = metadata.copy()
            temp_metadata["data_files"] = data_files
            settings = temp_metadata.get("analysis_settings", {})
            traces = processor._load_traces(temp_metadata, settings=settings)
        except Exception:
            traces = []

        for idx, trace in enumerate(traces):
            label = trace.get("label") or trace.get("voltage") or f"EA trace {idx + 1}"
            x_vals = np.asarray(trace.get("wavelengths", []), dtype=float)
            y_vals = np.asarray(trace.get("ea", []), dtype=float)
            if x_vals.size and y_vals.size:
                self.ea_voltage_options[str(label)] = (x_vals, y_vals)

        if self.ea_voltage_options:
            for label in self.ea_voltage_options:
                self.ea_voltage_combo.addItem(str(label))
            self.ea_voltage_combo.setEnabled(True)
            if "Current EA scan" in self.ea_voltage_options and self.ea_voltage_combo.findText("Current EA scan") >= 0:
                self.ea_voltage_combo.setCurrentText("Current EA scan")
            else:
                self.ea_voltage_combo.setCurrentIndex(0)
            self._on_ea_voltage_changed(self.ea_voltage_combo.currentIndex())
        else:
            self.ea_voltage_combo.addItem("Current EA scan")
            self.ea_voltage_combo.setEnabled(False)
            self.ea_voltage_combo.setCurrentIndex(0)

        self.ea_voltage_combo.blockSignals(False)

    def set_active_data(self, x_data: np.ndarray, y_data: np.ndarray, metadata_dict: dict):
        self._is_loading = True
        self.metadata = metadata_dict
        self.last_fit = None
        self.ea_x_data = x_data
        self.ea_y_data = y_data

        try:
            from processors.factory import get_processor
            processor = get_processor("Absorption", self.parent_window)

            data_files = metadata_dict.get("data_files", {}).copy()
            if "transmission_file" in data_files and "sample_file" not in data_files:
                data_files["sample_file"] = data_files["transmission_file"]

            temp_metadata = metadata_dict.copy()
            temp_metadata["data_files"] = data_files
            settings = temp_metadata.get("analysis_settings", {})

            traces = processor._load_traces(temp_metadata, settings=settings)
            if traces:
                from processors.fit_input import fit_input
                # Absorbance (OD) in the wavelength window, x in eV; no display options.
                abs_x, abs_y = fit_input(traces[0]["wavelengths"], traces[0]["absorbance"], settings)
                self.x_data = abs_x
                self.y_data = abs_y
            else:
                self.x_data = x_data
                self.y_data = y_data
        except Exception:
            self.x_data = x_data
            self.y_data = y_data

        self._refresh_ea_voltage_options(metadata_dict)

        if self.x_data is not None and len(self.x_data) > 0:
            self.spin_min_e.setValue(float(np.min(self.x_data)))
            self.spin_max_e.setValue(float(np.max(self.x_data)))

        saved_data = self.metadata.get("analysis_settings", {}).get("ea_absorption_fitter_data")
        if saved_data:
            if "min_e" in saved_data:
                self.spin_min_e.setValue(saved_data["min_e"])
            if "max_e" in saved_data:
                self.spin_max_e.setValue(saved_data["max_e"])

            self.last_fit = saved_data.get("last_fit")
            saved_params = saved_data.get("params")
            if isinstance(saved_params, dict):
                bandgaps = saved_params.get("bandgaps", [])
                excitons = saved_params.get("excitons", [])
                count_b = len(bandgaps)
                count_e = len(excitons) if excitons else 0
                if count_b > 0:
                    self.bandgap_count_spin.setValue(count_b)
                if count_e > 0:
                    self.exciton_count_spin.setValue(count_e)
                for idx, section in enumerate(bandgaps[: self.bandgap_count_spin.value()]):
                    group = self.bandgap_sections[idx]["group"] if idx < len(self.bandgap_sections) else None
                    if group is not None:
                        group.setChecked(section.get("enabled", True))
                        for key, widget_key in (("m", "m"), ("b", "b"), ("amp", "amp"), ("eg", "eg"), ("dx", "dx")):
                            if key in section and widget_key in self.bandgap_sections[idx]:
                                self.set_val(self.bandgap_sections[idx][widget_key], section[key], (section.get("errors") or {}).get(key))
                            if "locks" in section and key in section["locks"] and widget_key in self.bandgap_sections[idx]:
                                self.bandgap_sections[idx][widget_key]["lock"].setChecked(section["locks"][key])
                for idx, section in enumerate(excitons[: self.exciton_count_spin.value()]):
                    group = self.exciton_sections[idx]["group"] if idx < len(self.exciton_sections) else None
                    if group is not None:
                        group.setChecked(section.get("enabled", True))
                        for key, widget_key in (("amp", "amp"), ("cen", "cen"), ("wid", "wid"), ("eta", "eta"), ("asym", "asym")):
                            if key in section and widget_key in self.exciton_sections[idx]:
                                self.set_val(self.exciton_sections[idx][widget_key], section[key], (section.get("errors") or {}).get(key))
                            if "locks" in section and key in section["locks"] and widget_key in self.exciton_sections[idx]:
                                self.exciton_sections[idx][widget_key]["lock"].setChecked(section["locks"][key])

                if "selected_ea_voltage" in saved_params and hasattr(self, "ea_voltage_combo"):
                    index = self.ea_voltage_combo.findText(str(saved_params["selected_ea_voltage"]))
                    if index >= 0:
                        self.ea_voltage_combo.setCurrentIndex(index)
                derivative_sections = saved_params.get("derivative_sections", [])
                for entry in derivative_sections:
                    kind = entry.get("type")
                    idx = int(entry.get("index", 0))
                    weights = entry.get("weights", {})
                    if kind == "bandgap" and idx < len(self.bandgap_sections):
                        controls = self._get_derivative_section_values(kind, idx)
                        for order, value in weights.items():
                            if order in controls:
                                self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                        for item in self.deriv_section_controls:
                            if item["type"] == kind and item["index"] == idx:
                                item["widget"].setChecked(bool(entry.get("enabled", True)))
                                break
                    elif kind == "exciton" and idx < len(self.exciton_sections):
                        controls = self._get_derivative_section_values(kind, idx)
                        for order, value in weights.items():
                            if order in controls:
                                self.set_val(controls[order], float(value), (entry.get("weight_errors") or {}).get(order))
                        for item in self.deriv_section_controls:
                            if item["type"] == kind and item["index"] == idx:
                                item["widget"].setChecked(bool(entry.get("enabled", True)))
                                break
            elif saved_params and len(saved_params) == 17:
                p1_on, a1, c1, w1, e1, eu1, p2_on, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx = saved_params
                self._set_group_checked(getattr(self, 'p1_group', None), p1_on)
                self._set_group_checked(getattr(self, 'p2_group', None), p2_on)

                widgets = []
                vals = []
                if hasattr(self, 'p1_asym'):
                    widgets.extend([self.p1_amp, self.p1_cen, self.p1_wid, self.p1_eta, self.p1_asym])
                    vals.extend([a1, c1, w1, e1, eu1])
                if hasattr(self, 'p2_asym'):
                    widgets.extend([self.p2_amp, self.p2_cen, self.p2_wid, self.p2_eta, self.p2_asym])
                    vals.extend([a2, c2, w2, e2, eu2])
                if hasattr(self, 'bg_m'):
                    widgets.extend([self.bg_m, self.bg_b, self.step_amp, self.step_eg, self.step_dx])
                    vals.extend([m, b, bg_amp, eg, dx])
                for wdg, val in zip(widgets, vals):
                    self.set_val(wdg, val)

        self._is_loading = False
        self.update_plots()

    def _refresh_fit_button_state(self):
        if self.plot_mode == "derivatives":
            self.btn_fit.setText("Run Derivative Fit Optimization")
        else:
            self.btn_fit.setText("Run Scipy Math Optimization")

    def _normalize_curve(self, values):
        arr = np.asarray(values, dtype=float)
        scale = np.max(np.abs(arr)) if np.size(arr) else 0.0
        if scale == 0.0 or not np.isfinite(scale):
            return arr
        return arr / scale

    def _feature_derivative_signal(self, x_values, section_type, index):
        if section_type == "bandgap":
            if index >= len(self.bandgap_sections):
                return None
            section = self.bandgap_sections[index]
            raw = linear_bg(x_values, self.get_val(section["m"]), self.get_val(section["b"]))
            raw += sigmoid_step(x_values, self.get_val(section["amp"]), self.get_val(section["eg"]), self.get_val(section["dx"]))
        elif section_type == "exciton":
            if index >= len(self.exciton_sections):
                return None
            section = self.exciton_sections[index]
            raw = asymmetric_exciton(
                x_values,
                self.get_val(section["amp"]),
                self.get_val(section["cen"]),
                self.get_val(section["wid"]),
                self.get_val(section["eta"]),
                self.get_val(section["asym"]),
            )
        else:
            return None

        d1 = np.gradient(raw, x_values)
        d2 = np.gradient(d1, x_values)
        return {
            "0th": self._normalize_curve(raw),
            "1st": self._normalize_curve(d1),
            "2nd": self._normalize_curve(d2),
        }

    def _build_model_state(self, overrides=None):
        overrides = overrides or {}
        model = {"bandgaps": [], "excitons": []}

        for idx, section in enumerate(self.bandgap_sections):
            entry = {
                "enabled": self._group_is_checked(section["group"], True),
                "m": self.get_val(section["m"]),
                "b": self.get_val(section["b"]),
                "amp": self.get_val(section["amp"]),
                "eg": self.get_val(section["eg"]),
                "dx": self.get_val(section["dx"]),
            }
            for param_name, widget_key in (("m", "m"), ("b", "b"), ("amp", "amp"), ("eg", "eg"), ("dx", "dx")):
                key = f"bandgap_{idx}_{param_name}"
                if key in overrides:
                    entry[param_name] = float(overrides[key])
            model["bandgaps"].append(entry)

        for idx, section in enumerate(self.exciton_sections):
            entry = {
                "enabled": self._group_is_checked(section["group"], False),
                "amp": self.get_val(section["amp"]),
                "cen": self.get_val(section["cen"]),
                "wid": self.get_val(section["wid"]),
                "eta": self.get_val(section["eta"]),
                "asym": self.get_val(section["asym"]),
            }
            for param_name, widget_key in (("amp", "amp"), ("cen", "cen"), ("wid", "wid"), ("eta", "eta"), ("asym", "asym")):
                key = f"exciton_{idx}_{param_name}"
                if key in overrides:
                    entry[param_name] = float(overrides[key])
            model["excitons"].append(entry)

        return model

    def _build_weighted_derivative_curve(self, x_values, model=None, override_weights=None):
        if model is None:
            model = self.gather_all_parameters()

        combined = np.zeros_like(np.asarray(x_values, dtype=float), dtype=float)
        weights_lookup = override_weights or {}

        for entry in self.deriv_section_controls:
            if not entry["widget"].isChecked():
                continue

            weight_map = weights_lookup.get((entry["type"], entry["index"]), {})
            if not weight_map:
                weight_map = {
                    order: self.get_val(entry["scales"][order])
                    for order in ("0th", "1st", "2nd")
                }

            signal = self._feature_derivative_signal(x_values, entry["type"], entry["index"])
            if signal is None:
                continue

            section_curve = (
                weight_map.get("0th", 0.0) * signal["0th"]
                + weight_map.get("1st", 0.0) * signal["1st"]
                + weight_map.get("2nd", 0.0) * signal["2nd"]
            )
            combined += section_curve

        return combined

    def _collect_global_fit_slots(self):
        free_slots, fixed_values, bounds_low, bounds_high = [], {}, [], []
        bounds = self.fit_bounds(self.spin_min_e.value(), self.spin_max_e.value())

        for idx, section in enumerate(self.bandgap_sections):
            if not self._group_is_checked(section["group"], True):
                continue
            for param_name, widget_key in (("m", "m"), ("b", "b"), ("amp", "amp"), ("eg", "eg"), ("dx", "dx")):
                key = f"bandgap_{idx}_{param_name}"
                widget = section[widget_key]
                if widget["lock"].isChecked():
                    fixed_values[key] = self.get_val(widget)
                else:
                    free_slots.append({"key": key, "widget": widget, "bounds": bounds[param_name]})
                    bounds_low.append(bounds[param_name][0])
                    bounds_high.append(bounds[param_name][1])

        for idx, section in enumerate(self.exciton_sections):
            if not self._group_is_checked(section["group"], False):
                continue
            for param_name, widget_key in (("amp", "amp"), ("cen", "cen"), ("wid", "wid"), ("eta", "eta"), ("asym", "asym")):
                key = f"exciton_{idx}_{param_name}"
                widget = section[widget_key]
                if widget["lock"].isChecked():
                    fixed_values[key] = self.get_val(widget)
                else:
                    free_slots.append({"key": key, "widget": widget, "bounds": bounds[param_name]})
                    bounds_low.append(bounds[param_name][0])
                    bounds_high.append(bounds[param_name][1])

        for entry in self.deriv_section_controls:
            if not entry["widget"].isChecked():
                continue
            for order in ("0th", "1st", "2nd"):
                key = f"deriv_{entry['type']}_{entry['index']}_{order}"
                widget = entry["scales"][order]
                if widget["lock"].isChecked():
                    fixed_values[key] = self.get_val(widget)
                else:
                    free_slots.append({"key": key, "widget": widget, "bounds": self.DERIV_WEIGHT_BOUNDS})
                    bounds_low.append(self.DERIV_WEIGHT_BOUNDS[0])
                    bounds_high.append(self.DERIV_WEIGHT_BOUNDS[1])

        return free_slots, fixed_values, bounds_low, bounds_high

    def _apply_global_fit_result(self, free_slots, result_x, stderr=None):
        if stderr is None:
            stderr = [None] * len(free_slots)
        for slot, value, err in zip(free_slots, result_x, stderr):
            self.set_val(slot["widget"], float(value), err)

    def _get_global_fit_weights(self):
        abs_weight = float(self.global_abs_weight.value()) if hasattr(self, "global_abs_weight") else 1.0
        ea_weight = float(self.global_ea_weight.value()) if hasattr(self, "global_ea_weight") else 1.0
        return max(abs_weight, 1e-6), max(ea_weight, 1e-6)

    def _apply_plot_mode_visibility(self):
        is_derivative = self.plot_mode == "derivatives"
        self.bandgap_sections_widget.setVisible(not is_derivative)
        self.exciton_sections_widget.setVisible(not is_derivative)
        self.deriv_mix_group.setVisible(is_derivative)
        self._refresh_fit_button_state()

    def toggle_plot_mode(self):
        if self.plot_mode == "standard":
            self.plot_mode = "derivatives"
            self.btn_toggle_plot.setText("Switch to Standard Plot")
        else:
            self.plot_mode = "standard"
            self.btn_toggle_plot.setText("Toggle Derivative Plot")
        self._apply_plot_mode_visibility()
        self.update_plots()

    def update_plots(self):
        if self.x_data is None or self.y_data is None:
            return

        min_e, max_e = self.spin_min_e.value(), self.spin_max_e.value()
        mask = (self.x_data >= min_e) & (self.x_data <= max_e)
        params = self.gather_all_parameters()

        self.canvas.axes.cla()
        if hasattr(self, 'ax2') and self.ax2 is not None:
            try:
                self.ax2.remove()
            except Exception:
                pass
            self.ax2 = None

        if self.plot_mode == "standard":
            self.canvas.axes.plot(self.x_data, self.y_data, color='lightgray', label='Full Dataset')
            if np.any(mask):
                self.canvas.axes.scatter(self.x_data[mask], self.y_data[mask], color='black', s=5, alpha=0.4, label='Fit Region')

            x_smooth = np.linspace(min_e, max_e, 700)
            y_bg = np.zeros_like(x_smooth, dtype=float)
            for section in params.get("bandgaps", []):
                if section.get("enabled", True):
                    y_bg += linear_bg(x_smooth, float(section.get("m", 0.0)), float(section.get("b", 0.0)))
                    y_bg += sigmoid_step(x_smooth, float(section.get("amp", 0.0)), float(section.get("eg", 0.0)), float(section.get("dx", 0.01)))
            self.canvas.axes.plot(x_smooth, y_bg, color='orange', linestyle=':', linewidth=2, label='Background')

            for idx, section in enumerate(params.get("excitons", []), start=1):
                if section.get("enabled", True):
                    self.canvas.axes.plot(
                        x_smooth,
                        asymmetric_exciton(
                            x_smooth,
                            float(section.get("amp", 0.0)),
                            float(section.get("cen", 0.0)),
                            float(section.get("wid", 0.01)),
                            float(section.get("eta", 0.5)),
                            float(section.get("asym", 0.5)),
                        ) + y_bg,
                        'b--' if idx == 1 else 'g--',
                        alpha=0.7,
                        label=f'Peak {idx} (w/ Tail)'
                    )

            y_total = evaluate_total_model(x_smooth, params)
            self.canvas.axes.plot(x_smooth, y_total, 'r-', linewidth=2.5, label='Total Model')

            self.canvas.axes.set_xlabel("Energy (eV)")
            self.canvas.axes.set_ylabel("Absorption (OD)")
            self.canvas.axes.set_xlim(min_e - 0.02, max_e + 0.02)
            self.canvas.axes.legend(loc='upper right')
        else:
            x_smooth = np.linspace(min_e, max_e, 700)
            combined = np.zeros_like(x_smooth, dtype=float)

            for entry in self.deriv_section_controls:
                if not entry["widget"].isChecked():
                    continue

                section_signal = self._feature_derivative_signal(x_smooth, entry["type"], entry["index"])
                if section_signal is None:
                    continue

                weights = entry["scales"]
                weight0 = self.get_val(weights["0th"])
                weight1 = self.get_val(weights["1st"])
                weight2 = self.get_val(weights["2nd"])
                section_curve = (
                    weight0 * section_signal["0th"]
                    + weight1 * section_signal["1st"]
                    + weight2 * section_signal["2nd"]
                )

                if entry["type"] == "bandgap":
                    color = 'orange'
                    label = f"Bandgap {entry['index'] + 1} Derivative"
                else:
                    color = 'b' if entry["index"] == 0 else 'g'
                    label = f"Exciton {entry['index'] + 1} Derivative"

                self.canvas.axes.plot(x_smooth, section_curve, color=color, linestyle='--', alpha=0.8, linewidth=2, label=label)
                combined += section_curve

            self.canvas.axes.plot(x_smooth, combined, 'r-', linewidth=2.5, label='Section-Weighted Derivative')
            self.canvas.axes.set_xlabel("Energy (eV)")
            self.canvas.axes.set_ylabel("Normalized Derivative Signal")
            self.canvas.axes.set_xlim(min_e - 0.02, max_e + 0.02)

            if hasattr(self, 'ea_x_data') and self.ea_x_data is not None and hasattr(self, 'ea_y_data') and self.ea_y_data is not None:
                ea_x = np.asarray(self.ea_x_data)
                ea_y = np.asarray(self.ea_y_data)
                if ea_x.size == ea_y.size:
                    mask = (ea_x >= min_e) & (ea_x <= max_e)
                    if np.any(mask):
                        ea_x_plot = ea_x[mask]
                        ea_y_plot = ea_y[mask]
                    else:
                        ea_x_plot = ea_x
                        ea_y_plot = ea_y

                    self.canvas.axes.plot(ea_x_plot, ea_y_plot, color='gray', alpha=0.7, linewidth=2, label=f'EA Data ({self.ea_voltage_combo.currentText()})')

                    all_y = np.concatenate([combined, ea_y_plot])
                    if np.size(all_y) > 0:
                        ymin = np.min(all_y)
                        ymax = np.max(all_y)
                        pad = max(0.05 * max(abs(ymin), abs(ymax), 1.0), 1e-6)
                        self.canvas.axes.set_ylim(ymin - pad, ymax + pad)

            self.canvas.axes.legend(loc='upper right')

        self.canvas.draw()

        if not self._is_loading:
            self.save_timer.start()

    def save_parameters_to_session(self):
        if self._is_loading or not self.metadata:
            return

        if "analysis_settings" not in self.metadata:
            self.metadata["analysis_settings"] = {}

        self.metadata["analysis_settings"]["ea_absorption_fitter_data"] = {
            "min_e": self.spin_min_e.value(),
            "max_e": self.spin_max_e.value(),
            "params": self.gather_all_parameters(),
            "last_fit": self.last_fit,
        }

        try:
            from utils.project_manager import Session
            Session.save()
        except Exception:
            pass

    def execute_global_fit(self):
        self.undo_stack.append(self.capture_state_snapshot())
        if len(self.undo_stack) > 10:
            self.undo_stack.pop(0)

        if self.x_data is None or self.y_data is None:
            self.lbl_results.setText("No absorption data available for global optimization.")
            return

        if self.ea_x_data is None or self.ea_y_data is None:
            self.lbl_results.setText("No EA scan data available for global optimization.")
            return

        min_e, max_e = self.spin_min_e.value(), self.spin_max_e.value()
        abs_mask = (self.x_data >= min_e) & (self.x_data <= max_e)
        if not np.any(abs_mask):
            self.lbl_results.setText("No absorption points are in the selected fit range.")
            return

        ea_x = np.asarray(self.ea_x_data, dtype=float)
        ea_y = np.asarray(self.ea_y_data, dtype=float)
        ea_mask = (ea_x >= min_e) & (ea_x <= max_e)
        if not np.any(ea_mask):
            self.lbl_results.setText("No EA points are in the selected fit range.")
            return

        x_abs = self.x_data[abs_mask]
        y_abs = self.y_data[abs_mask]
        x_ea = ea_x[ea_mask]
        y_ea = ea_y[ea_mask]

        free_slots, fixed_values, bounds_low, bounds_high = self._collect_global_fit_slots()
        if not free_slots:
            self.lbl_results.setText("Global optimization aborted: all model and EA weights are locked.")
            return

        abs_weight, ea_weight = self._get_global_fit_weights()
        p0 = [self.get_val(slot["widget"]) for slot in free_slots]

        def residuals_for_global_fit(params):
            current = dict(fixed_values)
            for slot, value in zip(free_slots, params):
                current[slot["key"]] = float(value)

            model = self._build_model_state(current)
            abs_pred = evaluate_total_model(x_abs, model)
            abs_scale = np.max(np.abs(y_abs)) if np.max(np.abs(y_abs)) != 0 else 1.0
            abs_residual = np.sqrt(abs_weight) * (abs_pred - y_abs) / abs_scale

            weights_lookup = {}
            for entry in self.deriv_section_controls:
                if not entry["widget"].isChecked():
                    continue
                weights_lookup[(entry["type"], entry["index"])] = {}
                for order in ("0th", "1st", "2nd"):
                    key = f"deriv_{entry['type']}_{entry['index']}_{order}"
                    weights_lookup[(entry["type"], entry["index"])][order] = current.get(key, self.get_val(entry["scales"][order]))

            ea_pred = self._build_weighted_derivative_curve(x_ea, model=model, override_weights=weights_lookup)
            ea_scale = np.max(np.abs(y_ea)) if np.max(np.abs(y_ea)) != 0 else 1.0
            ea_residual = np.sqrt(ea_weight) * (ea_pred - y_ea) / ea_scale

            return np.concatenate([abs_residual, ea_residual])

        try:
            check_initial_guess([self.param_display_name(slot["key"]) for slot in free_slots],
                                p0, bounds_low, bounds_high)
            from scipy.optimize import least_squares
            result = least_squares(
                residuals_for_global_fit,
                x0=np.asarray(p0, dtype=float),
                bounds=(np.asarray(bounds_low, dtype=float), np.asarray(bounds_high, dtype=float)),
                method="trf",
                max_nfev=2000,
            )
            if not result.success:
                self.lbl_results.setText("<b>Global optimization</b> did not converge. Try loosening the fit range or unlocking more parameters.")
                return

            # Residuals are scaled by the data maxima and sqrt(weights); the covariance
            # uses their own variance (as curve_fit does), so the scaling cancels.
            self.last_fit = fit_record(
                [slot["key"] for slot in free_slots], result.x, covariance_from_least_squares(result),
                result.fun, bounds_low, bounds_high,
                method="scipy.optimize.least_squares (trf), global ABS + EA",
            )
            self.last_fit["weights"] = {"abs": abs_weight, "ea": ea_weight}
            self._apply_global_fit_result(free_slots, result.x, self.last_fit["stderr"])
            self.lbl_results.setText(self._fit_summary(
                f"Global optimization complete (ABS weight={abs_weight:.3f}, EA weight={ea_weight:.3f})"
            ))
            self.update_plots()
            return
        except Exception as exc:
            self.lbl_results.setText(f"Global optimization failed: {str(exc)}.<br>Try unlocking more parameters or adjusting the fit region.")
            return

    def execute_fit(self):
        self.undo_stack.append(self.capture_state_snapshot())
        if len(self.undo_stack) > 10:
            self.undo_stack.pop(0)

        if self.x_data is None or self.y_data is None:
            self.lbl_results.setText("No data available to fit.")
            return

        min_e, max_e = self.spin_min_e.value(), self.spin_max_e.value()

        if self.plot_mode == "derivatives" and hasattr(self, 'ea_x_data') and self.ea_x_data is not None and hasattr(self, 'ea_y_data') and self.ea_y_data is not None:
            ea_x = np.asarray(self.ea_x_data)
            ea_y = np.asarray(self.ea_y_data)
            if ea_x.size == ea_y.size:
                ea_mask = (ea_x >= min_e) & (ea_x <= max_e)
                if np.any(ea_mask):
                    x_fit, y_fit = ea_x[ea_mask], ea_y[ea_mask]
                else:
                    x_fit, y_fit = ea_x, ea_y
            else:
                x_fit, y_fit = ea_x, ea_y
        else:
            mask = (self.x_data >= min_e) & (self.x_data <= max_e)
            x_fit, y_fit = self.x_data[mask], self.y_data[mask]

        if len(x_fit) == 0:
            self.lbl_results.setText("No data points in fit region.")
            return

        if self.plot_mode == "derivatives":
            from scipy.optimize import curve_fit

            enabled_entries = [entry for entry in self.deriv_section_controls if entry["widget"].isChecked()]
            if not enabled_entries:
                self.lbl_results.setText("No derivative feature sections are enabled.")
                return

            def section_signal_for(entry):
                if entry["type"] == "bandgap":
                    if entry["index"] >= len(self.bandgap_sections):
                        return None
                    section = self.bandgap_sections[entry["index"]]
                    if not self._group_is_checked(section["group"], True):
                        return None
                    signal = linear_bg(x_fit, self.get_val(section["m"]), self.get_val(section["b"]))
                    signal += sigmoid_step(x_fit, self.get_val(section["amp"]), self.get_val(section["eg"]), self.get_val(section["dx"]))
                    d1 = np.gradient(signal, x_fit)
                    d2 = np.gradient(d1, x_fit)
                    norm_signal = signal / (np.max(np.abs(signal)) if np.max(np.abs(signal)) != 0 else 1.0)
                    norm_d1 = d1 / (np.max(np.abs(d1)) if np.max(np.abs(d1)) != 0 else 1.0)
                    norm_d2 = d2 / (np.max(np.abs(d2)) if np.max(np.abs(d2)) != 0 else 1.0)
                    return {"0th": norm_signal, "1st": norm_d1, "2nd": norm_d2}

                if entry["type"] == "exciton":
                    if entry["index"] >= len(self.exciton_sections):
                        return None
                    section = self.exciton_sections[entry["index"]]
                    if not self._group_is_checked(section["group"], False):
                        return None
                    signal = asymmetric_exciton(
                        x_fit,
                        self.get_val(section["amp"]),
                        self.get_val(section["cen"]),
                        self.get_val(section["wid"]),
                        self.get_val(section["eta"]),
                        self.get_val(section["asym"]),
                    )
                    d1 = np.gradient(signal, x_fit)
                    d2 = np.gradient(d1, x_fit)
                    norm_signal = signal / (np.max(np.abs(signal)) if np.max(np.abs(signal)) != 0 else 1.0)
                    norm_d1 = d1 / (np.max(np.abs(d1)) if np.max(np.abs(d1)) != 0 else 1.0)
                    norm_d2 = d2 / (np.max(np.abs(d2)) if np.max(np.abs(d2)) != 0 else 1.0)
                    return {"0th": norm_signal, "1st": norm_d1, "2nd": norm_d2}
                return None

            free_slots = []
            free_widgets = []
            fixed_values = {}
            p0 = []
            for entry in enabled_entries:
                for order in ("0th", "1st", "2nd"):
                    slot = (entry["type"], entry["index"], order)
                    value = self.get_val(entry["scales"][order])
                    if entry["scales"][order]["lock"].isChecked():
                        fixed_values[slot] = value
                    else:
                        free_slots.append(slot)
                        free_widgets.append(entry["scales"][order])
                        p0.append(value)

            if not free_slots:
                self.lbl_results.setText("Optimization Aborted: All derivative weights are locked.")
                return

            bounds = ([self.DERIV_WEIGHT_BOUNDS[0]] * len(p0), [self.DERIV_WEIGHT_BOUNDS[1]] * len(p0))
            slot_names = [f"deriv_{kind}_{index}_{order}" for kind, index, order in free_slots]

            def derivative_target(x, *args):
                values = dict(fixed_values)
                free_iter = iter(args)
                for slot in free_slots:
                    values[slot] = next(free_iter)

                combined = np.zeros_like(x, dtype=float)
                for entry in enabled_entries:
                    signal_map = section_signal_for(entry)
                    if signal_map is None:
                        continue
                    a0 = values[(entry["type"], entry["index"], "0th")]
                    a1 = values[(entry["type"], entry["index"], "1st")]
                    a2 = values[(entry["type"], entry["index"], "2nd")]
                    combined += (a0 * signal_map["0th"]) + (a1 * signal_map["1st"]) + (a2 * signal_map["2nd"])
                return combined

            try:
                check_initial_guess([self.param_display_name(n) for n in slot_names], p0, bounds[0], bounds[1])
                popt, pcov = curve_fit(derivative_target, x_fit, y_fit, p0=p0, bounds=bounds)
                residuals = y_fit - derivative_target(x_fit, *popt)
                self.last_fit = fit_record(slot_names, popt, pcov, residuals, bounds[0], bounds[1],
                                           method="scipy.optimize.curve_fit (trf), derivative weights")
                for widget, value, err in zip(free_widgets, popt, self.last_fit["stderr"]):
                    self.set_val(widget, value, err)
                self.lbl_results.setText(self._fit_summary("Derivative fit complete"))
                self.update_plots()
                return
            except Exception as exc:
                self.lbl_results.setText(f"Derivative fit failed: {str(exc)}.<br>Try adjusting the enabled section sliders closer to the data.")
                return

        bandgap_sections = [s for s in self.bandgap_sections if self._group_is_checked(s["group"], True)]
        exciton_sections = [s for s in self.exciton_sections if self._group_is_checked(s["group"], False)]
        active_sections = []

        for idx, section in enumerate(self.bandgap_sections):
            if self._group_is_checked(section["group"], True):
                active_sections.append(("bandgap", idx, section))
        for idx, section in enumerate(self.exciton_sections):
            if self._group_is_checked(section["group"], False):
                active_sections.append(("exciton", idx, section))

        if not active_sections:
            self.lbl_results.setText("No enabled sections are available to fit.")
            return

        hard_bounds = self.fit_bounds(min_e, max_e)
        free_names, free_widgets, p0_free, bounds_low, bounds_high, fixed_values = [], [], [], [], [], {}

        for kind, idx, section in active_sections:
            if kind == "bandgap":
                parameter_items = [("m", "m"), ("b", "b"), ("amp", "amp"), ("eg", "eg"), ("dx", "dx")]
            else:
                parameter_items = [("amp", "amp"), ("cen", "cen"), ("wid", "wid"), ("eta", "eta"), ("asym", "asym")]

            for param_name, widget_key in parameter_items:
                widget = section[widget_key]
                key = f"{kind}_{idx}_{param_name}"
                if widget["lock"].isChecked():
                    fixed_values[key] = self.get_val(widget)
                    continue
                free_names.append(key)
                free_widgets.append(widget)
                p0_free.append(self.get_val(widget))
                bounds_low.append(hard_bounds[param_name][0])
                bounds_high.append(hard_bounds[param_name][1])

        if not free_names:
            self.lbl_results.setText("Optimization Aborted: All parameter controls are locked.")
            return

        def scikit_fitting_target(x, *args):
            use_args = list(args)
            model = {"bandgaps": [], "excitons": []}

            for idx, section in enumerate(self.bandgap_sections):
                entry = {
                    "enabled": self._group_is_checked(section["group"], True),
                    "m": self.get_val(section["m"]),
                    "b": self.get_val(section["b"]),
                    "amp": self.get_val(section["amp"]),
                    "eg": self.get_val(section["eg"]),
                    "dx": self.get_val(section["dx"]),
                }
                if self._group_is_checked(section["group"], True):
                    for param_name, widget_key in (("m", "m"), ("b", "b"), ("amp", "amp"), ("eg", "eg"), ("dx", "dx")):
                        key = f"bandgap_{idx}_{param_name}"
                        if key in fixed_values:
                            entry[param_name] = fixed_values[key]
                        elif use_args:
                            entry[param_name] = use_args.pop(0)
                model["bandgaps"].append(entry)

            for idx, section in enumerate(self.exciton_sections):
                entry = {
                    "enabled": self._group_is_checked(section["group"], False),
                    "amp": self.get_val(section["amp"]),
                    "cen": self.get_val(section["cen"]),
                    "wid": self.get_val(section["wid"]),
                    "eta": self.get_val(section["eta"]),
                    "asym": self.get_val(section["asym"]),
                }
                if self._group_is_checked(section["group"], False):
                    for param_name, widget_key in (("amp", "amp"), ("cen", "cen"), ("wid", "wid"), ("eta", "eta"), ("asym", "asym")):
                        key = f"exciton_{idx}_{param_name}"
                        if key in fixed_values:
                            entry[param_name] = fixed_values[key]
                        elif use_args:
                            entry[param_name] = use_args.pop(0)
                model["excitons"].append(entry)

            return evaluate_total_model(x, model)

        try:
            check_initial_guess([self.param_display_name(n) for n in free_names], p0_free, bounds_low, bounds_high)
            from scipy.optimize import curve_fit
            popt, pcov = curve_fit(scikit_fitting_target, x_fit, y_fit, p0=p0_free, bounds=(bounds_low, bounds_high))
        except Exception as e:
            self.lbl_results.setText(f"Fit failed: {str(e)}<br>Try adjusting the sliders closer to the data.")
            return

        residuals = y_fit - scikit_fitting_target(x_fit, *popt)
        self.last_fit = fit_record(free_names, popt, pcov, residuals, bounds_low, bounds_high,
                                   method="scipy.optimize.curve_fit (trf), absorption model")
        for widget, value, err in zip(free_widgets, popt, self.last_fit["stderr"]):
            self.set_val(widget, value, err)
        self.lbl_results.setText(self._fit_summary("Fit complete"))
        self.update_plots()

    def shutdown(self):
        self.canvas.axes.cla()
        self.x_data = None
        self.y_data = None
