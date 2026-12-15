"""Item 13 of the 2026-12-15 review: the bug-report dialog.

It must show exactly what is sent, let the user leave out paths, never send
the home folder (user name), and send without blocking the GUI thread.
"""
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from ui.bug_report_dialog import (
    FORM_FIELDS, REMOVED, build_details, build_metadata, build_payload,
    redact_home, send_report, strip_traceback_paths,
)

HOME = r"C:\Users\jdoe"
STATE = {
    "os": "Windows 11 (AMD64)", "python": "3.11.9", "technique": "Absorption",
    "json_path": r"C:\Users\jdoe\OneDrive\Lab\Sample A\exp.json",
    "base_dir": r"C:\Users\jdoe\OneDrive\Lab", "remote": "False",
}
TRACEBACK = (
    "Traceback (most recent call last):\n"
    '  File "C:\\Users\\jdoe\\Spectra-Link\\ui\\sidebar.py", line 12, in f\n'
    "    x()\n"
    "ZeroDivisionError: division by zero\n"
)


# --------------------------------------------------------------------------
#  Pure helpers
# --------------------------------------------------------------------------
def test_redact_home_replaces_home_folder_in_both_slash_styles_and_any_case():
    assert redact_home(r"C:\Users\jdoe\data\x.json", HOME) == r"~\data\x.json"
    assert redact_home("c:/users/JDOE/data", HOME) == "~/data"
    assert redact_home(r"D:\shared\x.json", HOME) == r"D:\shared\x.json"


def test_metadata_with_paths_redacts_home():
    text = build_metadata(STATE, include_paths=True, home=HOME)
    assert r"Current JSON: ~\OneDrive\Lab\Sample A\exp.json" in text
    assert r"Base Dir: ~\OneDrive\Lab" in text
    assert "jdoe" not in text


def test_metadata_without_paths_removes_them():
    text = build_metadata(STATE, include_paths=False, home=HOME)
    assert f"Current JSON: {REMOVED}" in text and f"Base Dir: {REMOVED}" in text
    assert "OneDrive" not in text
    assert "Active Technique: Absorption" in text and "OS: Windows 11" in text


def test_traceback_paths_are_reduced_to_file_names():
    assert strip_traceback_paths(TRACEBACK).count('File "sidebar.py"') == 1
    details = build_details("It crashed.", TRACEBACK, include_paths=False, home=HOME)
    assert details.startswith("It crashed.\n\n--- ERROR DETAILS ---\nTraceback")
    assert "Users" not in details and "ZeroDivisionError" in details
    with_paths = build_details("", TRACEBACK, include_paths=True, home=HOME)
    assert r'File "~\Spectra-Link\ui\sidebar.py"' in with_paths


def test_payload_uses_the_form_fields():
    payload = build_payload("A", "B", "C", "D")
    assert payload == {FORM_FIELDS["name"]: "A", FORM_FIELDS["summary"]: "B",
                       FORM_FIELDS["details"]: "C", FORM_FIELDS["metadata"]: "D"}


class _Response:
    def __init__(self, status_code):
        self.status_code = status_code


def test_send_report_reports_status_and_network_errors_without_raising():
    seen = {}

    def ok_post(url, data, timeout):
        seen.update(url=url, data=data, timeout=timeout)
        return _Response(200)

    assert send_report({"k": "v"}, ok_post)[0] is True
    assert seen["data"] == {"k": "v"} and seen["timeout"] > 0
    ok, msg = send_report({}, lambda *a, **k: _Response(500))
    assert not ok and "500" in msg

    def broken(*args, **kwargs):
        raise ConnectionError("offline")
    ok, msg = send_report({}, broken)
    assert not ok and "offline" in msg


# --------------------------------------------------------------------------
#  Dialog
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def wait_until(app, condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def make_dialog(post, error_details=""):
    from ui.bug_report_dialog import BugReportDialog
    dialog = BugReportDialog(None, error_details=error_details, post=post)
    dialog._state = dict(STATE)          # fixed state instead of the live app
    dialog.update_preview()
    return dialog


def test_preview_shows_exactly_what_is_sent(app, monkeypatch):
    monkeypatch.setattr("ui.bug_report_dialog.Path.home", classmethod(lambda cls: HOME))
    dialog = make_dialog(post=None, error_details=TRACEBACK)
    dialog.edit_name.setText("J. Doe")
    dialog.edit_title.setText("Plot fails")
    dialog.edit_desc.setPlainText("Clicked plot.")
    payload = dialog.payload()
    preview = dialog.preview.toPlainText()
    for value in payload.values():
        assert value in preview
    assert "jdoe" not in preview.lower().replace("j. doe", "")

    dialog.chk_paths.setChecked(False)
    payload = dialog.payload()
    assert "OneDrive" not in "".join(payload.values())
    assert "OneDrive" not in dialog.preview.toPlainText()


def test_submit_sends_in_background_and_does_not_block(app):
    release = threading.Event()
    sent = {}

    def slow_post(url, data, timeout):
        sent["thread"] = threading.current_thread()
        sent["data"] = data
        release.wait(5)
        return _Response(200)

    dialog = make_dialog(slow_post)
    dialog.edit_title.setText("Plot fails")
    start = time.monotonic()
    dialog.submit_report()
    assert time.monotonic() - start < 0.5           # returned while the post is still waiting
    assert dialog.is_sending() and not dialog.btn_submit.isEnabled()
    assert wait_until(app, lambda: "thread" in sent)
    assert sent["thread"] is not threading.main_thread()
    assert sent["data"] == dialog.payload()

    release.set()
    assert wait_until(app, lambda: not dialog.is_sending())
    assert dialog.result() == dialog.DialogCode.Accepted


def test_failed_send_keeps_dialog_open_with_message(app):
    dialog = make_dialog(lambda *a, **k: _Response(503))
    dialog.edit_title.setText("Plot fails")
    dialog.submit_report()
    assert wait_until(app, lambda: not dialog.is_sending())
    assert "503" in dialog.lbl_status.text()
    assert dialog.btn_submit.isEnabled() and dialog.result() != dialog.DialogCode.Accepted


def test_summary_is_required(app):
    calls = []
    dialog = make_dialog(lambda *a, **k: calls.append(1))
    dialog.submit_report()
    assert "summary" in dialog.lbl_status.text().lower()
    assert calls == [] and not dialog.is_sending()


def test_crash_dialog_report_opens_bug_report_with_traceback(app):
    from ui.excepthook import open_bug_report
    dialog = open_bug_report(TRACEBACK, modal=False)
    assert "ZeroDivisionError" in dialog.preview.toPlainText()
    assert "--- ERROR DETAILS ---" in dialog.payload()[FORM_FIELDS["details"]]
