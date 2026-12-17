"""Tests of the 2.0 processing steps (Phase 3 step 3): phase, align, signals, display, pipeline."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.signal import savgol_filter

import processors.public.colton_math_functions as cmf
from spectralink.core import conventions as conv
from spectralink.core.dataset import Axis, Dataset
from spectralink.core.errors import ProcessingError, UnknownKeyError
from spectralink.processing import Pipeline, StepSpec, warnings_of
from spectralink.processing.steps import display, phase
from spectralink.processing.steps.align import align, interp_onto
from spectralink.processing.steps.signals import (
    absorbance,
    circular_dichroism,
    dissymmetry_factor,
    electroabsorption,
    lock_in_signal,
)

RNG = np.random.default_rng(20261217)


def _trace(y, x=None, err=None, unit="mOD", quantity="electroabsorption"):
    y = np.asarray(y, float)
    x = np.linspace(400.0, 400.0 + y.size - 1, y.size) if x is None else x
    return Dataset(Axis(x, "wavelength", "nm"), y, quantity, unit, y_err=err)


# -------------------------------------------------------------------- phase


def test_1x_phase_helpers_are_the_processing_ones():
    assert cmf.series_phase_angle is phase.series_phase_angle
    assert cmf.rotate_lock_in is phase.rotate_lock_in


@pytest.mark.parametrize("true_deg", [0.0, 12.0, -37.0, 60.0, 88.0, -88.0, 89.5])
def test_per_file_angle_reproduces_1x_phase_data(true_deg):
    s = np.sin(np.linspace(0, 6, 300)) + 0.3
    a = np.radians(true_deg)
    x = s * np.cos(a) + RNG.normal(0, 0.01, s.size)
    y = -s * np.sin(a) + RNG.normal(0, 0.01, s.size)
    x[7] = np.nan  # pandas ignores NaN in std; so must the 2.0 search
    old = cmf.phase_data(pd.DataFrame({"X (V)": x, "Y (V)": y}))
    new = phase.phase_one(x, y)
    assert new.angle_rad == old.attrs["phase_angle_rad"]
    np.testing.assert_array_equal(new.x, old["X (V) Phased"].to_numpy())
    np.testing.assert_array_equal(new.y, old["Y (V) Phased"].to_numpy())


def test_phase_one_with_a_given_angle_and_phase_together():
    x, y = np.array([1.0, 2.0, 3.0]), np.array([0.5, 1.0, 1.5])
    p = phase.phase_one(x, y, angle_rad=0.25)
    assert p.angle_rad == 0.25 and p.angle_deg == pytest.approx(math.degrees(0.25))
    with pytest.raises(ValueError):
        p.x[0] = 1.0
    both = phase.phase_together([x, 2 * x], [y, 2 * y])
    assert both[0].angle_rad == both[1].angle_rad == phase.series_phase_angle([x, 2 * x], [y, 2 * y])
    with pytest.raises(ProcessingError, match="no signal"):
        phase.phase_together([np.ones(3)], [np.ones(3)])


def test_phase_edge_warning():
    assert phase.phase_edge_warning({"a": 10.0, "b": None}) is None
    msg = phase.phase_edge_warning({"a": 10.0, "100 V": -85.2})
    assert "100 V: -85.2 deg" in msg and "a:" not in msg


# -------------------------------------------------------------------- align


def test_interp_onto_sorts_masks_and_refuses_no_overlap():
    out, warning = interp_onto([499.0, 500.0, 501.5, 503.0], [502.0, 501.0, 500.0], [3.0, 2.0, 1.0], "DC")
    np.testing.assert_array_equal(out[1:3], [1.0, 2.5])
    assert np.isnan(out[0]) and np.isnan(out[3])
    assert warning.startswith("2 of 4 points lie outside the DC scan (500-502 nm)")
    out, warning = interp_onto([500.0004], [500.0, 501.0], [1.0, 2.0])  # within the edge tolerance
    assert np.isfinite(out[0]) and warning is None
    with pytest.raises(ProcessingError, match="does not overlap"):
        interp_onto([600.0], [500.0, 501.0], [1.0, 2.0], "blank")
    with pytest.raises(ProcessingError, match="no finite points"):
        interp_onto([500.0], [np.nan], [1.0])


def test_align_carries_the_uncertainty_and_needs_nm():
    src = _trace([1.0, 2.0, 3.0], err=[0.1, 0.1, 0.1], unit="V", quantity="lock-in signal")
    target = Axis([400.5, 401.5, 410.0], "wavelength", "nm")
    out = align(src, target, "DC")
    np.testing.assert_array_equal(out.y[:2], [1.5, 2.5])
    np.testing.assert_array_equal(out.y_err[:2], [0.1, 0.1])
    assert np.isnan(out.y[2]) and "outside the DC scan" in warnings_of(out)[0]
    assert out.provenance.steps[-1].name == "align"
    with pytest.raises(ProcessingError, match="in nm"):
        align(src.to("eV"), target)


# ------------------------------------------------------------------ signals


def _signal(y, x=None, noise=1e-4, **meta):
    y = np.asarray(y, float)
    x = np.linspace(500.0, 500.0 + y.size - 1, y.size) if x is None else x
    q = noise * np.array([0.0, 1.0] * (y.size // 2) + [0.0] * (y.size % 2))
    return lock_in_signal(x, y, q if noise else None, meta=meta)


def test_lock_in_signal_noise_is_the_quadrature_noise():
    q = RNG.normal(0, 1e-5, 50)
    s = lock_in_signal(np.arange(50.0) + 500, np.ones(50), q, meta={"label": "a"})
    np.testing.assert_array_equal(s.y_err, np.full(50, conv.lock_in_noise(q)))
    assert s.y_unit == "V" and s.x.unit == "nm" and s.meta["label"] == "a"
    assert lock_in_signal([500.0, 501.0], [1.0, 1.0]).y_err is None
    few = lock_in_signal([500.0, 501.0], [1.0, 1.0], [0.0, 1.0])
    assert few.y_err is None and "Too few points" in warnings_of(few)[0]


def test_absorbance_matches_the_convention_and_its_sigma():
    sample = _signal([0.1, 0.5, -0.2, 0.4], label="s")
    blank = _signal([1.0, 1.0, 1.0, 1.0, 1.0], noise=2e-4)
    a = absorbance(sample, blank, "(test)")
    expected = conv.absorbance_from_ratio(sample.y / 1.0)
    np.testing.assert_array_equal(a.y, expected)
    assert np.isnan(a.y[2]) and a.y_unit == "OD" and a.meta["label"] == "s"
    np.testing.assert_array_equal(a.y_err, conv.absorbance_sigma(sample.y, blank.y[:4], sample.y_err, blank.y_err[:4]))
    assert "Absorbance undefined at 1 of 4 points" in " ".join(warnings_of(a))
    assert [st.name for st in a.provenance.steps] == ["align", "absorbance"]
    assert absorbance(_signal([0.5, 0.5], noise=0), blank).y_err is None


def test_electroabsorption_and_cd_match_the_conventions():
    ac = _signal([1e-3, -2e-3, 3e-3, 4e-3])
    dc = _signal([1.0, 0.0, 2.0, 2.0])
    ea = electroabsorption(ac, dc)
    t = np.array([1.0, np.nan, 2.0, 2.0])
    np.testing.assert_array_equal(ea.y, conv.electroabsorption(ac.y, t))
    np.testing.assert_array_equal(ea.y_err, conv.electroabsorption_sigma(ac.y, t, ac.y_err, dc.y_err))
    assert ea.y_unit == "mOD" and "DC signal is zero or infinite at 1 of 4" in warnings_of(ea)[0]

    cd = circular_dichroism(ac, dc)
    np.testing.assert_array_equal(cd.y, conv.circular_dichroism(ac.y, t))
    np.testing.assert_array_equal(cd.y_err, conv.circular_dichroism_sigma(ac.y, t, ac.y_err, dc.y_err))
    assert cd.y_unit == "mdeg" and np.isnan(cd.y_err[1])  # 1.x gave inf here

    setup = conv.MeasurementSetup(ea_sign=+1)
    np.testing.assert_array_equal(electroabsorption(ac, dc, setup).y, -ea.y)
    with pytest.raises(ProcessingError, match="one lock-in trace in V"):
        electroabsorption(ea, dc)


def test_dissymmetry_factor_matches_the_convention():
    ac = _signal([0.1, 0.2, 0.3, 0.4])
    trans = _signal([0.5, 0.25, 2.0, -0.1])
    blank = _signal([1.0, 1.0, 1.0, 1.0])
    cd = circular_dichroism(ac, trans)
    g = dissymmetry_factor(cd, trans, blank)
    a = conv.absorbance_from_ratio(trans.y / blank.y)
    np.testing.assert_array_equal(g.y, conv.dissymmetry_factor(cd.y, a))
    assert np.isnan(g.y[2]) and np.isnan(g.y[3])  # A < 0, and A undefined
    a_err = conv.absorbance_sigma(trans.y, blank.y, trans.y_err, blank.y_err)
    np.testing.assert_array_equal(g.y_err, conv.dissymmetry_factor_sigma(cd.y, cd.y_err, a, a_err))
    assert g.y_unit == "1" and "Absorbance undefined at 1 of 4" in " ".join(warnings_of(g))
    with pytest.raises(ProcessingError, match="CD trace in mdeg"):
        dissymmetry_factor(ac, trans, blank)


# ------------------------------------------------------------------ display


@pytest.mark.parametrize(("n", "window", "poly"), [(25, 7, 2), (40, 11, 3), (12, 11, 3)])
def test_savgol_sigma_is_exact_linear_propagation(n, window, poly):
    sigma = RNG.uniform(0.5, 2.0, n)
    matrix = savgol_filter(np.eye(n), window, poly, axis=0)  # column j = response to point j
    expected = np.sqrt((matrix**2) @ sigma**2)
    np.testing.assert_allclose(display.savgol_sigma(sigma, window, poly), expected, rtol=1e-12)


def test_smooth_matches_1x_and_skips_short_traces():
    y = RNG.normal(size=30)
    ds = _trace(y, err=np.full(30, 0.1))
    out = display.smooth(ds, window=7, poly=9)  # poly >= window becomes window - 1, as in 1.x
    np.testing.assert_array_equal(out.y, savgol_filter(y, 7, 6))
    assert out.provenance.steps[-1].options == {"window": 7, "poly": 6}
    short = display.smooth(_trace(y[:11]))
    np.testing.assert_array_equal(short.y, y[:11])
    assert "Not smoothed" in warnings_of(short)[0]


def test_crop_flip_normalise_scale_offset_to_energy():
    ds = _trace([1.0, -4.0, np.nan, 2.0, 3.0], err=[0.1] * 5)
    c = display.crop(ds, 401.0, 403.0)
    np.testing.assert_array_equal(c.x.values, [401.0, 402.0, 403.0])  # inclusive
    np.testing.assert_array_equal(display.crop(ds.to("eV"), 401.0, 403.0).y, c.y)
    assert "No points between" in warnings_of(display.crop(ds, 600, 700))[0]
    with pytest.raises(ProcessingError, match="above max"):
        display.crop(ds, 500, 400)
    np.testing.assert_array_equal(display.flip(ds).y[[0, 1]], [-1.0, 4.0])
    n = display.normalise(ds)
    np.testing.assert_array_equal(n.y[[0, 1]], [0.25, -1.0])
    np.testing.assert_array_equal(n.y_err, [0.025] * 5)
    assert n.y_unit == "1" and n.y_quantity == "normalised electroabsorption"
    assert "Not normalised" in warnings_of(display.normalise(_trace([0.0, 0.0])))[0]
    s = display.scale(ds, -2.0)
    np.testing.assert_array_equal(s.y[[0, 1]], [-2.0, 8.0])
    np.testing.assert_array_equal(s.y_err, [0.2] * 5)
    np.testing.assert_array_equal(display.offset(ds, 1.5).y[[0, 1]], [2.5, -2.5])
    e = display.to_energy(ds)
    assert e.x.unit == "eV" and e.x.values[0] == pytest.approx(1239.84193 / 400.0)
    with pytest.raises(ProcessingError, match="one trace"):
        display.flip(Dataset(ds.x, np.ones((2, 5)), "x", "mOD", series=Axis([1.0, 2.0], "voltage", "V")))


def test_display_pipeline_reproduces_1x_process_trace():
    from processors.ea_processor import EAProcessor

    wl = np.linspace(400.0, 700.0, 301)
    ea = np.sin(wl / 20.0) + RNG.normal(0, 0.05, wl.size)
    ea[50] = np.nan
    settings = {
        "smooth_data": True, "smooth_window": 9, "smooth_poly": 2,
        "min_wavelength": 450.0, "max_wavelength": 650.0, "flip_sign": True,
        "normalize_to_peak": True, "scaling_factor": 3.0, "offset_traces": True, "convert_to_ev": True,
    }
    x_old, y_old = EAProcessor(SimpleNamespace(base_dir="."))._process_trace(wl, ea, settings, 2)
    pipeline = Pipeline.of(
        ("smooth", {"window": 9, "poly": 2}), ("crop", {"min_nm": 450.0, "max_nm": 650.0}), "flip",
        "normalise", ("scale", {"factor": 3.0}), ("offset", {"amount": 2 * EAProcessor.OFFSET_STEP}),
        "to_energy",
    )
    out = pipeline.run(_trace(ea, x=wl))
    np.testing.assert_array_equal(out.x.values, x_old)
    np.testing.assert_array_equal(out.y, y_old)
    assert [s.name for s in out.provenance.steps] == [
        "smooth", "crop", "flip", "normalise", "scale", "offset", "to_unit",
    ]


# ----------------------------------------------------------------- pipeline


def test_pipeline_is_plain_data_and_checks_names_and_options():
    p = Pipeline.of("flip", ("scale", {"factor": 2.0}), StepSpec("normalize"))
    assert Pipeline.from_list(p.to_list()) == p
    assert p.to_list()[1] == {"name": "scale", "options": {"factor": 2.0}}
    out = p.run(_trace([1.0, 2.0]))
    np.testing.assert_array_equal(out.y, [-0.5, -1.0])
    with pytest.raises(UnknownKeyError, match="Unknown processing step 'blur'"):
        Pipeline.of("blur").run(_trace([1.0]))
    with pytest.raises(ProcessingError, match="Step 'scale'"):
        Pipeline.of(("scale", {"factr": 2})).run(_trace([1.0]))
