"""Global exception hook for the Qt app.

Under PyQt6 an unhandled exception in a slot calls ``sys.excepthook``; with
the default hook PyQt aborts the whole application. Installing this hook logs
the traceback and shows it in a dialog instead, so the user keeps working and
can copy the details into a bug report.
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
        box.exec()
    return details


def install_excepthook() -> None:
    """Route uncaught exceptions to :func:`handle_uncaught_exception`."""
    sys.excepthook = handle_uncaught_exception
