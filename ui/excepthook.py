"""Global exception hook for the Qt app.

Under PyQt6 an unhandled exception in a slot calls ``sys.excepthook``; with
the default hook PyQt aborts the whole application. Installing this hook logs
the traceback and shows it in a dialog instead, so the user keeps working.
The dialog's "Report bug..." button opens the bug-report dialog with the
traceback filled in (shown, path-redacted, before anything is sent).
"""
from __future__ import annotations

import sys
import traceback
from types import TracebackType

from PyQt6.QtWidgets import QApplication, QMessageBox

from utils.app_logger import logger


def handle_uncaught_exception(
    exc_type: type[BaseException],
    exc: BaseException,
    tb: TracebackType | None,
    show_dialog: bool = True,
) -> str:
    """Log an uncaught exception and (optionally) show it to the user.

    Returns the formatted traceback text.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return ""

    details = "".join(traceback.format_exception(exc_type, exc, tb))
    logger.error("Uncaught exception:\n%s", details)

    if show_dialog and QApplication.instance() is not None:
        box = QMessageBox(
            QMessageBox.Icon.Critical,
            "Unexpected error",
            f"{exc_type.__name__}: {exc}\n\n"
            "Spectra-Link caught this error and is still running. "
            "Unsaved work may be affected; the details below are also in the log file.",
        )
        box.setDetailedText(details)
        report_button = box.addButton("Report bug...", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is report_button:
            open_bug_report(details)
    return details


def find_main_window():
    """The app's main window (the top-level widget with a discovery tab), or None."""
    for widget in QApplication.topLevelWidgets():
        if hasattr(widget, "discovery_tab"):
            return widget
    return None


def open_bug_report(error_details: str, modal: bool = True):
    """Open the bug-report dialog with an error traceback filled in."""
    from ui.bug_report_dialog import BugReportDialog
    dialog = BugReportDialog(find_main_window(), error_details=error_details)
    if modal:
        dialog.exec()
    return dialog


def install_excepthook() -> None:
    """Route uncaught exceptions to :func:`handle_uncaught_exception`."""
    sys.excepthook = handle_uncaught_exception
