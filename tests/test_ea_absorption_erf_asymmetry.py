import numpy as np
from PyQt6.QtWidgets import QApplication

from modeling_engines.ea_absorption_fitter_dashboard import EAAbsorptionFitterDashboard


def test_execute_fit_uses_asymmetry_controls_without_old_urbach_refs():
    app = QApplication.instance() or QApplication([])
    dashboard = EAAbsorptionFitterDashboard()

    x = np.linspace(2.0, 3.0, 200)
    y = 0.3 * np.exp(-((x - 2.6) ** 2) / 0.02) + 0.08 * x
    dashboard.x_data = x
    dashboard.y_data = y
    dashboard.spin_min_e.setValue(2.0)
    dashboard.spin_max_e.setValue(3.0)
    dashboard.bandgap_count_spin.setValue(1)
    dashboard.exciton_count_spin.setValue(2)

    dashboard.execute_fit()

    assert "Fit" in dashboard.lbl_results.text() or "Optimization Aborted" in dashboard.lbl_results.text()
