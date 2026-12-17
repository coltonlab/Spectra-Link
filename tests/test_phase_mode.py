"""Lock-in phase once per series, and the angle recorded (review item 5).

The default ("Per file") is unchanged; "Per series" uses one angle for all
voltage scans of an EA series, and every trace records the angle used.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from config.techniques import ANALYSIS_OPTION_META, TECHNIQUE_CONFIG
from processors.ea_processor import EAProcessor
from processors.public import colton_math_functions as cmf
from processors.public import read_colton_files as rcf

WL = np.arange(400.0, 601.0, 2.0)
SHAPE = np.gradient(np.exp(-((WL - 500.0) / 15.0) ** 2), WL) * 15.0  # derivative-like, changes sign


def _signal_xy(amplitude, phase_deg, noise, seed):
    """Lock-in X, Y of a signal at phase phi: X = s cos(phi), Y = s sin(phi), plus noise."""
    rng = np.random.default_rng(seed)
    s = amplitude * SHAPE
    phi = np.radians(phase_deg)
    return (s * np.cos(phi) + rng.normal(0, noise, s.size),
            s * np.sin(phi) + rng.normal(0, noise, s.size))


# --------------------------------------------------------------------------
# The series angle
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "x, y, expected_deg",
    [
        ([1.0, -1.0], [0.0, 0.0], 0.0),      # Sxx=2, Syy=0, Sxy=0: a = 1/2 atan2(0, 2) = 0
        ([0.0, 0.0], [1.0, -1.0], 90.0),     # Sxx=0, Syy=2: a = 1/2 atan2(0, -2) = 90 deg
        ([1.0, -1.0], [1.0, -1.0], -45.0),   # Sxx=Syy=Sxy=2: a = 1/2 atan2(-4, 0) = -45 deg
    ],
)
def test_series_angle_hand_values(x, y, expected_deg):
    a = cmf.series_phase_angle([np.array(x)], [np.array(y)])
    assert np.degrees(a) == pytest.approx(expected_deg, abs=1e-12)
    xp, yp = cmf.rotate_lock_in(x, y, a)
    np.testing.assert_allclose(yp, 0.0, atol=1e-12)


def test_single_scan_angle_matches_phase_data():
    x, y = _signal_xy(1e-5, 20.0, 1e-8, seed=1)
    df = cmf.phase_data(pd.DataFrame({"X (V)": x, "Y (V)": y}))
    a_search = np.degrees(df.attrs["phase_angle_rad"])
    a_closed = np.degrees(cmf.series_phase_angle([x], [y]))
    assert a_closed == pytest.approx(-20.0, abs=0.05)
    assert a_closed == pytest.approx(a_search, abs=0.02)


def test_per_file_offsets_do_not_bias_the_series_angle():
    x1, y1 = _signal_xy(1e-5, 10.0, 0.0, seed=2)
    x2, y2 = _signal_xy(2e-5, 10.0, 0.0, seed=3)
    a = cmf.series_phase_angle([x1 + 3e-6, x2 - 5e-6], [y1 - 4e-6, y2 + 1e-6])
    assert np.degrees(a) == pytest.approx(-10.0, abs=1e-9)


def test_series_angle_is_set_by_the_strong_scans():
    true = 6.0
    scans = [_signal_xy(amp, true, 5e-8, seed=10 + i) for i, amp in enumerate([2e-7, 5e-7, 2e-6, 1e-5])]
    own = [np.degrees(cmf.series_phase_angle([x], [y])) for x, y in scans]
    joint = np.degrees(cmf.series_phase_angle([x for x, _ in scans], [y for _, y in scans]))
    assert joint == pytest.approx(-true, abs=0.1)
    assert max(abs(a + true) for a in own) > 1.0  # the weak scans' own angles scatter


def test_no_signal_is_an_error():
    with pytest.raises(ValueError, match="no signal"):
        cmf.series_phase_angle([np.ones(5)], [np.ones(5)])


# --------------------------------------------------------------------------
# Files and the EA processor
# --------------------------------------------------------------------------
HEADER = "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)"


def _write_scan(path, x, y):
    rows = [f"{w:.3f}\t{a:.9e}\t{b:.9e}\t{np.hypot(a, b):.9e}" for w, a, b in zip(WL, x, y)]
    path.write_text("\n".join(["Comments:\t", HEADER, *rows, "****", "end", "Scan 1 of 1 completed"]) + "\n",
                    encoding="latin-1")


@pytest.fixture
def ea_series(tmp_path):
    """DC scan plus three voltage scans whose signal is at +30 deg; the weakest is noisy."""
    rcf._data_cache.clear()
    _write_scan(tmp_path / "dc.xls", np.full(WL.size, 0.05), np.zeros(WL.size))
    scans = []
    for i, (volts, amp, noise) in enumerate([(100, 3e-8, 2e-8), (200, 2e-6, 2e-8), (300, 6e-6, 2e-8)]):
        x, y = _signal_xy(amp, 30.0, noise, seed=40 + i)
        _write_scan(tmp_path / f"{volts}V.xls", x, y)
        scans.append({"file": f"{volts}V.xls", "voltage": volts})
    md = {"core": {"technique": "EA Voltage Series"},
          "data_files": {"transmission_file": "dc.xls", "voltage_scans": scans}}
    yield tmp_path, md
    rcf._data_cache.clear()


def _processor(base_dir):
    proc = EAProcessor(SimpleNamespace(base_dir=str(base_dir)))
    proc.last_warning = None
    return proc


def test_per_file_mode_is_unchanged_and_records_each_angle(ea_series):
    base, md = ea_series
    proc = _processor(base)
    traces = proc._load_traces(md, {})
    for t in traces:
        _, x_phased = proc.load_raw_data(f"{t['value']}V.xls")
        dc = proc.load_raw_data("dc.xls", priority=proc.DC_COLUMN_PRIORITY)[1]
        np.testing.assert_allclose(t["ea"], cmf.EA(x_phased, dc))   # as before
        assert t["phase_angle_deg"] == pytest.approx(
            rcf.recorded_phase_angle_deg(str(base / f"{t['value']}V.xls")))
    angles = [t["phase_angle_deg"] for t in traces]
    assert angles[2] == pytest.approx(-30.0, abs=0.1)
    assert abs(angles[0] + 30.0) > 1.0      # the noisy 100 V scan picks its own angle


def test_per_series_mode_uses_one_angle(ea_series):
    base, md = ea_series
    proc = _processor(base)
    traces = proc._load_traces(md, {"phase_mode": "Per series"})
    angles = {t["phase_angle_deg"] for t in traces}
    assert len(angles) == 1
    angle = angles.pop()
    assert angle == pytest.approx(-30.0, abs=0.1)
    weak = proc.load_lock_in_xy("100V.xls")
    x_phased = cmf.rotate_lock_in(weak["x"], weak["y"], np.radians(angle))[0]
    dc = proc.load_raw_data("dc.xls", priority=proc.DC_COLUMN_PRIORITY)[1]
    np.testing.assert_allclose(traces[0]["ea"], cmf.EA(x_phased, dc))


def test_unknown_phase_mode_is_an_error(ea_series):
    base, md = ea_series
    with pytest.raises(ValueError, match="Unknown phase mode"):
        _processor(base)._load_traces(md, {"phase_mode": "per-file"})


def test_angle_near_90_degrees_is_warned_about(tmp_path):
    rcf._data_cache.clear()
    _write_scan(tmp_path / "dc.xls", np.full(WL.size, 0.05), np.zeros(WL.size))
    x, y = _signal_xy(1e-5, -88.0, 1e-8, seed=7)   # true phased angle +88 deg
    _write_scan(tmp_path / "50V.xls", x, y)
    md = {"core": {"technique": "EA Voltage Series"},
          "data_files": {"transmission_file": "dc.xls", "voltage_scans": [{"file": "50V.xls", "voltage": 50}]}}
    proc = _processor(tmp_path)
    traces = proc._load_traces(md, {})
    # phase_data's search steps past its grid edge here and returns -92 deg,
    # the equivalent angle with the opposite sign: the hazard being warned about
    assert traces[0]["phase_angle_deg"] == pytest.approx(-92.0, abs=0.1)
    assert "Phase angle near ±90 deg (50 V: -92.0 deg)" in proc.last_warning
    # the series angle stays in (-90, 90]
    assert np.degrees(cmf.series_phase_angle([x], [y])) == pytest.approx(88.0, abs=0.1)
    rcf._data_cache.clear()


def test_missing_xy_columns_in_series_mode_is_an_error(tmp_path, monkeypatch):
    import processors.base_processor as bp

    (tmp_path / "r_only.xls").write_text("placeholder")
    monkeypatch.setattr(bp, "read_data_simple",
                        lambda path, lock_in="830": {"Digikrom Spectr.:0 (?)": WL, "R (V)": np.ones(WL.size)})
    with pytest.raises(ValueError, match=r"r_only\.xls has no X \(V\), Y \(V\) column"):
        _processor(tmp_path).load_lock_in_xy("r_only.xls")


def test_phase_mode_option_is_offered_for_ea_voltage_series():
    assert "phase_mode" in TECHNIQUE_CONFIG["EA Voltage Series"]["analysis_options"]
    meta = ANALYSIS_OPTION_META["phase_mode"]
    assert meta["type"] == "combo" and meta["default"] == "Per file"
    assert tuple(meta["options"]) == EAProcessor.PHASE_MODES
