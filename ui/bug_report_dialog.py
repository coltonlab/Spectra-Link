"""Bug-report dialog.

The report goes to the developers' Google Form. The dialog shows exactly what
will be sent before sending, lets the user leave out file paths, replaces the
user's home folder with ``~``, and sends on a worker thread so the GUI never
blocks (2026-12-15 review; ARCHITECTURE.md "Bug reports").
"""
from __future__ import annotations

import platform
import re
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QTextEdit, QVBoxLayout,
)

from utils.app_logger import logger

FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSfJUl8rIidPxycUJ0R_K-BgKiWs8vPxmSrDrAVJtjufXXN6sw/formResponse"
FORM_FIELDS = {
    "name": "entry.1755151959",
    "summary": "entry.152593343",
    "details": "entry.1436956166",
    "metadata": "entry.516745869",
}
SEND_TIMEOUT_S = 10
REMOVED = "(not included)"


# --------------------------------------------------------------------------
#  Pure helpers (no widgets)
# --------------------------------------------------------------------------
def redact_home(text: str, home: str | None = None) -> str:
    """Replace the user's home folder (which contains the user name) with '~'."""
    home = home if home is not None else str(Path.home())
    if not home or not text:
        return text
    variants = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    for variant in sorted(variants, key=len, reverse=True):
        text = re.sub(re.escape(variant), "~", text, flags=re.IGNORECASE)
    return text


_TRACEBACK_FILE = re.compile(r'File "([^"]+)"')


def strip_traceback_paths(text: str) -> str:
    """'File "C:\\...\\ui\\sidebar.py"' -> 'File "sidebar.py"' in a traceback."""
    def basename(match):
        name = re.split(r"[\\/]", match.group(1))[-1]
        return 'File "' + name + '"'
    return _TRACEBACK_FILE.sub(basename, text)


def collect_app_state(parent_window) -> dict:
    """Diagnostic state of the running app; values are plain strings."""
    tech, json_path = "None", "None"
    dt = getattr(parent_window, "discovery_tab", None)
    if dt is not None:
        tech = str(getattr(dt, "_current_technique", None) or "None")
        json_path = str(getattr(dt, "_current_json_path", None) or "None")
    check_remote = getattr(getattr(parent_window, "sidebar", None), "check_remote", None)
    remote = check_remote.isChecked() if check_remote is not None else "Unknown"
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "technique": tech,
        "json_path": json_path,
        "base_dir": str(getattr(parent_window, "base_dir", "Unknown")),
        "remote": str(remote),
    }


def build_metadata(state: dict, include_paths: bool, home: str | None = None) -> str:
    """Text of the metadata field. Paths are removed unless include_paths."""
    def path(value):
        return redact_home(value, home) if include_paths else REMOVED

    return "\n".join([
        "--- ENVIRONMENT ---",
        f"OS: {state['os']}",
        f"Python: {state['python']}",
        "--- SPECTRA-LINK STATE ---",
        f"Active Technique: {state['technique']}",
        f"Current JSON: {path(state['json_path'])}",
        f"Base Dir: {path(state['base_dir'])}",
        f"Remote Mode: {state['remote']}",
    ])


def build_details(description: str, error_details: str, include_paths: bool,
                  home: str | None = None) -> str:
    """User description plus, if given, the error traceback (paths redacted)."""
    if not error_details:
        return description
    tb = redact_home(error_details, home)
    if not include_paths:
        tb = strip_traceback_paths(tb)
    return f"{description}\n\n--- ERROR DETAILS ---\n{tb}".lstrip()


def build_payload(name: str, summary: str, details: str, metadata: str) -> dict:
    """Form fields exactly as they are posted."""
    return {
        FORM_FIELDS["name"]: name,
        FORM_FIELDS["summary"]: summary,
        FORM_FIELDS["details"]: details,
        FORM_FIELDS["metadata"]: metadata,
    }


def format_preview(name: str, summary: str, details: str, metadata: str) -> str:
    return (f"Name: {name or '(empty)'}\n"
            f"Summary: {summary or '(empty)'}\n\n"
            f"Details:\n{details or '(empty)'}\n\n"
            f"{metadata}")


def send_report(payload: dict, post=None, url: str = FORM_URL) -> tuple[bool, str]:
    """POST the report. Returns (ok, message); never raises."""
    if post is None:
        import requests
        post = requests.post
    try:
        response = post(url, data=payload, timeout=SEND_TIMEOUT_S)
    except Exception as exc:   # network errors of any kind are reported to the user
        return False, f"Could not reach the report server: {exc}"
    if response.status_code == 200:
        return True, "Report sent. Thank you!"
    return False, f"The report server answered with HTTP {response.status_code}."


# --------------------------------------------------------------------------
#  Background sending
# --------------------------------------------------------------------------
class _SendSignals(QObject):
    finished = pyqtSignal(bool, str)


class ReportSender(QRunnable):
    """Runs send_report on the global thread pool and emits finished(ok, message)."""

    def __init__(self, payload: dict, post=None):
        super().__init__()
        self.payload = payload
        self.post = post
        self.signals = _SendSignals()   # lives in the GUI thread; emit is queued

    def run(self):
        ok, message = send_report(self.payload, self.post)
        if ok:
            logger.info("Bug report submitted.")
        else:
            logger.error("Bug report not sent: %s", message)
        try:
            self.signals.finished.emit(ok, message)
        except RuntimeError:   # dialog and signals already gone
            pass


# --------------------------------------------------------------------------
#  Dialog
# --------------------------------------------------------------------------
class BugReportDialog(QDialog):
    """Bug report form with a live preview of exactly what is sent."""

    def __init__(self, parent_window, error_details: str = "", post=None):
        super().__init__(parent_window)
        self.parent_window = parent_window
        self.error_details = error_details
        self._post = post            # injectable for tests; default requests.post
        self._sender = None
        self._state = collect_app_state(parent_window)
        self.setWindowTitle("Report a Bug / Feedback")
        self.setMinimumWidth(520)
        self._init_ui()
        self.update_preview()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(8)

        layout.addWidget(QLabel("<b>Your Name</b> (optional)"))
        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("Leave empty to report anonymously")
        layout.addWidget(self.edit_name)

        layout.addWidget(QLabel("<b>Summary</b> (Short description of the problem)"))
        self.edit_title = QLineEdit()
        self.edit_title.setPlaceholderText("e.g., Analysis tab fails to plot Absorption data")
        layout.addWidget(self.edit_title)

        layout.addWidget(QLabel("<b>Steps to Reproduce / Details</b>"))
        self.edit_desc = QTextEdit()
        self.edit_desc.setPlaceholderText("What were you doing when the issue occurred?")
        self.edit_desc.setAcceptRichText(False)
        layout.addWidget(self.edit_desc)

        self.chk_paths = QCheckBox("Include file paths (experiment file, data folder, error locations)")
        self.chk_paths.setChecked(True)
        layout.addWidget(self.chk_paths)

        layout.addWidget(QLabel(
            "<b>This exact text will be sent</b> to the Spectra-Link developers' Google Form. "
            "Your home folder is shown as ~."
        ))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(160)
        layout.addWidget(self.preview)

        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        btn_layout = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_submit = QPushButton("Submit Report")
        self.btn_submit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_submit.setStyleSheet("font-weight: bold; padding: 6px 16px;")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_submit.clicked.connect(self.submit_report)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_submit)
        layout.addLayout(btn_layout)

        self.edit_name.textChanged.connect(self.update_preview)
        self.edit_title.textChanged.connect(self.update_preview)
        self.edit_desc.textChanged.connect(self.update_preview)
        self.chk_paths.toggled.connect(self.update_preview)

    # -- content ---------------------------------------------------------
    def _fields(self):
        include_paths = self.chk_paths.isChecked()
        return (
            self.edit_name.text().strip(),
            self.edit_title.text().strip(),
            build_details(self.edit_desc.toPlainText().strip(), self.error_details, include_paths),
            build_metadata(self._state, include_paths),
        )

    def payload(self) -> dict:
        return build_payload(*self._fields())

    def update_preview(self):
        self.preview.setPlainText(format_preview(*self._fields()))

    # -- sending ---------------------------------------------------------
    def _set_status(self, text: str, error: bool = False):
        self.lbl_status.setStyleSheet("color: #b00020;" if error else "color: #1b5e20;")
        self.lbl_status.setText(text)

    def submit_report(self):
        if not self.edit_title.text().strip():
            self._set_status("Please provide a summary for the bug report.", error=True)
            return
        self.btn_submit.setEnabled(False)
        self.btn_submit.setText("Sending...")
        self._set_status("Sending in the background...")
        self._sender = ReportSender(self.payload(), self._post)
        self._sender.signals.finished.connect(self._on_send_finished)
        QThreadPool.globalInstance().start(self._sender)

    def _on_send_finished(self, ok: bool, message: str):
        self._sender = None
        if ok:
            self._set_status(message)
            self.accept()
            return
        self._set_status(message + " You can try again.", error=True)
        self.btn_submit.setEnabled(True)
        self.btn_submit.setText("Submit Report")

    def is_sending(self) -> bool:
        return self._sender is not None
