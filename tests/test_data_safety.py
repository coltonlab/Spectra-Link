"""Data-safety tests for experiment metadata saves (review items 7 and 8)."""
import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from utils.project_manager import ProjectManager

Session = ProjectManager.Session


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def clean_session():
    Session.clear()
    yield
    Session.clear()


def _write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# write_json: unique temp files, ordering, tombstones
# --------------------------------------------------------------------------
def test_write_json_leaves_no_temp_files(tmp_path):
    target = tmp_path / "exp.json"
    assert ProjectManager.write_json(target, {"a": 1})
    assert [p.name for p in tmp_path.iterdir()] == ["exp.json"]


def test_older_snapshot_never_overwrites_newer(tmp_path):
    target = tmp_path / "exp.json"
    old_seq = ProjectManager.next_save_seq()
    new_seq = ProjectManager.next_save_seq()

    assert ProjectManager.write_json(target, {"v": "new"}, seq=new_seq)
    assert ProjectManager.write_json(target, {"v": "old"}, seq=old_seq)  # finishes last

    assert json.loads(target.read_text())["v"] == "new"


def test_concurrent_saves_end_with_latest_snapshot(tmp_path):
    target = tmp_path / "exp.json"
    seqs = [ProjectManager.next_save_seq() for _ in range(20)]
    # Start the threads newest-first so completion order fights snapshot order.
    threads = [
        threading.Thread(target=ProjectManager.write_json, args=(target, {"seq": s}), kwargs={"seq": s})
        for s in reversed(seqs)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert json.loads(target.read_text())["seq"] == seqs[-1]
    assert [p.name for p in tmp_path.iterdir()] == ["exp.json"]


def test_save_snapshotted_before_delete_does_not_recreate_file(tmp_path):
    target = _write(tmp_path / "exp.json", {"a": 1})
    stale_seq = ProjectManager.next_save_seq()

    ProjectManager.delete_file(target)
    ProjectManager.write_json(target, {"a": 2}, seq=stale_seq)

    assert not target.exists()


def test_rename_refuses_to_overwrite_and_tombstones_old_path(tmp_path):
    a = _write(tmp_path / "a.json", {"n": "a"})
    _write(tmp_path / "b.json", {"n": "b"})
    with pytest.raises(FileExistsError):
        ProjectManager.rename_path(a, "b.json")

    stale_seq = ProjectManager.next_save_seq()
    new = ProjectManager.rename_path(a, "c.json")
    ProjectManager.write_json(a, {"n": "stale"}, seq=stale_seq)

    assert new == tmp_path / "c.json" and new.exists()
    assert not a.exists()


# --------------------------------------------------------------------------
# Session
# --------------------------------------------------------------------------
def test_session_refuses_to_save_over_unreadable_file(tmp_path):
    target = tmp_path / "exp.json"
    target.write_text("{ not json", encoding="utf-8")   # e.g. half-synced by OneDrive

    Session.load_experiment(target)
    Session.get_data()["analysis_settings"] = {"x": 1}

    assert not Session.can_save()
    assert Session.save() is False
    assert target.read_text(encoding="utf-8") == "{ not json"


def test_session_follows_renamed_file_and_folder(tmp_path):
    exp = _write(tmp_path / "Collab" / "Sample" / "JSON" / "E1.json", {"core": {}})
    Session.load_experiment(exp)

    assert Session.is_within(tmp_path / "Collab" / "Sample")
    assert Session.on_path_moved(tmp_path / "Collab" / "Sample", tmp_path / "Collab" / "S2")
    assert Session.get_path() == tmp_path / "Collab" / "S2" / "JSON" / "E1.json"

    assert Session.on_path_moved(Session.get_path(), tmp_path / "Collab" / "S2" / "JSON" / "E2.json")
    assert Session.get_path().name == "E2.json"
    assert not Session.on_path_moved(tmp_path / "Other", tmp_path / "Other2")


# --------------------------------------------------------------------------
# Opening an experiment never writes
# --------------------------------------------------------------------------
class _Signal:
    def __init__(self):
        self.calls = []

    def emit(self, *args):
        self.calls.append(args)


def _discovery_parent(tmp_path):
    return SimpleNamespace(dark_mode=False, base_dir=tmp_path, experimentDataChanged=_Signal())


def test_discovery_open_does_not_schedule_save_and_flush_writes(app, tmp_path):
    from ui.discovery_tab import DiscoveryTab

    exp = _write(tmp_path / "C" / "S" / "JSON" / "E.json", {
        "core": {"experiment_name": "E", "technique": "ABS Temp Series"},
        "data_files": {"none_files": [{"path": "2026-01-01/a.xls", "notes": "n"}]},
        "parameters": {"author": "someone"},
    })
    before = exp.read_bytes()
    tab = DiscoveryTab(_discovery_parent(tmp_path))

    Session.load_experiment(exp)
    tab.refresh_target_label()

    assert not tab.has_pending_save()
    assert exp.read_bytes() == before

    # A real edit is debounced, then flushed synchronously on switch/close.
    tab._param_widgets["author"].setText("someone else")
    assert tab.has_pending_save()
    tab.flush_pending_save()
    assert not tab.has_pending_save()
    assert json.loads(exp.read_text())["parameters"]["author"] == "someone else"
    tab.close()


def test_discovery_does_not_write_table_into_another_experiment(app, tmp_path):
    from ui.discovery_tab import DiscoveryTab

    meta = {"core": {"technique": "ABS Temp Series"}, "data_files": {}, "parameters": {"author": "a"}}
    e1 = _write(tmp_path / "E1.json", meta)
    e2 = _write(tmp_path / "E2.json", meta)
    tab = DiscoveryTab(_discovery_parent(tmp_path))
    Session.load_experiment(e1)
    tab.refresh_target_label()
    tab._param_widgets["author"].setText("edited for E1")

    Session.load_experiment(e2)          # switched without a flush/refresh
    before = e2.read_bytes()
    tab.flush_pending_save()

    assert e2.read_bytes() == before
    tab.close()


def test_analysis_defaults_are_not_saved_on_open(monkeypatch, tmp_path):
    from ui import analysis_tab

    saves = []
    monkeypatch.setattr(Session, "save", classmethod(lambda cls: saves.append(1) or True))
    monkeypatch.setattr(analysis_tab, "get_processor", lambda tech, parent: object())
    Session.load_experiment(_write(tmp_path / "E.json", {"core": {"technique": "Absorption"}}))
    rebuilt = []
    fake = SimpleNamespace(
        parent_window=None,
        _settings_panel=SimpleNamespace(rebuild=lambda tech, saved: rebuilt.append(dict(saved))),
    )

    analysis_tab.AnalysisTab.rebuild_options_toolbar(fake, "Absorption")

    assert saves == []
    assert rebuilt and rebuilt[0]   # defaults were filled in memory


def test_k_analysis_load_does_not_save(app, monkeypatch):
    from modeling_engines.k_analysis import k_analysis_controller
    from modeling_engines.k_analysis.k_analysis_dashboard import KAnalysisDashboard

    saves = []
    monkeypatch.setattr(Session, "save", classmethod(lambda cls: saves.append(1) or True))
    monkeypatch.setattr(
        k_analysis_controller, "get_processor",
        lambda tech, parent: SimpleNamespace(_load_traces=lambda meta: []),
    )
    dash = KAnalysisDashboard()
    dash.set_active_data(None, None, {"analysis_settings": {"k_analysis_ranges": [[2.0, 2.2]]}})

    assert saves == []
    assert len(dash.regions) == 1
    dash.shutdown()
    dash.deleteLater()


# --------------------------------------------------------------------------
# Modeling dashboards: debounced save is flushed, not dropped
# --------------------------------------------------------------------------
def test_modeling_tab_flushes_dashboard_save_timer(app):
    from PyQt6.QtCore import QTimer
    from ui.modeling_tab import ModelingTab

    saved = []
    timer = QTimer()
    timer.setSingleShot(True)
    timer.start(60_000)
    fake = SimpleNamespace(_current_dashboard=SimpleNamespace(
        save_timer=timer, save_parameters_to_session=lambda: saved.append(1)))

    ModelingTab.flush_pending_save(fake)

    assert saved == [1] and not timer.isActive()


# --------------------------------------------------------------------------
# Sidebar: delete / rename of the active experiment
# --------------------------------------------------------------------------
def _sidebar_fake(parent_window):
    from ui.sidebar import SidebarWidget

    fake = SimpleNamespace(parent_window=parent_window, experimentChanged=_Signal(),
                           update_root=lambda: None)
    fake._flush_pending_saves = lambda: SidebarWidget._flush_pending_saves(fake)
    fake._wait_for_background_saves = SidebarWidget._wait_for_background_saves
    fake._name_is_valid = lambda name: True
    return fake


def test_deleting_active_experiment_clears_session(app, monkeypatch, tmp_path):
    from ui import sidebar as sidebar_mod
    from ui.sidebar import SidebarWidget

    exp = _write(tmp_path / "E.json", {"core": {}})
    Session.load_experiment(exp)
    discarded = []
    parent = SimpleNamespace(discovery_tab=SimpleNamespace(discard_pending_save=lambda: discarded.append(1)))
    fake = _sidebar_fake(parent)
    monkeypatch.setattr(sidebar_mod.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    item = SimpleNamespace(text=lambda: "E", data=lambda role: str(exp))

    SidebarWidget._delete_experiment(fake, item)

    assert not exp.exists()
    assert Session.get_path() is None
    assert discarded == [1] and fake.experimentChanged.calls == [()]
    assert Session.save() is False            # nothing left to recreate the file
    assert not exp.exists()


def test_renaming_sample_of_active_experiment_moves_session(app, monkeypatch, tmp_path):
    from ui import sidebar as sidebar_mod
    from ui.sidebar import SidebarWidget

    base = tmp_path
    exp = _write(base / "SpectraLink_Data" / "C" / "S" / "JSON" / "E.json", {"core": {}})
    Session.load_experiment(exp)
    flushed = []
    fake = _sidebar_fake(SimpleNamespace(base_dir=base, flush_pending_saves=lambda: flushed.append(1)))
    monkeypatch.setattr(sidebar_mod.QInputDialog, "getText", staticmethod(lambda *a, **k: ("S2", True)))
    parent_item = SimpleNamespace(text=lambda: "C")
    item = SimpleNamespace(text=lambda: "S", parent=lambda: parent_item)

    SidebarWidget._rename_item(fake, item, "sample")

    new_exp = base / "SpectraLink_Data" / "C" / "S2" / "JSON" / "E.json"
    assert Session.get_path() == new_exp
    assert flushed == [1] and fake.experimentChanged.calls == [()]
    Session.get_data()["x"] = 1
    assert Session.save()
    assert new_exp.exists()
    assert not (base / "SpectraLink_Data" / "C" / "S").exists()   # not recreated


# --------------------------------------------------------------------------
# Comparison basket: loading never writes; settings are per-trace overrides
# --------------------------------------------------------------------------
class _ParentWindow(QWidget):
    experimentDataChanged = pyqtSignal(str)
    experimentSettingsChanged = pyqtSignal(str)

    def __init__(self, base_dir):
        super().__init__()
        self.dark_mode = True
        self.base_dir = base_dir


class _RecordingProcessor:
    seen = []

    def generate_plot(self, figure, ax=None, path=None, **kwargs):
        _RecordingProcessor.seen.append(self.settings_override)
        ax.plot([0, 1], [0, 1])


def test_loading_basket_does_not_write_experiments(app, monkeypatch, tmp_path):
    from processors import factory
    from ui.comparison_tab import ComparisonTab

    data_root = tmp_path / "SpectraLink_Data"
    exp = _write(data_root / "C" / "S" / "JSON" / "E.json",
                 {"core": {"technique": "Absorption"}, "analysis_settings": {"smooth": False}})
    before = exp.read_bytes()
    basket = _write(data_root / "C" / "Comparison Plots" / "B.json", {
        "rows": 1, "cols": 1,
        "grid_data": {"0,0": [{"path": "C/S/JSON/E.json", "axis": 1,
                               "analysis_settings": {"smooth": True}}]},
        "settings": {},
    })
    monkeypatch.setattr(factory, "get_processor", lambda tech, parent: _RecordingProcessor())
    _RecordingProcessor.seen = []

    parent = _ParentWindow(tmp_path)
    tab = ComparisonTab(parent)
    tab.load_config_from_path(basket)

    assert exp.read_bytes() == before                         # never written
    assert _RecordingProcessor.seen[-1] == {"smooth": True}   # drawn with basket copy

    # Editing the experiment's own settings drops the basket copy.
    parent.experimentSettingsChanged.emit(str(exp))
    parent.experimentDataChanged.emit(str(exp))
    assert _RecordingProcessor.seen[-1] is None
    assert "analysis_settings" not in tab.grid_data[(0, 0)][0]
    tab.close()
    parent.close()


def test_settings_override_does_not_touch_session(tmp_path):
    from processors.base_processor import BaseProcessor

    Session.load_experiment(_write(tmp_path / "E.json", {"analysis_settings": {"a": 1}, "core": {}}))
    proc = BaseProcessor(SimpleNamespace(base_dir=tmp_path))
    proc.settings_override = {"a": 2}

    assert proc.get_settings(proc.get_json_data()) == {"a": 2}
    assert Session.get_data()["analysis_settings"] == {"a": 1}


# --------------------------------------------------------------------------
# Multi-scan references through the processor loader
# --------------------------------------------------------------------------
def test_processor_loads_scan_reference(tmp_path):
    from processors.base_processor import BaseProcessor
    from tests.test_multi_scan_import import _write_multiscan_file

    day = tmp_path / "2026-02-17"
    day.mkdir()
    _write_multiscan_file(day / "combined.xls")
    proc = BaseProcessor(SimpleNamespace(base_dir=tmp_path))

    wl, r = proc.load_raw_data("2026-02-17/combined.xls|scan2", priority=["R (V)"])

    assert wl.tolist() == [300, 302, 304]
    assert r.tolist() == [4, 5, 6]
    assert sorted(p.name for p in day.iterdir()) == ["combined.xls"]
