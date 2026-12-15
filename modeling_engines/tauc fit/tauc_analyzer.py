import sys
import numpy as np
from pathlib import Path
try:
    from utils.constants import nm_to_ev
except ModuleNotFoundError:  # run as a standalone script from its own folder
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from utils.constants import nm_to_ev
from modeling_engines.tauc_fit_math import (
    DEFAULT_MIN_POINTS,
    find_best_tauc_window,
    format_eg,
    tauc_fit,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QFileDialog, QRadioButton, QButtonGroup, QLabel,
    QDoubleSpinBox, QGroupBox, QMessageBox, QSplitter
)
from PyQt6.QtCore import Qt

import matplotlib
matplotlib.use('QtAgg')
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure


class TaucApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("2D Perovskite & Semiconductor Tauc Plot Analyzer")
        self.resize(1100, 700)

        # Raw & Processed Data Storage
        self.wavelength = None  # in nm
        self.absorbance = None  # Absorbance or Alpha
        self.energy = None      # h*nu in eV
        self.tauc_y = None      # (alpha * h*nu)^n
        
        # UI State
        self.transition_exponent = 2.0  # Default: Direct allowed (n=2)
        self.last_fit = None            # tauc_fit() result: eg, eg_err (eV), slope, intercept, r2, n

        self.init_ui()

    def init_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)

        # Left Control Panel
        control_panel = QWidget()
        control_layout = QVBoxLayout(control_panel)
        control_panel.setMaximumWidth(320)

        # 1. File Loader
        file_group = QGroupBox("1. Data Input")
        file_layout = QVBoxLayout(file_group)
        self.load_btn = QPushButton("Load Absorption Data")
        self.load_btn.clicked.connect(self.load_file)
        self.file_label = QLabel("No file loaded.\nFormat: Wavelength(nm), Abs")
        self.file_label.setWordWrap(True)
        file_layout.addWidget(self.load_btn)
        file_layout.addWidget(self.file_label)
        control_layout.addWidget(file_group)

        # 2. Transition Type (Direct vs Indirect)
        transition_group = QGroupBox("2. Transition Type")
        trans_layout = QVBoxLayout(transition_group)
        self.bg_group = QButtonGroup(self)
        
        self.radio_direct = QRadioButton("Direct Allowed (n = 2)")
        self.radio_direct.setChecked(True)
        self.radio_indirect = QRadioButton("Indirect Allowed (n = 0.5)")
        
        self.bg_group.addButton(self.radio_direct, 1)
        self.bg_group.addButton(self.radio_indirect, 2)
        self.bg_group.idToggled.connect(self.on_transition_changed)

        trans_layout.addWidget(self.radio_direct)
        trans_layout.addWidget(self.radio_indirect)
        control_layout.addWidget(transition_group)

        # 3. Fit Range Controls
        fit_group = QGroupBox("3. Linear Fit Range (eV)")
        fit_layout = QVBoxLayout(fit_group)

        # Energy Min Control
        min_layout = QHBoxLayout()
        min_layout.addWidget(QLabel("E Min:"))
        self.spin_min = QDoubleSpinBox()
        self.spin_min.setRange(0.1, 10.0)
        self.spin_min.setDecimals(4)
        self.spin_min.setSingleStep(0.02)
        self.spin_min.setValue(2.0)
        self.spin_min.valueChanged.connect(self.on_range_changed)
        min_layout.addWidget(self.spin_min)
        fit_layout.addLayout(min_layout)

        # Energy Max Control
        max_layout = QHBoxLayout()
        max_layout.addWidget(QLabel("E Max:"))
        self.spin_max = QDoubleSpinBox()
        self.spin_max.setRange(0.1, 10.0)
        self.spin_max.setDecimals(4)
        self.spin_max.setSingleStep(0.02)
        self.spin_max.setValue(3.0)
        self.spin_max.valueChanged.connect(self.on_range_changed)
        max_layout.addWidget(self.spin_max)
        fit_layout.addLayout(max_layout)

        # Buttons
        self.apply_fit_btn = QPushButton("Apply Fit")
        self.apply_fit_btn.clicked.connect(self.calculate_tauc_fit)
        
        self.auto_fit_btn = QPushButton("Find Best Fit (Auto)")
        self.auto_fit_btn.setToolTip(
            f"Tries every window of at least {DEFAULT_MIN_POINTS} consecutive points with a positive slope "
            "and picks the one with the smallest band-gap uncertainty σ(E_g)."
        )
        self.auto_fit_btn.setStyleSheet("font-weight: bold; background-color: #e1f5fe;")
        self.auto_fit_btn.clicked.connect(self.find_best_fit)

        fit_layout.addWidget(self.apply_fit_btn)
        fit_layout.addWidget(self.auto_fit_btn)
        control_layout.addWidget(fit_group)

        # 4. Results Panel
        results_group = QGroupBox("4. Extracted Band Gap")
        results_layout = QVBoxLayout(results_group)
        self.bandgap_label = QLabel("E_g: -- eV")
        self.bandgap_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #1b5e20;")
        self.r2_label = QLabel("R² Fit: --")
        results_layout.addWidget(self.bandgap_label)
        results_layout.addWidget(self.r2_label)
        control_layout.addWidget(results_group)

        control_layout.addStretch()

        # Right Side Plot Area (Matplotlib)
        plot_container = QWidget()
        plot_layout = QVBoxLayout(plot_container)
        
        self.figure = Figure(figsize=(8, 6), dpi=100)
        self.canvas = FigureCanvas(self.figure)
        self.toolbar = NavigationToolbar(self.canvas, self)
        
        plot_layout.addWidget(self.toolbar)
        plot_layout.addWidget(self.canvas)

        self.ax_abs = self.figure.add_subplot(211)  # Top: Raw Absorption Spectrum
        self.ax_tauc = self.figure.add_subplot(212) # Bottom: Tauc Plot
        self.figure.tight_layout()

        # Splitter to balance controls and plots
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(control_panel)
        splitter.addWidget(plot_container)
        splitter.setStretchFactor(1, 4)
        
        main_layout.addWidget(splitter)

    # -------------------------------------------------------------------------
    # Data Processing Logic
    # -------------------------------------------------------------------------
    def load_file(self):
        filepath, _ = QFileDialog.getOpenFileName(
            self, "Open Spectrum File", "", "Data Files (*.txt *.csv *.dat);;All Files (*)"
        )
        if not filepath:
            return

        try:
            # Auto-detect comma or tab delimiter
            data = None
            for delim in [',', '\t', ' ']:
                try:
                    data = np.loadtxt(filepath, delimiter=delim, comments=['#', '//'])
                    if data.ndim == 2 and data.shape[1] >= 2:
                        break
                except Exception:
                    continue

            if data is None or data.shape[1] < 2:
                raise ValueError("Could not parse file into 2 numerical columns.")

            # Assume Col 0 = Wavelength (nm), Col 1 = Absorbance / Alpha
            wl = data[:, 0]
            abs_val = data[:, 1]

            # Filter non-physical values
            valid_idx = (wl > 0) & (abs_val >= 0) & (~np.isnan(wl)) & (~np.isnan(abs_val))
            self.wavelength = wl[valid_idx]
            self.absorbance = abs_val[valid_idx]

            # Convert Wavelength (nm) to Photon Energy h*nu (eV)
            self.energy = nm_to_ev(self.wavelength)

            # Sort ascending by energy
            sort_idx = np.argsort(self.energy)
            self.energy = self.energy[sort_idx]
            self.absorbance = self.absorbance[sort_idx]

            # Set spin box limits to dataset energy bounds
            e_min, e_max = float(np.min(self.energy)), float(np.max(self.energy))
            self.spin_min.setRange(e_min, e_max)
            self.spin_max.setRange(e_min, e_max)
            self.spin_min.setValue(e_min + (e_max - e_min) * 0.4)
            self.spin_max.setValue(e_min + (e_max - e_min) * 0.7)

            self.file_label.setText(f"Loaded: {filepath.split('/')[-1]}\nPoints: {len(self.energy)}")
            self.update_plots()

        except Exception as e:
            QMessageBox.critical(self, "Error Loading File", f"Failed to load file:\n{str(e)}")

    def on_transition_changed(self, button_id, is_checked):
        if is_checked:
            # ID 1 = Direct (n=2), ID 2 = Indirect (n=0.5)
            self.transition_exponent = 2.0 if button_id == 1 else 0.5
            if self.energy is not None:
                self.update_plots()

    def on_range_changed(self):
        # Keep spin boxes consistent
        if self.spin_min.value() >= self.spin_max.value():
            self.spin_min.setValue(self.spin_max.value() - 0.05)

    def calculate_tauc_fit(self):
        if self.energy is None:
            return

        e_min = self.spin_min.value()
        e_max = self.spin_max.value()

        # Subset data within selected range
        mask = (self.energy >= e_min) & (self.energy <= e_max)
        if np.sum(mask) < 3:
            QMessageBox.warning(self, "Range Warning", "Selected range contains too few data points.")
            return

        try:
            result = tauc_fit(self.energy[mask], self.tauc_y[mask])
        except ValueError as exc:
            self.bandgap_label.setText("E_g: invalid")
            self.r2_label.setText(str(exc))
            return
        self.show_fit(result, e_min, e_max)

    def show_fit(self, result, e_min, e_max):
        """Display a tauc_fit() result: E_g ± σ (eV), R² and the point count."""
        self.last_fit = result
        self.bandgap_label.setText(format_eg(result))
        self.r2_label.setText(f"R² Fit: {result['r2']:.5f}   ({result['n']} points)")
        self.plot_tauc(e_min, e_max, result["slope"], result["intercept"], result["eg"])

    def find_best_fit(self):
        """Fit the window with the smallest band-gap uncertainty (see tauc_fit_math)."""
        if self.energy is None:
            return
        try:
            result = find_best_tauc_window(self.energy, self.tauc_y)
        except ValueError as exc:
            QMessageBox.warning(self, "Auto-fit", str(exc))
            return

        # Show the chosen window on the spin boxes without triggering a refit.
        for spin, value in ((self.spin_min, result["e_min"]), (self.spin_max, result["e_max"])):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self.show_fit(result, result["e_min"], result["e_max"])

    # -------------------------------------------------------------------------
    # Matplotlib Rendering
    # -------------------------------------------------------------------------
    def update_plots(self):
        if self.energy is None:
            return

        # Calculate Tauc Y-Axis: (alpha * h*nu)^n
        self.tauc_y = (self.absorbance * self.energy) ** self.transition_exponent

        # 1. Top Plot: Raw Absorption Spectrum
        self.ax_abs.clear()
        self.ax_abs.plot(self.wavelength, self.absorbance, color='crimson', lw=1.8, label='Absorption')
        self.ax_abs.set_xlabel("Wavelength (nm)")
        self.ax_abs.set_ylabel("Absorbance / Alpha")
        self.ax_abs.set_title("Raw Optical Absorption Spectrum")
        self.ax_abs.grid(True, linestyle='--', alpha=0.5)

        # 2. Bottom Plot: Initial Tauc Spectrum
        self.calculate_tauc_fit()

    def plot_tauc(self, e_min, e_max, slope, intercept, e_gap):
        self.ax_tauc.clear()

        # Plot Tauc Data
        n_str = "2" if self.transition_exponent == 2.0 else "0.5"
        self.ax_tauc.plot(
            self.energy, self.tauc_y, 'o-', color='navy', ms=3, lw=1, alpha=0.7, label=f'Data (n={n_str})'
        )

        # Plot Extrapolated Linear Line
        x_extrap = np.linspace(e_gap * 0.95, e_max * 1.05, 100)
        y_extrap = slope * x_extrap + intercept
        
        fit_label = format_eg(self.last_fit) if getattr(self, "last_fit", None) else f"E_g: {e_gap:.3f} eV"
        self.ax_tauc.plot(
            x_extrap, y_extrap, 'r--', lw=2,
            label=f'Linear Fit ({fit_label})'
        )

        # Highlight Range Region Bars
        self.ax_tauc.axvspan(e_min, e_max, color='gold', alpha=0.25, label='Fit Window')
        self.ax_tauc.axvline(e_min, color='orange', linestyle=':')
        self.ax_tauc.axvline(e_max, color='orange', linestyle=':')

        # Mark Band Gap Intersection Point
        self.ax_tauc.plot(e_gap, 0, 'go', ms=8, label=f'X-Intercept ({e_gap:.2f} eV)')
        self.ax_tauc.axhline(0, color='black', lw=0.8)

        # Axis Labels & Formatting
        y_label = r'$(\alpha \cdot h\nu)^2$' if self.transition_exponent == 2.0 else r'$(\alpha \cdot h\nu)^{0.5}$'
        self.ax_tauc.set_xlabel("Photon Energy $h\\nu$ (eV)")
        self.ax_tauc.set_ylabel(y_label)
        self.ax_tauc.set_title("Tauc Plot Transformation")
        
        # Keep y-axis bounds clean
        y_max = np.max(self.tauc_y) * 1.05
        self.ax_tauc.set_ylim(-0.05 * y_max, y_max)
        self.ax_tauc.grid(True, linestyle='--', alpha=0.5)
        self.ax_tauc.legend(loc='upper left', fontsize='small')

        self.figure.tight_layout()
        self.canvas.draw()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = TaucApp()
    window.show()
    sys.exit(app.exec())