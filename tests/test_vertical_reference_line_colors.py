import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import matplotlib.pyplot as plt
import numpy as np
from PyQt6.QtWidgets import QApplication, QComboBox

from config.techniques import TRACE_COLORS
from processors.abs_processor import ABSProcessor
from ui.analysis_settings_panel import _VerticalLinesWidget, _palette


def test_vertical_line_color_is_editable_and_emitted():
    app = QApplication.instance() or QApplication([])
    widget = _VerticalLinesWidget(
        [
            {"x": 2.3, "label": "Peak", "show_legend": True, "color": "blue"},
            {"x": 3.1, "label": "Legacy"},
        ],
        _palette(True),
    )
    row = widget.rows_layout.itemAt(0).widget()
    color_combo = row.findChild(QComboBox)
    legacy_color_combo = widget.rows_layout.itemAt(1).widget().findChild(QComboBox)
    emitted = []
    widget.changed.connect(emitted.append)

    assert [color_combo.itemText(i) for i in range(color_combo.count())] == TRACE_COLORS
    assert color_combo.currentText() == "blue"
    assert legacy_color_combo.currentText() == "black"

    color_combo.setCurrentText("green")
    line = emitted[-1][0]
    assert line == {
        "x": 2.3,
        "label": "Peak",
        "show_legend": True,
        "color": "green",
    }
    assert emitted[-1][1]["color"] == "black"

    widget.close()
    app.processEvents()


def test_absorption_plot_uses_reference_line_color():
    processor = ABSProcessor(None)
    processor.get_json_data = lambda path=None: {
        "analysis_settings": {
            "convert_to_ev": True,
            "show_vertical_lines": True,
            "vertical_lines": [{"x": 2.3, "label": "Peak", "color": "green"}],
        }
    }
    processor._load_traces = lambda json_data, json_path, settings: [
        {
            "wavelengths": np.array([400.0, 500.0]),
            "absorbance": np.array([0.1, 0.2]),
            "label": "Sample",
        }
    ]
    processor._process_trace = lambda wavelengths, absorbance, settings, index: (
        wavelengths,
        absorbance,
    )

    figure, ax = plt.subplots()
    try:
        assert processor.generate_plot(figure, ax=ax)
        assert ax.lines[0].get_color() == "green"
        assert ax.lines[0].get_label() == "Peak"
    finally:
        plt.close(figure)
