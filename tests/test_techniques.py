"""2.0 techniques against 1.x (Phase 3 step 4).

Synthetic experiments for every technique (including CD, gCD, CD Series,
Oscope files, Phase Mode "Per series" and two-lock-in files, for which there
is no local lab data) are processed by the 1.x processors and the 2.0
techniques; values, uncertainties, labels, series values and phase angles
must agree. The local golden sets are checked with the 2.0 engine too.
"""

from __future__ import annotations

import inspect
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import processors.public.read_colton_files as rcf
import spectralink.io as sio
from processors.factory import get_processor
from spectralink.core.errors import ProcessingError, ReaderError, UnknownKeyError
from spectralink.techniques import ExperimentInput, get_technique, v1_names

logging.getLogger("SpectraLink").setLevel(logging.CRITICAL)

REPO = Path(__file__).resolve().parents[1]
ONE = "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)"
TWO = "Digikrom Spectr.:0 (?)\tX810 (V)\tY810 (V)\tR810 (V)\tX830 (V)\tY830 (V)\tR830 (V)"
OSC = "O-scope 2024B:0 (?)\t" + ONE
FOOTER = "****\r\n1:12:01.100 PM 2/17/2026\r\nScan 1 of 1 completed\r\n"
RNG = np.random.default_rng(1217)


def _rows_text(rows) -> str:
    return "".join("\t".join(f"{v:.9E}" for v in r) + "\r\n" for r in rows)


def _lock_in(wl, signal, angle_deg, noise=2e-6, r_level=None):
    """X, Y, R of a lock-in whose reference is off by angle_deg (a DC scan: signal None, level r_level)."""
    if signal is None:
        signal = np.full(wl.size, r_level) * (1 + 0.05 * np.sin(wl / 20))
    a = np.radians(angle_deg)
    x = signal * np.cos(a) + RNG.normal(0, noise, wl.size)
    y = -signal * np.sin(a) + RNG.normal(0, noise, wl.size)
    r = np.hypot(x, y) if r_level is None else r_level + RNG.normal(0, noise, wl.size)
    return x, y, r


def _scan(path: Path, wl, signal, angle_deg=5.0, r_level=None) -> str:
    x, y, r = _lock_in(wl, signal, angle_deg, r_level=r_level)
    path.write_bytes((ONE + "\r\n" + _rows_text(zip(wl, x, y, r, strict=True)) + FOOTER).encode("latin-1"))
    return path.name


def _two_lock_in_scan(path: Path, wl, signal) -> str:
    x1, y1, r1 = _lock_in(wl, signal, 3.0)
    x2, y2, r2 = _lock_in(wl, -2 * signal, 40.0)
    rows = zip(wl, x1, y1, r1, x2, y2, r2, strict=True)
    path.write_bytes((TWO + "\r\n" + _rows_text(rows) + FOOTER).encode("latin-1"))
    return path.name


def _oscope(path: Path, wl, volts) -> str:
    rows = []
    for v in volts:
        x, y, r = _lock_in(wl, 1e-4 * (v / 100) * np.sin(wl / 15), 12.0)
        rows += [(v, *row) for row in zip(wl, x, y, r, strict=True)]
    path.write_bytes((OSC + "\r\n" + _rows_text(rows) + FOOTER).encode("latin-1"))
    return path.name


WL = np.arange(500.0, 560.0, 1.0)
WIDE = np.arange(495.0, 566.0, 1.0)


@pytest.fixture
def lab(tmp_path):
    """Synthetic scans in tmp_path/data, and a place for the experiment JSON."""
    data = tmp_path / "data"
    data.mkdir()
    rcf._data_cache.clear()
    rcf._phase_angles.clear()
    sio.DEFAULT_CACHE.clear()
    files = {
        "blank": _scan(data / "blank.xls", WIDE, None, r_level=2.0),
        "sample": _scan(data / "sample.xls", WL, None, r_level=0.5),
        "s16": _scan(data / "s16.xls", WL, None, r_level=0.4),
        "s300": _scan(data / "s300.xls", WL[5:], None, r_level=0.7),
        "trans": _scan(data / "trans.xls", WIDE, None, r_level=1.5),
        "v100": _scan(data / "v100.xls", WL, 2e-5 * np.sin(WL / 10), 8.0),
        "v200": _scan(data / "v200.xls", WL, 4e-5 * np.sin(WL / 10), 9.5),
        "v300_edge": _scan(data / "v300.xls", WL, 6e-5 * np.sin(WL / 10), 88.0),
        "two": _two_lock_in_scan(data / "two.xls", WL, 3e-5 * np.sin(WL / 12)),
        "osc": _oscope(data / "oscope.txt", WL, (0.0, 100.0, 200.0)),
        "ac16": _scan(data / "ac16.xls", WL, 3e-5 * np.cos(WL / 9), 4.0),
        "dc16": _scan(data / "dc16.xls", WIDE, None, r_level=1.2),
        "volt300": _scan(data / "volt300.xls", WL, 2e-5 * np.cos(WL / 9), -6.0),
        "trans300": _scan(data / "trans300.xls", WIDE, None, r_level=1.1),
        "cd": _scan(data / "cd.xls", WL, 1e-3 * np.sin(WL / 8), 15.0),
        "cdT": _scan(data / "cdtrans.xls", WIDE, None, r_level=0.8),
        "cd2": _scan(data / "cd2.xls", WL, 2e-3 * np.sin(WL / 8), 20.0),
        "cdT2": _scan(data / "cdtrans2.xls", WIDE, None, r_level=0.6),
    }
    yield SimpleNamespace(data=data, files=files, json_path=tmp_path / "Sample A" / "JSON" / "exp.json")
    rcf._data_cache.clear()
    sio.DEFAULT_CACHE.clear()


def _run_both(lab, technique: str, data_files: dict, settings: dict | None = None):
    settings = dict(settings or {})
    metadata = {"core": {"technique": technique}, "data_files": data_files, "analysis_settings": settings}
    proc = get_processor(technique, SimpleNamespace(base_dir=str(lab.data)))
    kwargs = {"settings": dict(settings)}
    if "json_path" in inspect.signature(proc._load_traces).parameters:
        kwargs["json_path"] = str(lab.json_path)
    old = proc._load_traces(metadata, **kwargs)
    tech = get_technique(technique)(ExperimentInput(metadata, lab.data, lab.json_path), settings=settings)
    return proc, old, tech, tech.traces()


def _close(new, old, what):
    new, old = np.asarray(new, float), np.asarray(old, float)
    assert new.shape == old.shape, what
    assert np.array_equal(np.isnan(new), np.isnan(old)), f"{what}: NaN positions differ"
    ok = ~np.isnan(old)
    np.testing.assert_allclose(new[ok], old[ok], rtol=1e-12, atol=0, err_msg=what)


def _agree(old, result, y_key):
    assert len(result.traces) == len(old) > 0
    for o, n in zip(old, result.traces, strict=True):
        name = o["label"]
        assert n.meta["label"] == o["label"]
        _close(n.x.values, o["wavelengths"], f"{name} wavelengths")
        _close(n.y, o[y_key], f"{name} {y_key}")
        sigma = o.get(f"{y_key}_sigma")
        if sigma is not None:
            _close(n.y_err, sigma, f"{name} sigma")
        if "value" in o:
            assert n.meta["value"] == o["value"]
        if o.get("phase_angle_deg") is not None:
            assert n.meta["phase_angle_deg"] == pytest.approx(o["phase_angle_deg"], abs=1e-9)


DISPLAY = {
    "smooth_data": True, "smooth_window": 11, "smooth_poly": 3, "min_wavelength": 505.0,
    "max_wavelength": 550.0, "flip_sign": True, "normalize_to_peak": True, "scaling_factor": 2.0,
    "offset_traces": True, "convert_to_ev": True,
}


def _display_agrees(proc, old, tech, result, y_key):
    for i, (o, n) in enumerate(zip(old, result.traces, strict=True)):
        x_old, y_old = proc._process_trace(o["wavelengths"], o[y_key], DISPLAY, i)
        shown = tech.display_pipeline(i, DISPLAY).run(n)
        _close(shown.x.values, x_old, f"{o['label']} display x")
        _close(shown.y, y_old, f"{o['label']} display y")


# ------------------------------------------------------------------ registry


def test_registry_ids_v1_names_and_stubs(lab):
    assert v1_names() == {
        "ABS Temp Series": "abs_temp_series", "Absorption": "absorption", "CD Series": "cd_series",
        "Circular Dichroism (CD)": "circular_dichroism", "EA Temp Series": "ea_temp_series",
        "EA Voltage Series": "ea_voltage_series", "Impedance Calibration": "impedance_calibration",
        "Photoluminescence (PL)": "photoluminescence",
    }
    assert get_technique("  ea voltage SERIES ").id == "ea_voltage_series"
    assert get_technique("absorption").name == "Absorption"
    with pytest.raises(UnknownKeyError, match="Unknown technique 'Raman'; registered: abs_temp_series"):
        get_technique("Raman")
    with pytest.raises(UnknownKeyError, match="no technique set"):
        get_technique("")
    exp = ExperimentInput({"data_files": {}}, lab.data)
    with pytest.raises(ProcessingError, match="not supported yet"):
        get_technique("Photoluminescence (PL)")(exp).traces()
    with pytest.raises(ProcessingError, match="on hold"):
        get_technique("Impedance Calibration")(exp).traces()


# ----------------------------------------------------------------- 1.x == 2.0


def test_absorption(lab):
    f = lab.files
    proc, old, tech, new = _run_both(lab, "Absorption", {"sample_file": f["sample"], "blank_file": f["blank"]})
    _agree(old, new, "absorbance")
    assert new.traces[0].meta["label"] == "Sample A" and new.traces[0].y_unit == "OD"
    _display_agrees(proc, old, tech, new, "absorbance")


def test_abs_temp_series(lab):
    f = lab.files
    scans = [{"file": f["s16"], "temperature": 16}, {"file": f["s300"], "temperature": 300}]
    proc, old, tech, new = _run_both(
        lab, "ABS Temp Series", {"temperature_scans": scans, "blank_file": f["blank"]}, {"legend_label": "A"}
    )
    _agree(old, new, "absorbance")
    assert [t.meta["label"] for t in new.traces] == ["A (16 K)", "A (300 K)"]
    _display_agrees(proc, old, tech, new, "absorbance")


@pytest.mark.parametrize("settings", [{}, {"phase_mode": "Per series", "legend_label": "EA"}])
def test_ea_voltage_series(lab, settings):
    f = lab.files
    scans = [
        {"file": f["v100"], "voltage": 100},
        {"file": f["v200"], "voltage": 200},
        {"file": f["v300_edge"], "voltage": 300},
        {"file": f["osc"], "scan_type": "Voltage Series"},
    ]
    proc, old, tech, new = _run_both(
        lab, "EA Voltage Series", {"transmission_file": f["trans"], "voltage_scans": scans}, settings
    )
    _agree(old, new, "ea")
    assert len(new.traces) == 6  # three files and three Oscope voltages
    assert [t.meta["value"] for t in new.traces[3:]] == [0.0, 100.0, 200.0]
    edge = [w for w in new.warnings if "Phase angle near" in w]
    if settings:
        assert not edge  # one angle for the series
        angles = {t.meta["phase_angle_deg"] for t in new.traces[:3]}
        assert len(angles) == 1
    else:
        assert edge and "300 V: -91.8 deg" in edge[0] and "Phase angle near" in proc.last_warning
    _display_agrees(proc, old, tech, new, "ea")


def test_ea_voltage_series_two_lock_ins(lab):
    f = lab.files
    files = {"transmission_file": f["trans"], "voltage_scans": [{"file": f["two"], "voltage": 50}]}
    for choice in ("830", "810"):
        _, old, _, new = _run_both(lab, "EA Voltage Series", files, {"dual_lock_in": choice})
        _agree(old, new, "ea")
    with pytest.raises(ReaderError, match="Unknown lock_in '820'"):
        _tech(lab, "EA Voltage Series", files, {"dual_lock_in": "820"})


def test_ea_temp_series_with_guessed_types_and_overlay(lab):
    f = lab.files
    scans = [
        {"file": f["ac16"], "temperature": 16, "type": "Voltage"},
        {"file": f["dc16"], "temperature": 16, "type": "Transmission"},
        {"file": f["volt300"], "temperature": 300},
        {"file": f["trans300"], "temperature": 300},
        {"file": f["v100"], "temperature": 77, "type": "Voltage"},  # no Transmission at 77 K
    ]
    settings = {"overlay_absorption": True, "legend_label": "T"}
    proc, old, tech, new = _run_both(
        lab, "EA Temp Series", {"temperature_scans": scans, "blank_file": f["blank"]}, settings
    )
    _agree(old, new, "ea")
    assert [t.meta["label"] for t in new.traces] == ["T (16.0 K)", "T (300.0 K)"]
    assert any("77.0 K left out" in w for w in new.warnings)
    assert sum("guessed from its name" in w for w in new.warnings) == 2
    for o, n in zip(old, new.traces, strict=True):
        _close(n.meta["absorption"].y, o["absorption"][1], "overlay absorbance")
    _display_agrees(proc, old, tech, new, "ea")


@pytest.mark.parametrize("gcd", [False, True])
def test_circular_dichroism(lab, gcd):
    f = lab.files
    files = {"trans_file": f["cdT"], "cd_file": f["cd"], "blank_file": f["blank"]}
    proc, old, tech, new = _run_both(lab, "Circular Dichroism (CD)", files, {"show_gcd": gcd})
    _agree(old, new, "cd")
    assert new.traces[0].y_unit == ("1" if gcd else "mdeg")
    assert new.traces[0].y_err is not None
    _display_agrees(proc, old, tech, new, "cd")


@pytest.mark.parametrize("gcd", [False, True])
def test_cd_series(lab, gcd):
    f = lab.files
    scans = [
        {"file": f["cdT"], "temperature": 10, "scan_type": "Trans"},
        {"file": f["cd"], "temperature": 10, "scan_type": "CD"},
        {"file": f["cdT2"], "temperature": 80, "scan_type": "Trans"},
        {"file": f["cd2"], "temperature": 80, "scan_type": "CD"},
    ]
    proc, old, tech, new = _run_both(
        lab, "CD Series", {"temperature_scans": scans, "blank_file": f["blank"]}, {"show_gcd": gcd}
    )
    _agree(old, new, "cd")
    assert [t.meta["label"] for t in new.traces] == ["10 K", "80 K"]
    assert all(t.y_err is not None for t in new.traces)  # 1.x gave CD Series no uncertainty
    _display_agrees(proc, old, tech, new, "cd")


# --------------------------------------------------------------------- errors


def _tech(lab, technique, data_files, settings=None):
    meta = {"core": {"technique": technique}, "data_files": data_files, "analysis_settings": settings or {}}
    return get_technique(technique)(ExperimentInput(meta, lab.data, lab.json_path))


def test_missing_inputs_are_errors(lab):
    f = lab.files
    with pytest.raises(ProcessingError, match="needs a sample file"):
        _tech(lab, "Absorption", {"blank_file": f["blank"]}).traces()
    with pytest.raises(ProcessingError, match="needs a blank"):
        _tech(lab, "Absorption", {"sample_file": f["sample"]}).traces()
    with pytest.raises(ReaderError, match="File not found"):
        _tech(lab, "Absorption", {"sample_file": "gone.xls", "blank_file": f["blank"]}).traces()
    with pytest.raises(ProcessingError, match="needs a transmission"):
        _tech(lab, "EA Voltage Series", {"voltage_scans": [{"file": f["v100"]}]}).traces()
    with pytest.raises(ProcessingError, match="Unknown phase mode"):
        _tech(
            lab, "EA Voltage Series", {"transmission_file": f["trans"], "sample_file": f["v100"]},
            {"phase_mode": "Sometimes"},
        ).traces()
    with pytest.raises(ProcessingError, match="gCD needs a blank"):
        _tech(lab, "Circular Dichroism (CD)", {"trans_file": f["cdT"], "cd_file": f["cd"]}, {"show_gcd": True}).traces()
    with pytest.raises(ProcessingError, match="not a number"):
        _tech(lab, "CD Series", {"temperature_scans": [{"file": f["cd"], "temperature": "warm"}]}).traces()


def test_results_record_where_they_came_from(lab):
    f = lab.files
    trace = _tech(lab, "Absorption", {"sample_file": f["sample"], "blank_file": f["blank"]}).traces().traces[0]
    prov = trace.provenance.to_dict()
    assert [Path(i["path"]).name for i in prov["inputs"]] == ["sample.xls", "blank.xls"]
    assert [s["name"] for s in prov["steps"]] == ["read", "read", "align", "absorbance"]


# --------------------------------------------------------------- golden sets


def _golden():
    sys.path.insert(0, str(REPO / "tools"))
    import golden

    return golden


def test_v2_reproduces_the_local_golden_sets():
    golden = _golden()
    folders = sorted(p.parent for p in golden.GOLDEN_DIR.glob("*/manifest.json"))
    if not folders:
        pytest.skip("no local golden sets (golden_candidates/ is not in git)")
    for folder in folders:
        assert golden.verify(folder, engine="2.0") == [], folder.name
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        metadata = json.loads(Path(manifest["experiment_json"]).read_text(encoding="utf-8"))
        traces = golden.compute_v2(
            metadata, Path(manifest["experiment_json"]), Path(manifest["base_dir"]), manifest["variant"]
        )
        assert [t["label"] for t in traces] == [t["label"] for t in manifest["traces"]], folder.name
