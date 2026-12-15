import numpy as np
from scipy.optimize import curve_fit

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QSlider,
    QLabel,
    QCheckBox,
    QDoubleSpinBox,
    QGroupBox,
    QScrollArea,
)
from PyQt6.QtCore import Qt, QTimer

import matplotlib
matplotlib.use('Qt5Agg')
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure

from modeling_engines.base_modeling_dashboard import BaseModelingDashboard
from modeling_engines.fit_params import (
    bind_param_row,
    check_initial_guess,
    describe_fit_quality,
    fit_record,
    format_value,
    param_stderr,
    param_value,
    set_param_value,
)
from modeling_engines.absorption_fitter.math import (
    asymmetric_exciton,
    evaluate_total_model,
    linear_bg,
    sigmoid_step,
)


class MplCanvas(FigureCanvas):
    def __init__(self, parent=None, width=6, height=5, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        self.axes = fig.add_subplot(111)
        super().__init__(fig)


class AbsorptionFitterDashboard(BaseModelingDashboard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = getattr(parent, 'parent_window', None)

        self.x_data = None
        self.y_data = None
        self.metadata = {}
        self._is_loading = False
        self.plot_mode = "standard"

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(1000)
        self.save_timer.timeout.connect(self.save_parameters_to_session)

        self.last_fit = None   # fit_record() of the last fit, saved with the experiment
        self.slider_registry = {}
        self.build_ui()

    def build_ui(self):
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
        self.spin_min_e.setRange(1.0, 4.0)
        self.spin_min_e.setValue(2.2)
        self.spin_min_e.setSingleStep(0.05)
        self.spin_min_e.valueChanged.connect(self.update_plots)
        range_lay.addWidget(self.spin_min_e)

        range_lay.addWidget(QLabel("Max E (eV):"))
        self.spin_max_e = QDoubleSpinBox()
        self.spin_max_e.setRange(1.0, 4.0)
        self.spin_max_e.setValue(3.1)
        self.spin_max_e.setSingleStep(0.05)
        self.spin_max_e.valueChanged.connect(self.update_plots)
        range_lay.addWidget(self.spin_max_e)
        data_lay.addLayout(range_lay)
        data_group.setLayout(data_lay)
        controls_layout.addWidget(data_group)

        bg_group = QGroupBox("Background & Bandgap Continuum")
        bg_lay = QVBoxLayout()
        self.bg_m = self.create_slider_row(bg_lay, "Slope (m):", -200, 200, -10, 0.01)
        self.bg_b = self.create_slider_row(bg_lay, "Intercept (b):", -500, 500, 40, 0.01)
        self.step_amp = self.create_slider_row(bg_lay, "Gap Step Amp:", 0, 400, 80, 0.01)
        self.step_eg = self.create_slider_row(bg_lay, "Bandgap Eg (eV):", 1500, 3500, 2830, 0.001)
        self.step_dx = self.create_slider_row(bg_lay, "Step Curve (dx):", 2, 200, 20, 0.001)
        bg_group.setLayout(bg_lay)
        controls_layout.addWidget(bg_group)

        self.p1_group = QGroupBox("Exciton Peak 1 (Main)")
        self.p1_group.setCheckable(True)
        self.p1_group.setChecked(True)
        self.p1_group.toggled.connect(self.update_plots)
        p1_lay = QVBoxLayout()
        self.p1_amp = self.create_slider_row(p1_lay, "Amplitude:", 0, 500, 120, 0.01)
        self.p1_cen = self.create_slider_row(p1_lay, "Center (eV):", 1500, 3500, 2560, 0.001)
        self.p1_wid = self.create_slider_row(p1_lay, "Core Width:", 2, 200, 15, 0.001)
        self.p1_eta = self.create_slider_row(p1_lay, "Lorentz Mix (η):", 0, 100, 20, 0.01)
        self.p1_eu = self.create_slider_row(p1_lay, "Urbach E (eV):", 1, 200, 25, 0.001)
        self.p1_group.setLayout(p1_lay)
        controls_layout.addWidget(self.p1_group)

        self.p2_group = QGroupBox("Exciton Peak 2 (Secondary)")
        self.p2_group.setCheckable(True)
        self.p2_group.setChecked(False)
        self.p2_group.toggled.connect(self.update_plots)
        p2_lay = QVBoxLayout()
        self.p2_amp = self.create_slider_row(p2_lay, "Amplitude:", 0, 500, 40, 0.01)
        self.p2_cen = self.create_slider_row(p2_lay, "Center (eV):", 1500, 3500, 2600, 0.001)
        self.p2_wid = self.create_slider_row(p2_lay, "Core Width:", 2, 200, 30, 0.001)
        self.p2_eta = self.create_slider_row(p2_lay, "Lorentz Mix (η):", 0, 100, 50, 0.01)
        self.p2_eu = self.create_slider_row(p2_lay, "Urbach E (eV):", 1, 200, 10, 0.001)
        self.p2_group.setLayout(p2_lay)
        controls_layout.addWidget(self.p2_group)

        self.btn_fit = QPushButton("Run Scipy Math Optimization")
        self.btn_fit.setStyleSheet("font-weight: bold; background-color: #2E7D32; color: white; padding: 10px;")
        self.btn_fit.clicked.connect(self.execute_fit)
        controls_layout.addWidget(self.btn_fit)

        self.btn_toggle_plot = QPushButton("Toggle Derivative Plot")
        self.btn_toggle_plot.clicked.connect(self.toggle_plot_mode)
        controls_layout.addWidget(self.btn_toggle_plot)

        self.deriv_mix_group = QGroupBox("Derivative Mix (1st vs 2nd)")
        deriv_lay = QVBoxLayout()
        self.deriv_mix = self.create_slider_row(deriv_lay, "1st(0) to 2nd(1):", 0, 100, 50, 0.01)
        self.deriv_mix_group.setLayout(deriv_lay)
        controls_layout.addWidget(self.deriv_mix_group)
        self.deriv_mix_group.setVisible(False)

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

    def get_val(self, d):
        return param_value(d)

    def set_val(self, d, val, stderr=None):
        set_param_value(d, val, stderr)

    PARAM_KEYS = ['a1', 'c1', 'w1', 'e1', 'eu1', 'a2', 'c2', 'w2', 'e2', 'eu2', 'm', 'b', 'bg_amp', 'eg', 'dx']

    PARAM_LABELS = {
        'a1': "Peak 1 amplitude", 'c1': "Peak 1 center (eV)", 'w1': "Peak 1 width (eV)",
        'e1': "Peak 1 Lorentz mix η", 'eu1': "Peak 1 Urbach E (eV)",
        'a2': "Peak 2 amplitude", 'c2': "Peak 2 center (eV)", 'w2': "Peak 2 width (eV)",
        'e2': "Peak 2 Lorentz mix η", 'eu2': "Peak 2 Urbach E (eV)",
        'm': "Background slope m", 'b': "Background intercept b",
        'bg_amp': "Gap step amplitude", 'eg': "Bandgap E_g (eV)", 'dx': "Step width dx (eV)",
    }

    def param_rows(self):
        """Parameter rows in PARAM_KEYS order."""
        return [self.p1_amp, self.p1_cen, self.p1_wid, self.p1_eta, self.p1_eu,
                self.p2_amp, self.p2_cen, self.p2_wid, self.p2_eta, self.p2_eu,
                self.bg_m, self.bg_b, self.step_amp, self.step_eg, self.step_dx]

    @staticmethod
    def fit_bounds(min_e, max_e):
        """(lower, upper) fit bounds for each key; energies and widths in eV."""
        return {
            'a1': (0, np.inf), 'c1': (min_e, max_e), 'w1': (0.002, 0.4), 'e1': (0.0, 1.0), 'eu1': (0.001, 0.3),
            'a2': (0, np.inf), 'c2': (min_e, max_e), 'w2': (0.002, 0.4), 'e2': (0.0, 1.0), 'eu2': (0.001, 0.3),
            'm': (-10, 10), 'b': (-5, 5), 'bg_amp': (0, np.inf), 'eg': (min_e, max_e), 'dx': (0.002, 0.3)
        }

    def gather_all_parameters(self):
        return [
            self.p1_group.isChecked(),
            self.get_val(self.p1_amp), self.get_val(self.p1_cen), self.get_val(self.p1_wid), self.get_val(self.p1_eta), self.get_val(self.p1_eu),
            self.p2_group.isChecked(),
            self.get_val(self.p2_amp), self.get_val(self.p2_cen), self.get_val(self.p2_wid), self.get_val(self.p2_eta), self.get_val(self.p2_eu),
            self.get_val(self.bg_m), self.get_val(self.bg_b),
            self.get_val(self.step_amp), self.get_val(self.step_eg), self.get_val(self.step_dx)
        ]

    def set_active_data(self, x_data: np.ndarray, y_data: np.ndarray, metadata_dict: dict):
        self._is_loading = True
        self.x_data = x_data
        self.y_data = y_data
        self.metadata = metadata_dict
        self.last_fit = None

        if self.x_data is not None and len(self.x_data) > 0:
            self.spin_min_e.setValue(float(np.min(self.x_data)))
            self.spin_max_e.setValue(float(np.max(self.x_data)))

        saved_data = self.metadata.get("analysis_settings", {}).get("absorption_fitter_data")
        if saved_data:
            if "min_e" in saved_data:
                self.spin_min_e.setValue(saved_data["min_e"])
            if "max_e" in saved_data:
                self.spin_max_e.setValue(saved_data["max_e"])

            saved_params = saved_data.get("params")
            if saved_params and len(saved_params) == 17:
                p1_on, a1, c1, w1, e1, eu1, p2_on, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx = saved_params
                self.p1_group.setChecked(p1_on)
                self.p2_group.setChecked(p2_on)

                vals = [a1, c1, w1, e1, eu1, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx]
                errs = saved_data.get("param_errors") or []
                if len(errs) != len(vals):
                    errs = [None] * len(vals)
                for wdg, val, err in zip(self.param_rows(), vals, errs):
                    self.set_val(wdg, val, err)
            self.last_fit = saved_data.get("last_fit")

        self._is_loading = False
        self.update_plots()

    def toggle_plot_mode(self):
        if self.plot_mode == "standard":
            self.plot_mode = "derivatives"
            self.btn_toggle_plot.setText("Switch to Standard Plot")
            self.deriv_mix_group.setVisible(True)
        else:
            self.plot_mode = "standard"
            self.btn_toggle_plot.setText("Toggle Derivative Plot")
            self.deriv_mix_group.setVisible(False)
        self.update_plots()

    def update_plots(self):
        if self.x_data is None or self.y_data is None:
            return

        min_e, max_e = self.spin_min_e.value(), self.spin_max_e.value()
        mask = (self.x_data >= min_e) & (self.x_data <= max_e)
        params = self.gather_all_parameters()
        p1_on, a1, c1, w1, e1, eu1, p2_on, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx = params

        self.canvas.axes.cla()

        if self.plot_mode == "standard":
            self.canvas.axes.plot(self.x_data, self.y_data, color='lightgray', label='Full Dataset')
            if np.any(mask):
                self.canvas.axes.scatter(self.x_data[mask], self.y_data[mask], color='black', s=5, alpha=0.4, label='Fit Region')

            x_smooth = np.linspace(min_e, max_e, 700)
            y_bg = linear_bg(x_smooth, m, b) + sigmoid_step(x_smooth, bg_amp, eg, dx)
            self.canvas.axes.plot(x_smooth, y_bg, color='orange', linestyle=':', linewidth=2, label='Background')

            if p1_on:
                self.canvas.axes.plot(x_smooth, asymmetric_exciton(x_smooth, a1, c1, w1, e1, eu1) + y_bg, 'b--', alpha=0.7, label='Peak 1 (w/ Tail)')
            if p2_on:
                self.canvas.axes.plot(x_smooth, asymmetric_exciton(x_smooth, a2, c2, w2, e2, eu2) + y_bg, 'g--', alpha=0.7, label='Peak 2 (w/ Tail)')

            y_total = evaluate_total_model(x_smooth, params)
            self.canvas.axes.plot(x_smooth, y_total, 'r-', linewidth=2.5, label='Total Model')

            self.canvas.axes.set_xlabel("Energy (eV)")
            self.canvas.axes.set_ylabel("Absorption (OD)")
            self.canvas.axes.set_xlim(min_e - 0.02, max_e + 0.02)
            self.canvas.axes.legend(loc='upper right')
        else:
            x_smooth = np.linspace(min_e, max_e, 700)
            y_total = evaluate_total_model(x_smooth, params)

            dy = np.gradient(y_total, x_smooth)
            d2y = np.gradient(dy, x_smooth)

            max_dy = np.max(np.abs(dy))
            max_d2y = np.max(np.abs(d2y))
            dy_norm = dy / max_dy if max_dy != 0 else dy
            d2y_norm = d2y / max_d2y if max_d2y != 0 else d2y

            mix_val = self.get_val(self.deriv_mix)
            combined = (1.0 - mix_val) * dy_norm + mix_val * d2y_norm

            self.canvas.axes.plot(x_smooth, dy_norm, 'b--', alpha=0.5, label='1st Deriv (Norm)')
            self.canvas.axes.plot(x_smooth, d2y_norm, 'g--', alpha=0.5, label='2nd Deriv (Norm)')
            self.canvas.axes.plot(x_smooth, combined, 'r-', linewidth=2.5, label=f'Mixed ({1-mix_val:.2f} : {mix_val:.2f})')
            self.canvas.axes.set_xlabel("Energy (eV)")
            self.canvas.axes.set_ylabel("Derivative Signal (Normalized)")
            self.canvas.axes.set_xlim(min_e - 0.02, max_e + 0.02)
            self.canvas.axes.legend(loc='upper right')

        self.canvas.draw()

        if not self._is_loading:
            self.save_timer.start()

    def save_parameters_to_session(self):
        if self._is_loading or not self.metadata:
            return

        if "analysis_settings" not in self.metadata:
            self.metadata["analysis_settings"] = {}

        self.metadata["analysis_settings"]["absorption_fitter_data"] = {
            "min_e": self.spin_min_e.value(),
            "max_e": self.spin_max_e.value(),
            "params": self.gather_all_parameters(),
            # 1-sigma fit errors in PARAM_KEYS order; None = set by hand, not fitted.
            "param_errors": [param_stderr(d) for d in self.param_rows()],
            "last_fit": self.last_fit,
        }

        try:
            from utils.project_manager import Session
            Session.save()
        except Exception:
            pass

    def execute_fit(self):
        if self.x_data is None or self.y_data is None:
            self.lbl_results.setText("No data available to fit.")
            return

        min_e, max_e = self.spin_min_e.value(), self.spin_max_e.value()
        mask = (self.x_data >= min_e) & (self.x_data <= max_e)
        x_fit, y_fit = self.x_data[mask], self.y_data[mask]

        if len(x_fit) == 0:
            self.lbl_results.setText("No data points in fit region.")
            return

        all_keys = self.PARAM_KEYS
        widgets = self.param_rows()

        p1_on, p2_on = self.p1_group.isChecked(), self.p2_group.isChecked()

        hard_bounds = self.fit_bounds(min_e, max_e)

        free_names, p0_free, bounds_low, bounds_high, fixed_values = [], [], [], [], {}

        for key, wdg in zip(all_keys, widgets):
            if (key in ['a1', 'c1', 'w1', 'e1', 'eu1'] and not p1_on) or \
               (key in ['a2', 'c2', 'w2', 'e2', 'eu2'] and not p2_on):
                fixed_values[key] = 0.0
            elif wdg["lock"].isChecked():
                fixed_values[key] = self.get_val(wdg)
            else:
                free_names.append(key); p0_free.append(self.get_val(wdg))
                bounds_low.append(hard_bounds[key][0]); bounds_high.append(hard_bounds[key][1])

        if not free_names:
            self.lbl_results.setText("Optimization Aborted: All parameter controls are locked.")
            return

        def scikit_fitting_target(x, *args):
            arg_list = list(args)
            eval_map = [fixed_values[k] if k in fixed_values else arg_list.pop(0) for k in all_keys]

            full_params = [p1_on, eval_map[0], eval_map[1], eval_map[2], eval_map[3], eval_map[4],
                           p2_on, eval_map[5], eval_map[6], eval_map[7], eval_map[8], eval_map[9],
                           eval_map[10], eval_map[11], eval_map[12], eval_map[13], eval_map[14]]
            return evaluate_total_model(x, full_params)

        try:
            check_initial_guess([self.PARAM_LABELS[k] for k in free_names], p0_free, bounds_low, bounds_high)
            popt, pcov = curve_fit(scikit_fitting_target, x_fit, y_fit, p0=p0_free, bounds=(bounds_low, bounds_high))
        except Exception as e:
            self.lbl_results.setText(f"Fit failed: {str(e)}<br>Try adjusting the sliders closer to the data.")
            return

        residuals = y_fit - scikit_fitting_target(x_fit, *popt)
        self.last_fit = fit_record(free_names, popt, pcov, residuals, bounds_low, bounds_high,
                                   method="scipy.optimize.curve_fit (trf)")
        for name, opt_val, err in zip(free_names, popt, self.last_fit["stderr"]):
            self.set_val(widgets[all_keys.index(name)], opt_val, err)

        lines = ["<b>Fit complete</b> (± = 1σ standard error from the fit covariance):"]
        for name, opt_val, err in zip(free_names, popt, self.last_fit["stderr"]):
            text = format_value(opt_val, err, digits=4) if err is not None else f"{opt_val:.4f} ± n/a"
            lines.append(f"{self.PARAM_LABELS[name]} = {text}")
        for peak, on, eu in ((1, p1_on, self.p1_eu), (2, p2_on, self.p2_eu)):
            if on:
                err = param_stderr(eu)
                err_mev = err * 1000 if err is not None else None
                lines.append(f"<b>Peak {peak} Urbach energy E_u = "
                             f"{format_value(self.get_val(eu) * 1000, err_mev, digits=1)} meV</b>")
        lines.append(describe_fit_quality(self.last_fit))
        self.lbl_results.setText("<br>".join(lines))
        self.update_plots()

    def shutdown(self):
        self.canvas.axes.cla()
        self.x_data = None
        self.y_data = None
