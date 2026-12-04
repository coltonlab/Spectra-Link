from __future__ import annotations

import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QDoubleSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class KAnalysisUiWidget(QWidget):
    """Container widget that hosts the plotting surface and controls."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        left_panel = QWidget(self)
        left_layout = QVBoxLayout(left_panel)

        self.plot = pg.PlotWidget(title="EA Voltage Series")
        self.plot.showGrid(x=True, y=True)
        self.plot.setMouseTracking(True)
        self.plot.addLegend()

        self.results_log = QTextEdit(self)
        self.results_log.setReadOnly(True)
        self.results_log.setMaximumHeight(120)

        left_layout.addWidget(self.plot, stretch=4)
        left_layout.addWidget(self.results_log, stretch=1)

        right_panel = QFrame(self)
        right_panel.setFixedWidth(240)
        right_panel.setFrameShape(QFrame.Shape.StyledPanel)
        controls = QVBoxLayout(right_panel)
        controls.setAlignment(Qt.AlignmentFlag.AlignTop)

        controls.addWidget(QLabel("<b>K-ANALYSIS TOOLS</b>"))
        controls.addSpacing(10)

        self.btn_add_range = QPushButton("➕ Add Peak Range", self)
        controls.addWidget(self.btn_add_range)

        self.btn_remove_range = QPushButton("➖ Remove Selected Range", self)
        self.btn_remove_range.setEnabled(False)
        controls.addWidget(self.btn_remove_range)

        controls.addWidget(QLabel("<b>Active Ranges:</b>"))
        self.range_list_widget = QListWidget(self)
        controls.addWidget(self.range_list_widget)

        self.btn_toggle_view = QPushButton("📊 Switch to Log-Log Plot", self)
        controls.addWidget(self.btn_toggle_view)

        controls.addWidget(QLabel("Voltage-to-field divisor (V per kV/cm):", self))
        self.field_divisor_spin = QDoubleSpinBox(self)
        self.field_divisor_spin.setRange(0.0001, 1000000.0)
        self.field_divisor_spin.setDecimals(4)
        self.field_divisor_spin.setSingleStep(0.1)
        self.field_divisor_spin.setValue(5.0)
        self.field_divisor_spin.setToolTip(
            "Electric field (kV/cm) = voltage (V) / this divisor."
        )
        controls.addWidget(self.field_divisor_spin)

        controls.addWidget(QLabel("Baseline voltage V_off (V):", self))
        self.v_off_spin = QDoubleSpinBox(self)
        self.v_off_spin.setRange(-1000000.0, 1000000.0)
        self.v_off_spin.setDecimals(4)
        self.v_off_spin.setSingleStep(1.0)
        self.v_off_spin.setValue(-5.0)
        self.v_off_spin.setToolTip(
            "Known baseline voltage. V_on = V_off + polarity_sign * delta_V."
        )
        controls.addWidget(self.v_off_spin)
        self.V_off_spin = self.v_off_spin

        controls.addWidget(QLabel("Delta-V polarity:", self))
        self.delta_polarity_combo = QComboBox(self)
        self.delta_polarity_combo.addItem("Positive: V_on = V_off + delta_V", 1)
        self.delta_polarity_combo.addItem("Negative: V_on = V_off - delta_V", -1)
        controls.addWidget(self.delta_polarity_combo)

        self.btn_equal_weights = QPushButton("Use Equal Weights", self)
        self.btn_equal_weights.setCheckable(True)
        self.btn_equal_weights.setToolTip(
            "Give every data point equal weight instead of weighting by squared amplitude."
        )
        controls.addWidget(self.btn_equal_weights)

        checkbox_row = QVBoxLayout()
        checkbox_row.addWidget(QLabel("Peak fit model:", self))
        self.peak_fit_combo = QComboBox(self)
        self.peak_fit_combo.addItem("Gaussian", "gaussian")
        self.peak_fit_combo.addItem("Voigt", "voigt")
        self.peak_fit_combo.addItem("Skewed Gaussian (erf)", "skewed_gaussian")
        self.peak_fit_combo.setToolTip(
            "Choose the line shape used to fit each peak in the selected energy range."
        )
        checkbox_row.addWidget(self.peak_fit_combo)

        self.chk_pade_fit = QCheckBox("Use Pade Approximation Fit", self)
        self.chk_pade_fit.setToolTip(
            "Legacy fit option; the K-analysis plot uses the baseline-aware power-law fit."
        )
        checkbox_row.addWidget(self.chk_pade_fit)

        self.chk_linear_plot = QCheckBox("Use Linear Plot Axes", self)
        self.chk_linear_plot.setToolTip(
            "Show the peak-amplitude plot with linear axes instead of log-log axes."
        )
        checkbox_row.addWidget(self.chk_linear_plot)

        self.chk_show_fits = QCheckBox("Show Peak Fits", self)
        self.chk_show_fits.setChecked(True)
        checkbox_row.addWidget(self.chk_show_fits)

        self.chk_show_cooks = QCheckBox("Show Studentized Residuals", self)
        self.chk_show_cooks.setChecked(False)
        checkbox_row.addWidget(self.chk_show_cooks)
        controls.addLayout(checkbox_row)

        self.curve_list_label = QLabel("Select curves to include in fit:", self)
        controls.addWidget(self.curve_list_label)

        self.curve_list_widget = QListWidget(self)
        self.curve_list_widget.setEnabled(False)
        controls.addWidget(self.curve_list_widget)

        controls.addStretch()

        layout.addWidget(left_panel, stretch=4)
        layout.addWidget(right_panel, stretch=1)


def build_k_analysis_ui(parent=None) -> KAnalysisUiWidget:
    """Create the reusable UI container used by the dashboard."""
    return KAnalysisUiWidget(parent)
