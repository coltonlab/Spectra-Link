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
    md = {"core": {"technique": "Impedance Calibration"}, "data_files": {}}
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
    state = {"y": np.array([0.5, np.nan, 1.25e-7]), "sigma": None}

    def fake_compute(metadata, json_path, base_dir, variant=""):
        sigma = None if state["sigma"] is None else state["sigma"].copy()
        return [{"label": "S", "x": np.array([400.0, 401.0, 402.0]), "y": state["y"].copy(), "sigma": sigma}]

    monkeypatch.setattr(golden, "compute", fake_compute)
    return exp, sample, state, tmp_path / "out"


def test_make_writes_exact_values_and_manifest(fake_experiment):
    exp, sample, _state, out = fake_experiment
    [folder] = golden.make(exp, out_root=out)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "candidate" and manifest["approved_by"] is None
    assert manifest["variant"] == "" and manifest["settings"] == {}
    assert manifest["setup"]["ea_sign"] == -1 and manifest["setup"]["pem_retardation_waves"] == 0.383
    assert manifest["technique"] == "Absorption" and "log10" in manifest["formula"]
    assert {Path(i["path"]).name for i in manifest["inputs"]} == {"blank.xls", "sample.xls"}
    assert manifest["traces"][0]["nan_points"] == 1
    x, y = golden.read_trace(folder / "trace_0.csv")
    assert x.tolist() == [400.0, 401.0, 402.0]
    assert y[0] == 0.5 and np.isnan(y[1]) and y[2] == 1.25e-7       # repr round-trips exactly
    assert golden.verify(folder) == []


def test_verify_reports_changed_values_and_inputs(fake_experiment):
    exp, sample, state, out = fake_experiment
    [folder] = golden.make(exp, out_root=out)
    state["y"] = np.array([0.5 * (1 + 1e-9), np.nan, 1.25e-7])
    assert any("values differ" in p for p in golden.verify(folder))
    state["y"] = np.array([0.5, 0.1, 1.25e-7])
    assert any("NaN positions differ" in p for p in golden.verify(folder))
    state["y"] = np.array([0.5, np.nan, 1.25e-7])
    sample.write_text("sample data, edited", encoding="utf-8")
    assert golden.verify(folder) == [f"input changed: {sample}"]


def test_uncertainties_are_stored_and_verified(fake_experiment):
    exp, _sample, state, out = fake_experiment
    state["sigma"] = np.array([0.01, np.nan, 3e-9])
    [folder] = golden.make(exp, out_root=out)
    data = golden.read_columns(folder / "trace_0.csv")
    assert data.shape == (3, 3) and data[2, 2] == 3e-9
    assert golden.verify(folder) == []
    state["sigma"] = np.array([0.02, np.nan, 3e-9])
    assert any("uncertainties differ" in p for p in golden.verify(folder))
    state["sigma"] = None
    assert any("uncertainty missing" in p for p in golden.verify(folder))


def test_cd_experiments_give_a_gcd_set_only_with_a_blank(fake_experiment, tmp_path):
    exp, sample, _state, out = fake_experiment
    md = json.loads(exp.read_text(encoding="utf-8"))
    md["core"]["technique"] = "Circular Dichroism (CD)"
    exp.write_text(json.dumps(md), encoding="utf-8")
    names = sorted(f.name for f in golden.make(exp, out_root=out))
    assert names == ["Circular Dichroism (CD) - Exp", "Circular Dichroism (CD) gCD - Exp"]
    del md["data_files"]["blank_file"]
    exp.write_text(json.dumps(md), encoding="utf-8")
    assert [f.name for f in golden.make(exp, out_root=tmp_path / "out2")] == ["Circular Dichroism (CD) - Exp"]


def test_compute_runs_processors_with_and_without_json_path(tmp_path):
    """Real processors on synthetic files: EA (no json_path argument) and Absorption."""
    from processors.public import read_colton_files as rcf

    wl = np.arange(400.0, 451.0, 1.0)
    rng = np.random.default_rng(0)

    def write(name, x, y):
        rows = [f"{w:.3f}\t{a:.9e}\t{b:.9e}\t{np.hypot(a, b):.9e}" for w, a, b in zip(wl, x, y)]
        (tmp_path / name).write_text("\n".join(["Comments:\t", "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)",
                                                *rows, "****", "end", "Scan 1 of 1 completed"]) + "\n",
                                     encoding="latin-1")

    rcf._data_cache.clear()
    write("dc.xls", 0.05 + rng.normal(0, 1e-5, wl.size), rng.normal(0, 1e-5, wl.size))
    write("ac.xls", 1e-5 * np.sin(wl / 7) + rng.normal(0, 1e-8, wl.size), rng.normal(0, 1e-8, wl.size))
    md = {"core": {"technique": "EA Voltage Series"},
          "data_files": {"transmission_file": "dc.xls", "voltage_scans": [{"file": "ac.xls", "voltage": 50}]}}
    [trace] = golden.compute(md, tmp_path / "x.json", tmp_path)
    assert trace["y"].shape == wl.shape and trace["sigma"].shape == wl.shape
    md = {"core": {"technique": "Absorption"},
          "data_files": {"sample_file": "ac.xls", "blank_file": "dc.xls"}}
    assert golden.compute(md, tmp_path / "x.json", tmp_path)[0]["sigma"] is not None
    rcf._data_cache.clear()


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
