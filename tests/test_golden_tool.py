"""tools/golden.py: candidate golden outputs from real files, and their verification."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import golden  # noqa: E402


def test_input_files_collects_only_paths():
    data_files = {
        "none_files": ["C:/d/extra.xls"],
        "blank_file": {"path": "C:/d/blank.xls", "notes": "measured after lunch"},
        "sample_file": "C:/d/sample.xls",
        "voltage_scans": [{"file": "C:/d/100V.xls", "scan_type": "Voltage", "voltage": 100.0, "notes": ""},
                          {"file": "C:/d/multi.xls|scan2", "scan_type": "Voltage"}],
    }
    names = sorted(p.name for p in golden.input_files(data_files))
    assert names == ["100V.xls", "blank.xls", "extra.xls", "multi.xls", "sample.xls"]


def test_unsettled_techniques_are_refused():
    md = {"core": {"technique": "EA Voltage Series"}, "data_files": {}}
    with pytest.raises(golden.GoldenError, match="not settled"):
        golden.compute(md, Path("x.json"), Path("."))
    with pytest.raises(golden.GoldenError, match="no core.technique"):
        golden.technique_of({"core": {}})


@pytest.fixture
def fake_experiment(tmp_path, monkeypatch):
    blank = tmp_path / "blank.xls"
    sample = tmp_path / "sample.xls"
    blank.write_text("blank data", encoding="utf-8")
    sample.write_text("sample data", encoding="utf-8")
    exp = tmp_path / "Exp.json"
    exp.write_text(json.dumps({
        "core": {"technique": "Absorption"},
        "data_files": {"blank_file": {"path": str(blank)}, "sample_file": {"path": str(sample)}},
    }), encoding="utf-8")
    state = {"y": np.array([0.5, np.nan, 1.25e-7])}

    def fake_compute(metadata, json_path, base_dir):
        return [{"label": "S", "x": np.array([400.0, 401.0, 402.0]), "y": state["y"].copy()}]

    monkeypatch.setattr(golden, "compute", fake_compute)
    return exp, sample, state, tmp_path / "out"


def test_make_writes_exact_values_and_manifest(fake_experiment):
    exp, sample, _state, out = fake_experiment
    folder = golden.make(exp, out_root=out)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "candidate" and manifest["approved_by"] is None
    assert manifest["technique"] == "Absorption" and "log10" in manifest["formula"]
    assert {Path(i["path"]).name for i in manifest["inputs"]} == {"blank.xls", "sample.xls"}
    assert manifest["traces"][0]["nan_points"] == 1
    x, y = golden.read_trace(folder / "trace_0.csv")
    assert x.tolist() == [400.0, 401.0, 402.0]
    assert y[0] == 0.5 and np.isnan(y[1]) and y[2] == 1.25e-7       # repr round-trips exactly
    assert golden.verify(folder) == []


def test_verify_reports_changed_values_and_inputs(fake_experiment):
    exp, sample, state, out = fake_experiment
    folder = golden.make(exp, out_root=out)
    state["y"] = np.array([0.5 * (1 + 1e-9), np.nan, 1.25e-7])
    assert any("values differ" in p for p in golden.verify(folder))
    state["y"] = np.array([0.5, 0.1, 1.25e-7])
    assert any("NaN positions differ" in p for p in golden.verify(folder))
    state["y"] = np.array([0.5, np.nan, 1.25e-7])
    sample.write_text("sample data, edited", encoding="utf-8")
    assert golden.verify(folder) == [f"input changed: {sample}"]


def test_make_refuses_missing_inputs(fake_experiment):
    exp, sample, _state, out = fake_experiment
    sample.unlink()
    with pytest.raises(golden.GoldenError, match="not found"):
        golden.make(exp, out_root=out)


LOCAL_SETS = sorted(p.parent for p in golden.GOLDEN_DIR.glob("*/manifest.json"))


@pytest.mark.skipif(not LOCAL_SETS, reason="no golden sets on this machine (lab data is not in git)")
@pytest.mark.parametrize("folder", LOCAL_SETS, ids=lambda p: p.name)
def test_local_golden_sets_still_reproduce(folder):
    try:
        problems = golden.verify(folder)
    except FileNotFoundError as missing:
        pytest.skip(f"input not available here: {missing}")
    assert problems == []
