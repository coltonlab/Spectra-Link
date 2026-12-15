from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QTabWidget, QComboBox, QPushButton,
    QLabel, QInputDialog, QMessageBox, QFileDialog,
    QCheckBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QSpinBox, QDoubleSpinBox, QFrame,
    QDialog, QLineEdit, QPlainTextEdit, QDialogButtonBox, QFormLayout, QMenu
)
from PyQt6.QtCore import Qt, QTimer, QRunnable, QThreadPool, pyqtSlot, QObject, pyqtSignal
from PyQt6.QtGui import QColor, QBrush

from config.techniques import TECHNIQUE_CONFIG, SCAN_TYPE_COLORS
from ui.theme import get_theme
from utils.project_manager import ProjectManager
from utils.app_logger import logger # Import the global logger
from utils.discovery_data_mapper import DiscoveryDataMapper
from utils.multi_scan_import import display_name, is_scan_ref, raw_file_exists, split_repeated_spectra_file

# ──────────────────────────────────────────────────────────────────────────────
#  Background Save Worker
# ──────────────────────────────────────────────────────────────────────────────
class SaveSignals(QObject):
    finished = pyqtSignal(bool, str)  # success, path that was saved

class SaveWorker(QRunnable):
    """Task to write JSON data to disk in a background thread."""
    def __init__(self, path, data, seq=None):
        super().__init__()
        self.path = path
        self.data = data
        self.seq = seq  # snapshot order; an older snapshot never overwrites a newer one
        self.signals = SaveSignals()

    @pyqtSlot()
    def run(self):
        try:
            success = ProjectManager.write_json(self.path, self.data, seq=self.seq)
            self.signals.finished.emit(success, str(self.path))
        except Exception as e:
            logger.error(f"Background save failed for {self.path}: {e}")
            self.signals.finished.emit(False, str(self.path))

# ──────────────────────────────────────────────────────────────────────────────
#  Discovery / Selection tab
# ──────────────────────────────────────────────────────────────────────────────
class DiscoveryTab(QWidget):
    def __init__(self, parent_window):
        super().__init__()
        self.parent_window = parent_window
        self._current_technique = None
        self._current_json_path = None
        self._autosave_pending  = False
        self._loading           = False  # True while the UI is filled from JSON
        self._last_file_dir     = None 
        self._param_widgets: dict = {} 
        self._raw_data_windows = []  # Track open windows to prevent garbage collection

        self._autosave_timer = QTimer()
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(800)
        self._autosave_timer.timeout.connect(self._write_json)

        self._build_ui()
        # Initialize theme state
        self.apply_theme(self.parent_window.dark_mode)

    def apply_theme(self, is_dark: bool):
        """Updates all stylesheet-heavy components based on theme."""
        T = get_theme(is_dark)
        
        # 1. Labels and Titles
        self.lbl_title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {T.text_primary};")
        self.lbl_save_status.setStyleSheet(f"color: {T.text_secondary}; font-size: 10px; font-style: italic;")
        
        # Update target label color based on status
        if "No experiment" in self.lbl_target.text():
            self.lbl_target.setStyleSheet(f"color: {T.target_no_exp_fg}; font-style: italic; font-size: 11px;")
        else:
            self.lbl_target.setStyleSheet(f"color: {T.target_exp_fg}; font-style: normal; font-size: 11px;")

        # 2. Parameters Frame
        self.params_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {T.bg_main};
                border: 1px solid {T.border};
                border-radius: 6px;
            }}
        """)
        self.params_header.setStyleSheet(f"color: {T.text_secondary}; font-size: 10px; font-weight: bold; text-transform: uppercase; border: none; background: transparent;")
        self.params_placeholder.setStyleSheet(f"color: {T.text_secondary}; font-style: italic; font-size: 11px; border: none; background: transparent;")

        # 3. Table Styles
        table_selected_bg = T.table_selected_bg_dark if is_dark else T.table_selected_bg_light
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {T.bg_table}; gridline-color: {T.border};
                color: {T.text_primary}; font-size: 12px;
                border: 1px solid {T.border}; border-radius: 4px;
            }}
            QTableWidget::item:selected {{ background-color: {table_selected_bg}; color: {T.accent_text}; }}
            QHeaderView::section {{
                background-color: {T.table_header_bg}; 
                color: {T.table_header_fg};
                padding: 5px; border: none;
                border-bottom: 1px solid {T.border};
                font-weight: bold; font-size: 11px;
            }}
        """)

        # 4. Input Widgets (ComboBoxes and SpinBoxes in the table)
        # These are usually refreshed when the table is rebuilt, but we can set defaults
        self._set_badge_style(self._current_technique)

        # Update existing input widgets in the table (ComboBox, SpinBox, Notes)
        for row in range(self.table.rowCount()):
            for col in range(self.table.columnCount()):
                w = self.table.cellWidget(row, col)
                if isinstance(w, (QComboBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit)):
                    w.setStyleSheet(self._get_widget_style(w, is_dark))
        
        self._update_global_params_style(is_dark)

        # 6. Refresh existing table rows for theme-specific colors
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 1)
            if combo:
                # Update the row background
                self._update_row_color(row, combo.currentText())
        
        # 7. Update all open Raw Data inspection windows
        for dlg in self._raw_data_windows:
            dlg.apply_theme(is_dark)

    def _get_widget_style(self, widget, is_dark):
        T = get_theme(is_dark)
        if isinstance(widget, QComboBox):
            return f"QComboBox {{ background-color: {T.combo_bg}; color: {T.combo_fg}; border: 1px solid {T.combo_border}; border-radius: 3px; padding: 2px 6px; min-width: 100px; }} QComboBox::drop-down {{ border: none; }}"
        elif isinstance(widget, QDoubleSpinBox):
            if widget.isEnabled():
                return f"QDoubleSpinBox {{ background-color: {T.spin_bg}; color: {T.spin_fg}; border: 1px solid {T.spin_border}; border-radius: 3px; padding: 2px 4px; min-width: 80px; }}"
            return f"QDoubleSpinBox {{ background-color: {T.spin_disabled_bg}; color: {T.spin_disabled_fg}; border: 1px solid {T.spin_border}; border-radius: 3px; padding: 2px 4px; min-width: 80px; }}"
        elif isinstance(widget, (QLineEdit, QPlainTextEdit)):
            cls = "QLineEdit" if isinstance(widget, QLineEdit) else "QPlainTextEdit"
            return f"{cls} {{ background-color: {T.bg_input}; color: {T.text_primary}; border: 1px solid {T.border}; border-radius: 3px; padding: 2px 6px; min-width: 100px; }}"
        return ""

    def _update_global_params_style(self, is_dark):
        for widget in self._param_widgets.values():
            widget.setStyleSheet(self._get_widget_style(widget, is_dark))

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        # Header
        header = QHBoxLayout()
        self.lbl_title = QLabel("Discovery / Selection") 
        header.addWidget(self.lbl_title)
        header.addStretch()

        self.lbl_technique_badge = QLabel("—")
        self.lbl_technique_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_technique_badge.setFixedHeight(34)
        self.lbl_technique_badge.setMinimumWidth(220)
        header.addWidget(self.lbl_technique_badge)
        root.addLayout(header)

        # Divider
        self.line = QFrame()
        self.line.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(self.line)

        # Status row
        status_row = QHBoxLayout()
        self.lbl_target = QLabel("No experiment selected.")
        status_row.addWidget(self.lbl_target)
        status_row.addStretch()

        self.lbl_save_status = QLabel("")
        status_row.addWidget(self.lbl_save_status)
        root.addLayout(status_row)

        # Parameters panel
        self.params_frame = QFrame()
        self.params_frame.setMinimumHeight(90)
        self.params_frame.setMaximumHeight(140)

        params_inner = QVBoxLayout(self.params_frame)
        params_inner.setContentsMargins(12, 8, 12, 8)
        params_inner.setSpacing(8)

        self.params_header = QLabel("Experiment Parameters")
        params_inner.addWidget(self.params_header)

        self._params_dynamic_layout = QHBoxLayout()
        self._params_dynamic_layout.setSpacing(12)
        params_inner.addLayout(self._params_dynamic_layout)

        self.params_placeholder = QLabel("Select an experiment to load or add files.")
        self.params_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        params_inner.addWidget(self.params_placeholder, stretch=1)
        root.addWidget(self.params_frame)

        # Table
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_table_context_menu)
        self.table.itemChanged.connect(self._schedule_autosave)
        root.addWidget(self.table, stretch=1)

        # Buttons (Keep colors consistent but adjust text color if needed)
        btn_row = QHBoxLayout()
        self.btn_add    = QPushButton("＋  Add Files")
        self.btn_remove = QPushButton("✕  Remove Selected")
        self.btn_clear  = QPushButton("Clear All")

        self.btn_add.clicked.connect(self._add_files)
        self.btn_remove.clicked.connect(self._remove_selected)
        self.btn_clear.clicked.connect(self._clear_all)

        T = get_theme(self.parent_window.dark_mode)
        self.btn_add.setStyleSheet(f"QPushButton {{ background-color: {T.btn_add}; color: {T.text_btn}; border: none; padding: 7px 16px; border-radius: 4px; font-size: 12px; }} QPushButton:hover {{ background-color: {T.btn_add_hover}; }}")
        self.btn_remove.setStyleSheet(f"QPushButton {{ background-color: {T.btn_remove}; color: {T.text_btn}; border: none; padding: 7px 16px; border-radius: 4px; font-size: 12px; }} QPushButton:hover {{ background-color: {T.btn_remove_hover}; }}")
        self.btn_clear.setStyleSheet(f"QPushButton {{ background-color: {T.btn_clear}; color: {T.text_btn}; border: none; padding: 7px 16px; border-radius: 4px; font-size: 12px; }} QPushButton:hover {{ background-color: {T.btn_clear_hover}; }}")
        
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_remove)
        btn_row.addWidget(self.btn_clear)
        btn_row.addStretch()
        root.addLayout(btn_row)

        self._rebuild_columns_for_technique(None)

    def _make_spin_style(self, is_dark=None):
        # Fallback to current parent state if not provided
        dark = is_dark if is_dark is not None else self.parent_window.dark_mode
        T = get_theme(dark)
        return f"QDoubleSpinBox {{ background-color: {T.spin_bg}; color: {T.spin_fg}; border: 1px solid {T.spin_border}; border-radius: 3px; padding: 2px 4px; min-width: 80px; }}"

    def _disabled_spin_style(self):
        dark = self.parent_window.dark_mode
        T = get_theme(dark)
        return f"QDoubleSpinBox {{ background-color: {T.spin_disabled_bg}; color: {T.spin_disabled_fg}; border: 1px solid {T.spin_border}; border-radius: 3px; padding: 2px 4px; min-width: 80px; }}"

    # ... Include other helper methods, ensuring they use self.parent_window.dark_mode for logic ...
    # ------------------------------------------------------------------ BADGE
    def _set_badge_style(self, technique):
        if technique and technique in TECHNIQUE_CONFIG:
            cfg = TECHNIQUE_CONFIG[technique]
            self.lbl_technique_badge.setText(technique)
            self.lbl_technique_badge.setStyleSheet(f"""
                QLabel {{
                    background-color: {cfg['badge_color']};
                    color: {cfg['badge_text_color']};
                    border-radius: 6px; font-size: 14px;
                    font-weight: bold; padding: 0 16px; letter-spacing: 1px;
                }}
            """)
        else:
            T = get_theme(self.parent_window.dark_mode)
            self.lbl_technique_badge.setText("No experiment selected")
            self.lbl_technique_badge.setStyleSheet(f"""
                QLabel {{
                    background-color: {T.badge_none_bg}; color: {T.badge_none_fg};
                    border-radius: 6px; font-size: 12px;
                    font-weight: bold; padding: 0 16px;
                }}
            """)

    # ------------------------------------------------------------------ PARAMETER UI
    def rebuild_parameter_ui(self, technique: str | None) -> None:
        """
        Dynamically rebuild the Experiment Parameters panel for *technique*.

        Reads TECHNIQUE_CONFIG[technique]["global_params"] — a list of dicts:
            [
                {"key": "temperature", "label": "Temperature (K)",
                 "min": 0, "max": 9999, "default": 295, "step": 1, "decimals": 0},
                ...
            ]

        Stores live widget references in self._param_widgets so that
        _write_json / _load_from_json can read/write parameters generically.
        """
        T = get_theme(self.parent_window.dark_mode)
        SPINBOX_STYLE = f"""
            QDoubleSpinBox {{
                background-color: {T.spin_bg}; color: {T.spin_fg};
                border: 1px solid {T.spin_border}; border-radius: 3px;
                padding: 4px 8px; min-width: 80px;
            }}
            QDoubleSpinBox:disabled {{
                background-color: {T.spin_disabled_bg}; color: {T.spin_disabled_fg};
            }}
        """
        LABEL_STYLE = f"color: {T.text_secondary}; font-size: 12px; border: none; background: transparent;"

        # ── 1. Clear previous dynamic widgets ────────────────────────────────
        self._param_widgets = {}
        while self._params_dynamic_layout.count():
            item = self._params_dynamic_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # ── 2. No technique → show placeholder ───────────────────────────────
        if technique is None or technique not in TECHNIQUE_CONFIG:
            self.params_placeholder.setVisible(True)
            return

        cfg           = TECHNIQUE_CONFIG[technique]
        global_params = cfg.get("global_params", [])

        self.params_placeholder.setVisible(not bool(global_params))

        # ── 3. Build one input widget per global_param entry ────────────────
        for param in global_params:
            key        = param["key"]
            label      = param.get("label", key)
            param_type = param.get("type", "numeric")
            default    = param.get("default", "" if param_type == "text" else 0.0)

            lbl = QLabel(f"{label}:")
            lbl.setStyleSheet(LABEL_STYLE)

            if param_type == "text":
                widget = QLineEdit(str(default))
                widget.setStyleSheet(self._get_widget_style(widget, self.parent_window.dark_mode))
                widget.textChanged.connect(self._schedule_autosave)
            elif param_type == "combo":
                widget = QComboBox()
                widget.addItems(param.get("options", []))
                widget.setCurrentText(str(default))
                widget.setStyleSheet(self._get_widget_style(widget, self.parent_window.dark_mode))
                widget.currentTextChanged.connect(self._schedule_autosave)
            else:
                mn       = param.get("min",      0.0)
                mx       = param.get("max",   9999.0)
                step     = param.get("step",     1.0)
                decimals = param.get("decimals",   0)

                widget = QDoubleSpinBox()
                widget.setRange(mn, mx)
                widget.setSingleStep(step)
                widget.setDecimals(decimals)
                try:
                    widget.setValue(float(default))
                except (TypeError, ValueError):
                    widget.setValue(0.0)
                widget.setStyleSheet(self._get_widget_style(widget, self.parent_window.dark_mode))
                widget.valueChanged.connect(self._schedule_autosave)

            self._params_dynamic_layout.addWidget(lbl)
            self._params_dynamic_layout.addWidget(widget)
            self._param_widgets[key] = widget

        self._params_dynamic_layout.addStretch()

    # ------------------------------------------------------------------ COLUMNS
    def _rebuild_columns_for_technique(self, technique):
        """Wipe table and rebuild headers for the given technique."""
        self.table.blockSignals(True)
        self.table.clear()
        self.table.setRowCount(0)
        self.table.blockSignals(False)

        if technique is None or technique not in TECHNIQUE_CONFIG:
            cols = ["Date", "Filename", "Scan Type", "Notes", "Full Path"]
            self.table.setColumnCount(len(cols))
            for i in range(self.table.columnCount()):
                self.table.setColumnHidden(i, False)
            self.table.setHorizontalHeaderLabels(cols)
            hh = self.table.horizontalHeader()
            hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents) # Date
            hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents) # Filename
            hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)          # Scan Type
            self.table.setColumnWidth(2, 120)
            hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)          # Notes
            self.table.setColumnHidden(len(cols)-1, True) # Hide Path
            return

        cfg         = TECHNIQUE_CONFIG[technique]
        local_param = cfg.get("local_param")
        has_local   = local_param is not None
        cols        = ["Date", "Filename", "Scan Type"]
        if has_local:
            cols.append(local_param["label"])
        cols.append("Notes")
        cols.append("Full Path")

        self.table.setColumnCount(len(cols))
        for i in range(self.table.columnCount()):
            self.table.setColumnHidden(i, False)
        self.table.setHorizontalHeaderLabels(cols)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents) # Date
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents) # Filename
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents) # Scan Type
        if has_local:
            hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents) # Local
            hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)          # Notes
        else:
            hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)          # Notes
        self.table.setColumnHidden(len(cols)-1, True) # Hide Path

    # ------------------------------------------------------------------ REFRESH TARGET
    def refresh_target_label(self):
        """Called by main window whenever sidebar selection changes.
        Reloads the table from the JSON of the selected experiment."""
        # Filling widgets from the JSON fires their change signals; suppress
        # autosave so that opening an experiment never rewrites its file.
        self._loading = True
        try:
            self._refresh_target_label()
        finally:
            self._loading = False
            self._autosave_timer.stop()

    def _refresh_target_label(self):
        pw = self.parent_window
        json_path = ProjectManager.Session.get_path()

        if json_path:
            # Extract display names from the file path
            exp_name = json_path.stem
            sample_name = json_path.parent.parent.name
            collab_name = json_path.parent.parent.parent.name

            self.lbl_target.setText(f"Target →  {collab_name}  /  {sample_name}  /  {exp_name}.json")
            T = get_theme(pw.dark_mode)
            self.lbl_target.setStyleSheet(f"color: {T.target_exp_fg}; font-style: normal; font-size: 11px;")
            
            self._current_json_path = json_path
            data = ProjectManager.Session.get_data()
            
            technique = data.get("core", {}).get("technique")
            self._current_technique = technique
            self._set_badge_style(technique)
            self._rebuild_columns_for_technique(technique)
            self.rebuild_parameter_ui(technique)
            self._load_from_json() # Data is already in session
        else:
            self.lbl_target.setText("No experiment selected — use the sidebar to select or create one.")
            T = get_theme(pw.dark_mode)
            self.lbl_target.setStyleSheet(f"color: {T.target_no_exp_fg}; font-style: italic; font-size: 11px;")
            self._current_json_path = None
            self._current_technique = None
            self._set_badge_style(None)
            self._rebuild_columns_for_technique(None)
            self.rebuild_parameter_ui(None)
            self.lbl_save_status.setText("")

    # ------------------------------------------------------------------ LOAD FROM JSON
    def _load_from_json(self):
        """Populate the table from an existing experiment JSON."""
        DiscoveryDataMapper.load_session_to_ui(self)
        self.lbl_save_status.setText("Loaded from JSON.")

    # ------------------------------------------------------------------ ADD FILES
    def _add_files(self):
        if not self._current_technique:
            QMessageBox.warning(self, "No Experiment",
                "Select an experiment in the sidebar first.")
            return

        initial_dir = self._last_file_dir if self._last_file_dir else str(self.parent_window.base_dir)

        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Data Files", initial_dir,
            "Data Files (*.xls *.txt *.csv *.dat *.asc *.sp);;All Files (*)"
        )
        if not files:
            return

        self._last_file_dir = str(Path(files[0]).parent)

        files_to_add = []
        source_directories = {}
        failed_files = []
        for file_path in files:
            try:
                split_files = split_repeated_spectra_file(file_path)
                files_to_add.extend(split_files)
                # Multi-scan files come back as '<file>|scan<N>' references;
                # nothing is written next to the raw data.
                for split_file in split_files:
                    source_directories[str(split_file)] = Path(file_path).parent.name
            except (OSError, ValueError) as error:
                logger.exception(f"Could not split selected data file {file_path}: {error}")
                failed_files.append(Path(file_path).name)

        if failed_files:
            QMessageBox.warning(
                self,
                "Could Not Import Files",
                "These files could not be read as scan files:\n" + "\n".join(failed_files),
            )
        if not files_to_add:
            return

        cfg         = TECHNIQUE_CONFIG[self._current_technique]
        scan_types  = cfg["scan_types"]
        local_param = cfg.get("local_param")
        has_local   = local_param is not None

        self.table.blockSignals(True)
        for fpath in files_to_add:
            fname = Path(fpath).name if not is_scan_ref(fpath) else display_name(fpath)
            row   = self.table.rowCount()
            self.table.insertRow(row)

            # Ensure items exist for all columns
            for col_idx in range(self.table.columnCount()):
                self.table.setItem(row, col_idx, QTableWidgetItem(""))

            # 0: Date
            date_folder = source_directories[str(fpath)]
            item_date = QTableWidgetItem(date_folder)
            item_date.setFlags(item_date.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, item_date)

            # 1: Filename
            item_name = QTableWidgetItem(fname)
            item_name.setFlags(item_name.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 1, item_name)

            # 2: Scan Type
            combo = self._make_scan_combo(scan_types, row)
            combo.setCurrentText("None")
            self.table.setCellWidget(row, 2, combo)

            # Local / Notes / Path
            notes_col = 3
            if has_local:
                spin = self._make_local_spin(local_param, value=local_param.get("default", 0))
                spin.setEnabled(False)
                spin.setStyleSheet(self._disabled_spin_style())
                self.table.setCellWidget(row, 3, spin)
                notes_col = 4
            
            self.table.setCellWidget(row, notes_col, self._make_notes_edit(""))

            # Hidden Path
            self.table.setItem(
                row,
                self.table.columnCount() - 1,
                QTableWidgetItem(str(fpath)),
            )

            self._update_row_color(row, "None")

        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        self._schedule_autosave()

    # ------------------------------------------------------------------ HELPERS
    def _make_scan_combo(self, scan_types, row):
        combo = QComboBox()
        combo.addItems(scan_types)
        T = get_theme(self.parent_window.dark_mode)
        combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {T.combo_bg}; color: {T.combo_fg};
                border: 1px solid {T.combo_border}; border-radius: 3px; padding: 2px 6px;
                min-width: 100px;
            }}
            QComboBox::drop-down {{ border: none; }}
        """)
        # Resolve the row when the signal fires, not when the combo is made:
        # after rows are removed above it, the creation-time index is stale.
        # Before the combo is placed in the table (during load), fall back to
        # the row it is about to occupy.
        combo.currentTextChanged.connect(
            lambda text, c=combo, r=row: self._on_scan_type_changed(
                self._row_of_cell_widget(c, 2, default=r), text
            )
        )
        return combo

    def _row_of_cell_widget(self, widget, col, default=-1):
        """Return the table row whose cell widget in ``col`` is ``widget``."""
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, col) is widget:
                return r
        return default

    def _make_local_spin(self, local_param: dict, value=0):
        """Create a QDoubleSpinBox for the table's local-param column."""
        spin = QDoubleSpinBox()
        spin.setRange(local_param.get("min", -9999), local_param.get("max", 9999))
        spin.setSingleStep(local_param.get("step", 1))
        spin.setDecimals(local_param.get("decimals", 0))
        spin.setValue(value)
        spin.setStyleSheet(self._make_spin_style())
        spin.valueChanged.connect(self._schedule_autosave)
        return spin

    def _make_notes_edit(self, text):
        edit = QPlainTextEdit(text)
        edit.setPlaceholderText("Add notes...")
        edit.setTabChangesFocus(True)
        
        # Match your existing styling
        edit.setStyleSheet(self._get_widget_style(edit, self.parent_window.dark_mode))
        
        # Remove the scrollbar for a cleaner "growing" look
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        # 1. Set the initial height based on existing text
        self._adjust_note_height(edit)
        
        # 2. Connect signals
        edit.textChanged.connect(self._schedule_autosave)
        # This lambda ensures the box grows as you type
        edit.textChanged.connect(lambda: self._adjust_note_height(edit))
        
        return edit

    def _adjust_note_height(self, edit):
        """Calculates the required height based on line count."""
        # Count how many lines are currently in the document
        line_count = edit.document().lineCount()
        
        # Base height for 1 line is ~30px. 
        # If more than 1 line, we increase it (e.g., to 45px or 60px).
        if line_count <= 1:
            new_height = 30
        else:
            # You can cap this at 45 or 60 depending on your preference
            new_height = 45 
            
        edit.setFixedHeight(new_height)
        
        # CRITICAL: Tell the table row to snap to the new widget height
        # We use the widget's position to find the correct row
        pos = edit.pos()
        if not pos.isNull():
            index = self.table.indexAt(pos)
            if index.isValid():
                self.table.resizeRowToContents(index.row())

    def _on_scan_type_changed(self, row, text):
        cfg         = TECHNIQUE_CONFIG.get(self._current_technique, {})
        key_map     = cfg.get("json_key_map", {})
        local_param = cfg.get("local_param")

        # Determine if this scan type should be unique (a singleton).
        # 1. It must be in the key_map (i.e., mapped to a specific JSON key like 'blank_file').
        # 2. It must NOT be a scan type that accepts a local parameter (like in a series scan).
        is_active_local = False
        if local_param:
            is_active_local = text in local_param.get("active_scan_types", [])

        is_singleton = (text in key_map and key_map[text] != "none_files" and not is_active_local)

        # Unique scan types (those in json_key_map, excluding none_files) can only
        # appear once — demote any previous row with the same type to "None"
        if is_singleton:
            for r in range(self.table.rowCount()):
                if r != row:
                    combo = self.table.cellWidget(r, 2)
                    if combo and combo.currentText() == text:
                        combo.setCurrentText("None")
                        self._update_row_color(r, "None")

        self._update_row_color(row, text)

        # Enable/disable local-param spinbox based on active_scan_types
        if local_param:
            spin = self.table.cellWidget(row, 3)
            if isinstance(spin, QDoubleSpinBox):
                active = local_param.get("active_scan_types", [])
                if text in active:
                    spin.setEnabled(True)
                    spin.setStyleSheet(self._make_spin_style())
                else:
                    spin.setEnabled(False)
                    spin.setValue(local_param.get("default", 0))
                    spin.setStyleSheet(self._disabled_spin_style())

        self._schedule_autosave()

    def _show_table_context_menu(self, pos):
        """Displays a context menu for the data table."""
        item = self.table.itemAt(pos)
        if not item:
            return

        row = item.row()
        path_col = self.table.columnCount() - 1
        path_item = self.table.item(row, path_col)
        if not path_item or not path_item.text():
            return

        file_path = path_item.text()
        if not raw_file_exists(file_path):  # plain file or '<file>|scan<N>'
            return

        menu = QMenu(self)
        plot_act = menu.addAction("📈  Plot Raw Data")
        
        action = menu.exec(self.table.viewport().mapToGlobal(pos))
        if action == plot_act:
            from ui.raw_data_plot_dialog import RawDataPlotDialog
            dlg = RawDataPlotDialog(file_path, self.parent_window.dark_mode, self)

            # Store reference to allow multiple modeless windows to persist
            self._raw_data_windows.append(dlg)
            dlg.finished.connect(lambda: self._raw_data_windows.remove(dlg) if dlg in self._raw_data_windows else None)
            
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()

    def _update_row_color(self, row, scan_type):
        is_dark = self.parent_window.dark_mode
        T = get_theme(is_dark)
        
        # Look up the color tuple. Default to a neutral if not found.
        colors = SCAN_TYPE_COLORS.get(scan_type, ("#2a2a2a", "#ffffff"))
        
        # Select the color based on theme
        color_hex = colors[0] if is_dark else colors[1]
        
        # Also adjust text color for contrast
        text_color = T.row_text_fg_dark if is_dark else T.row_text_fg_light
        path_color = T.path_text_fg
        
        brush = QBrush(QColor(color_hex))
        text_brush = QBrush(QColor(text_color))
        path_brush = QBrush(QColor(path_color))

        for col in range(self.table.columnCount()):
            item = self.table.item(row, col)
            if item:
                item.setBackground(brush)
                item.setForeground(text_brush)

    def _remove_selected(self):
        rows = sorted(
            set(idx.row() for idx in self.table.selectedIndexes()),
            reverse=True
        )
        for r in rows:
            self.table.removeRow(r)
        self._schedule_autosave()

    def _clear_all(self):
        if self.table.rowCount() == 0:
            return
        reply = QMessageBox.question(
            self, "Clear All", "Remove all rows from the table?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.table.blockSignals(True)
            self.table.setRowCount(0)
            self.table.blockSignals(False)
            self._schedule_autosave()

    # ------------------------------------------------------------------ AUTOSAVE
    def _schedule_autosave(self, *_):
        """Reset the debounce timer on any change."""
        if not self._current_json_path or self._loading:
            return
        T = get_theme(self.parent_window.dark_mode)
        self.lbl_save_status.setText("Unsaved changes…")
        self.lbl_save_status.setStyleSheet(f"color: {T.save_pending_fg}; font-size: 10px; font-style: italic;")
        self._autosave_timer.start()

    def _write_json(self, background: bool = True):
        """Actually write the JSON — called by the debounce timer.

        ``background=False`` writes on the calling thread (used when flushing
        before an experiment switch or app close).
        """
        if not self._current_json_path or not self._current_technique:
            return
        if ProjectManager.Session.get_path() != self._current_json_path:
            # The session moved on without this tab being refreshed; never
            # write this table into another experiment's file.
            logger.warning("DiscoveryTab: session path changed; pending table edits were not saved.")
            return
        if not ProjectManager.Session.can_save():
            self._on_save_finished(False, str(self._current_json_path))
            return

        DiscoveryDataMapper.sync_ui_to_session(self)

        # Deep copy + sequence number, taken now on the GUI thread
        path, data_snapshot, seq = ProjectManager.Session.snapshot()

        if not background:
            ok = ProjectManager.write_json(path, data_snapshot, seq=seq)
            self._on_save_finished(ok, str(path))
            return

        # Offload the disk I/O to the global thread pool
        worker = SaveWorker(path, data_snapshot, seq)
        worker.signals.finished.connect(self._on_save_finished)
        QThreadPool.globalInstance().start(worker)

        # Update UI to "Saving..."
        self.lbl_save_status.setText("Saving…")

    def has_pending_save(self) -> bool:
        return self._autosave_timer.isActive()

    def flush_pending_save(self):
        """Write debounced edits now (before switching experiment, tab, or closing)."""
        if self._autosave_timer.isActive():
            self._autosave_timer.stop()
            self._write_json(background=False)

    def discard_pending_save(self):
        """Drop debounced edits (the experiment is being deleted)."""
        self._autosave_timer.stop()

    def _on_save_finished(self, success: bool, saved_path: str = ""):
        """Update the UI based on the result of the background save."""
        T = get_theme(self.parent_window.dark_mode)
        if success:
            self.lbl_save_status.setText("✓  Saved")
            self.lbl_save_status.setStyleSheet(f"color: {T.save_success_fg}; font-size: 10px; font-style: italic;")
            self.parent_window.experimentDataChanged.emit(saved_path or str(self._current_json_path))
        else:
            self.lbl_save_status.setText("Save failed! (Network error)")
            self.lbl_save_status.setStyleSheet(f"color: {T.save_error_fg}; font-size: 10px; font-weight: bold;")