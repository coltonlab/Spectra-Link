"""Reader edge cases (review item 6).

1. Scans combined on a common wavelength axis (AC with DC, sample with blank)
   are interpolated only where they overlap: outside, the result is a gap with
   a warning, not the end value repeated; with no overlap at all, an error.
2. Files recorded with two lock-ins are read with an explicit, validated
   lock-in choice instead of a hard-coded SR830 toggle.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from processors.abs_processor import ABSProcessor
from processors.base_processor import BaseProcessor
from processors.ea_processor import EAProcessor
from processors.public import read_colton_files as rcf


def _bare(cls=BaseProcessor):
    proc = cls.__new__(cls)
    proc.last_warning = None
    return proc


# --------------------------------------------------------------------------
# 1. Interpolation only inside the overlap
# --------------------------------------------------------------------------
def test_interp_inside_range_matches_linear_interpolation():
    proc = _bare()
    out = proc.interp_scan([450.0, 475.0], [400.0, 500.0, 600.0], [1.0, 2.0, 4.0], "DC")
    np.testing.assert_allclose(out, [1.5, 1.75])
    assert proc.last_warning is None


def test_interp_outside_range_is_a_gap_with_a_warning():
    proc = _bare()
    target = np.array([350.0, 400.0, 500.0, 600.0, 650.0])
    out = proc.interp_scan(target, [400.0, 500.0, 600.0], [1.0, 2.0, 4.0], "DC (transmission)", "(EA, 100 V)")
    np.testing.assert_array_equal(np.isnan(out), [True, False, False, False, True])
    np.testing.assert_allclose(out[1:4], [1.0, 2.0, 4.0])
    assert "2 of 5 points lie outside the DC (transmission) scan (400-600 nm)" in proc.last_warning
    assert "(EA, 100 V)" in proc.last_warning


def test_interp_end_point_within_tolerance_keeps_its_value():
    proc = _bare()
    out = proc.interp_scan([599.9996, 600.0004, 600.002], [400.0, 600.0], [1.0, 3.0], "blank")
    np.testing.assert_allclose(out[:2], [3.0 - 2.0 * 0.0004 / 200.0, 3.0])
    assert np.isnan(out[2])


def test_interp_sorts_a_decreasing_scan():
    proc = _bare()
    out = proc.interp_scan([450.0, 550.0], [600.0, 500.0, 400.0], [4.0, 2.0, 1.0], "DC")
    np.testing.assert_allclose(out, [1.5, 3.0])


def test_interp_drops_non_finite_source_points():
    proc = _bare()
    out = proc.interp_scan([450.0], [400.0, 450.0, 500.0], [1.0, np.nan, 3.0], "DC")
    np.testing.assert_allclose(out, [2.0])


def test_interp_without_overlap_raises():
    proc = _bare()
    with pytest.raises(ValueError, match=r"blank \(I0\) scan \(700-800 nm\) does not overlap"):
        proc.interp_scan([400.0, 500.0], [700.0, 800.0], [1.0, 1.0], "blank (I0)")


def test_absorbance_outside_the_blank_range_is_a_gap():
    proc = _bare(ABSProcessor)
    wl_s = np.array([400.0, 500.0, 600.0, 700.0])
    int_s = np.array([0.1, 0.1, 0.1, 0.1])
    a = proc._calculate_absorbance(wl_s, int_s, np.array([450.0, 650.0]), np.array([1.0, 1.0]))
    np.testing.assert_array_equal(np.isnan(a), [True, False, False, True])
    np.testing.assert_allclose(a[1:3], [1.0, 1.0])  # -log10(0.1 / 1)
    assert "outside the blank (I0) scan" in proc.last_warning


def test_ea_with_a_short_dc_scan_has_gaps_not_held_values(monkeypatch):
    proc = _bare(EAProcessor)
    wl_ac = np.array([400.0, 500.0, 600.0])
    files = {
        "dc.xls": (np.array([450.0, 650.0]), np.array([2.0, 2.0])),
        "ac.xls": (wl_ac, np.array([1e-3, 1e-3, 1e-3])),
    }
    monkeypatch.setattr(proc, "load_raw_data", lambda path, priority=None: files[path])
    traces = proc._load_traces(
        {"core": {"technique": "EA Voltage Series"},
         "data_files": {"transmission_file": "dc.xls",
                        "voltage_scans": [{"file": "ac.xls", "voltage": 100}]}},
        {},
    )
    ea = traces[0]["ea"]
    assert np.isnan(ea[0]) and np.all(np.isfinite(ea[1:]))
    assert "1 of 3 points lie outside the DC (transmission) scan" in proc.last_warning


# --------------------------------------------------------------------------
# 2. Two lock-ins: explicit choice
# --------------------------------------------------------------------------
HEADER = "Digikrom Spectr.:0 (?)\tX810 (V)\tY810 (V)\tR810 (V)\tX830 (V)\tY830 (V)\tR830 (V)"


@pytest.fixture
def two_lock_in_file(tmp_path):
    rows = [
        f"{wl:.3f}\t{0.1 * i:.6f}\t0.000000\t{0.1 * i + 0.05:.6f}\t{2.0 + i:.6f}\t0.000000\t{3.0 + i:.6f}"
        for i, wl in enumerate([500.0, 501.0, 502.0, 503.0])
    ]
    text = "\n".join(["Scan\ttest", "Notes\tnone", HEADER, *rows, "end", "end", "end"]) + "\n"
    path = tmp_path / "two lock-ins.xls"
    path.write_text(text, encoding="latin-1")
    rcf._data_cache.clear()
    yield path
    rcf._data_cache.clear()


def test_two_lock_in_file_defaults_to_the_sr830(two_lock_in_file):
    data = rcf.read_data_simple(str(two_lock_in_file))
    np.testing.assert_allclose(data["R (V)"], [3.0, 4.0, 5.0, 6.0])


def test_two_lock_in_file_can_be_read_with_the_sr810(two_lock_in_file):
    d830 = rcf.read_data_simple(str(two_lock_in_file), lock_in="830")
    d810 = rcf.read_data_simple(str(two_lock_in_file), lock_in="SR810")
    np.testing.assert_allclose(d810["R (V)"], [0.05, 0.15, 0.25, 0.35])
    np.testing.assert_allclose(d830["R (V)"], [3.0, 4.0, 5.0, 6.0])  # cache keyed by lock-in


@pytest.mark.parametrize("bad", ["820", "", "SR8300", None])
def test_unknown_lock_in_is_an_error(bad):
    with pytest.raises(ValueError, match="Unknown lock-in"):
        rcf.check_dual_lock_in(bad)


def test_processor_reads_the_lock_in_named_in_the_settings(two_lock_in_file):
    proc = ABSProcessor.__new__(ABSProcessor)
    proc.parent_window = SimpleNamespace(base_dir=two_lock_in_file.parent)
    assert proc.dual_lock_in == "830"
    proc.use_reader_settings({"dual_lock_in": "810"})
    _, r = proc.load_raw_data(two_lock_in_file.name, priority=["R (V)"])
    np.testing.assert_allclose(r, [0.05, 0.15, 0.25, 0.35])
    with pytest.raises(ValueError, match="Unknown lock-in"):
        proc.use_reader_settings({"dual_lock_in": "SR850"})
