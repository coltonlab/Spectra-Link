import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget

from processors import factory
from ui.comparison_tab import ComparisonTab
from utils.project_manager import ProjectManager


class _ParentWindow(QWidget):
    experimentDataChanged = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.dark_mode = True


class _PlotProcessor:
    def generate_plot(self, figure, ax=None, **kwargs):
        ax.plot([0, 1], [0, 1])
        ax.set_xlabel("Wavelength (nm)")


def test_comparison_x_axis_toggle_controls_all_subplot_ticks(monkeypatch):
    app = QApplication.instance() or QApplication([])
    parent = _ParentWindow()
    monkeypatch.setattr(
        ProjectManager,
        "read_json",
        staticmethod(lambda path: {"core": {"technique": "test"}}),
    )
    monkeypatch.setattr(factory, "get_processor", lambda tech, parent: _PlotProcessor())

    tab = ComparisonTab(parent)
    tab.rows = 2
    tab.cols = 2
    tab.grid_data = {
        (row, col): [{"path": f"/sample/{row}-{col}.json", "axis": 1}]
        for row in range(2)
        for col in range(2)
    }

    tab.rebuild_plots()
    assert all(not tab.figure.axes[index].get_xticklabels() for index in (0, 1))
    assert all(tab.figure.axes[index].get_xticklabels() for index in (2, 3))

    tab.settings_panel.chk_x_axis_all.setChecked(True)
    assert all(ax.get_xticklabels() for ax in tab.figure.axes)
    assert all(ax.get_xlabel() == "Wavelength (nm)" for ax in tab.figure.axes)
    assert all(ax.xaxis.label.get_visible() for ax in tab.figure.axes)

    tab.settings_panel.chk_x_axis_all.setChecked(False)
    assert all(not tab.figure.axes[index].get_xticklabels() for index in (0, 1))
    assert all(tab.figure.axes[index].get_xticklabels() for index in (2, 3))
    assert all(not tab.figure.axes[index].get_xlabel() for index in (0, 1))

    tab.close()
    parent.close()
    app.processEvents()
