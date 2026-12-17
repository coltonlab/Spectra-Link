"""The physics equations at the top of processors/public/colton_math_functions.py.

Hand-calculated values for each equation with the interim setup adopted on
2026-12-17 (docs/PHYSICS_DECISIONS_2026-12-15.md): lock-in RMS (c_ac = √2),
DC as lock-in R of chopped light (c_dc = π/√2), PEM at 0.383 waves, signs as
the plots had them before (s_EA = -1, s_CD = +1), no gCD threshold.
"""
import math
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

import processors.public.colton_math_functions as cmf
from processors.abs_processor import ABSProcessor
from processors.abs_temp_processor import ABSTempProcessor
from processors.ea_processor import EAProcessor
from utils.constants import ELLIPTICITY_MDEG_PER_OD

PARENT = SimpleNamespace(base_dir=".")


def test_ellipticity_constant():
    # 1000 · (180/π) · (ln10/4) = 1000 · 57.2957795 · 0.5756463 = 32982.102
    assert ELLIPTICITY_MDEG_PER_OD == pytest.approx(32982.102, abs=1e-3)


def test_interim_setup_values():
    s = cmf.DEFAULT_SETUP
    assert s.ac_factor == pytest.approx(1.41421356)
    assert s.dc_factor == pytest.approx(2.22144147)
    assert s.pem_retardation_waves == 0.383
    assert s.pem_retardation_rad == pytest.approx(2.40646, abs=1e-5)
    assert (s.ea_sign, s.cd_sign, s.gcd_min_absorbance) == (-1, 1, 0.0)


@pytest.mark.parametrize("bad", [
    {"ea_sign": 0}, {"cd_sign": 2}, {"dc_factor": -1.0}, {"ac_factor": float("nan")},
    {"pem_retardation_waves": 0.0}, {"gcd_min_absorbance": -0.1},
])
def test_setup_rejects_impossible_values(bad):
    with pytest.raises(ValueError, match="MeasurementSetup"):
        cmf.MeasurementSetup(**bad)


# ---------------------------------------------------------------- absorbance
def test_absorbance_hand_values_and_gaps():
    a = cmf.absorbance_from_ratio([0.1, 0.5, 1.0, 0.0, -0.5, np.nan])
    np.testing.assert_allclose(a[:3], [1.0, 0.30102999566, 0.0], rtol=1e-10)
    assert np.isnan(a[3:]).all()


def test_absorption_requires_a_blank():
    proc = ABSProcessor(PARENT)
    wl = np.array([400.0, 410.0])
    with pytest.raises(ValueError, match="needs a blank"):
        proc._calculate_absorbance(wl, np.array([0.1, 0.2]), None, None)


def test_absorption_uses_signals_as_measured():
    # A negative (mis-phased) sample point is a gap, not |V|: before 2026-12-17
    # -0.1 / -1.0 gave a valid-looking 1 OD.
    proc = ABSProcessor(PARENT)
    wl = np.array([400.0, 410.0])
    a = proc._calculate_absorbance(wl, np.array([0.1, -0.1]), wl, np.array([1.0, 1.0]))
    assert a[0] == pytest.approx(1.0) and np.isnan(a[1])


def test_abs_temp_series_requires_a_blank():
    proc = ABSTempProcessor(PARENT)
    proc.load_raw_data = lambda path, priority=None: (None, None)
    with pytest.raises(ValueError, match="needs a blank"):
        proc._load_traces({"data_files": {"temperature_scans": [{"file": "s.xls", "temperature": 16}]}})


# ---------------------------------------------------------------------- EA
def test_ea_hand_values():
    # ΔT/T = c_ac·X/(c_dc·T) = (2/π)·X/T. X/T = ∓1e-3 -> ΔT/T = ∓6.3662e-4, and
    # ΔA = -1000·s_EA·log10(1 + ΔT/T) with s_EA = -1:
    # +1000·log10(1 - 6.3662e-4) = -0.276568 mOD; +1000·log10(1 + 6.3662e-4) = +0.276392 mOD
    ea = cmf.EA(np.array([-1e-3, 1e-3]), np.array([1.0, 1.0]))
    np.testing.assert_allclose(ea, [-0.2765685, 0.2763925], rtol=1e-6)


def test_ea_against_the_pre_2026_12_17_formula():
    # Old: +1000·ln(1 + X/T). For small signals new/old = (2/π)/ln10 = 0.276480,
    # i.e. values are 3.617 times smaller, with the same sign.
    x, t = np.array([2e-6, -3e-6]), np.array([1.0, 1.0])
    old = 1000 * np.log(1 + x / t)
    np.testing.assert_allclose(cmf.EA(x, t) / old, 0.2764805, rtol=1e-5)


def test_ea_textbook_form_from_setup():
    # c_ac = c_dc = 1, s_EA = +1 gives ΔA = -1000·log10(1 + X/T): X/T = 1e-3 -> -0.434077 mOD
    setup = cmf.MeasurementSetup(ac_factor=1.0, dc_factor=1.0, ea_sign=1)
    assert cmf.EA(np.array([1e-3]), np.array([1.0]), setup)[0] == pytest.approx(-0.4340775, rel=1e-6)


def test_ea_processor_reads_transmission_as_lock_in_r():
    proc = EAProcessor.__new__(EAProcessor)
    proc.parent_window = PARENT
    calls = []

    def load_raw_data(path, priority=None):
        calls.append((path, priority))
        return np.array([400.0, 500.0]), (np.array([2.0, 4.0]) if path == "trans" else np.array([-2e-3, 4e-3]))

    proc.load_raw_data = load_raw_data
    (trace,) = proc._load_traces({"data_files": {"transmission_file": "trans",
                                                 "voltage_scans": [{"file": "100V", "voltage": 100.0}]}})
    assert calls[0] == ("trans", EAProcessor.DC_COLUMN_PRIORITY) and calls[0][1][0] == "R (V)"
    np.testing.assert_allclose(trace["ea"], cmf.EA(np.array([-2e-3, 4e-3]), np.array([2.0, 4.0])))


# ---------------------------------------------------------------------- CD
def test_cd_hand_value_and_sign():
    # θ = s_CD·K·c_ac·X / (ln10·J1(δ0)·c_dc·V), X = 0.1 V, V = 2 V:
    # 32982.102·1.4142136·0.1 / (2.3025851·0.5187942·2.2214415·2) = 878.8558 mdeg
    assert cmf.circular_dichrosim(0.1, 2.0) == pytest.approx(878.85585, rel=1e-7)
    flipped = cmf.MeasurementSetup(cd_sign=-1)
    assert cmf.circular_dichrosim(0.1, 2.0, flipped) == pytest.approx(-878.85585, rel=1e-7)


def test_cd_against_the_pre_2026_12_17_formula():
    # Old: 32982/(ln10·J1(0.383π))·X/(√2·V); new/old = 0.866166.
    old = 32982 / (math.log(10) * 0.4991125) * 0.05 / math.sqrt(2)
    assert cmf.circular_dichrosim(0.1, 2.0) / old == pytest.approx(0.866166, rel=1e-5)


# --------------------------------------------------------------------- gCD
def test_gcd_hand_values_and_masking():
    # ΔA = θ/K. θ = 329.821 mdeg -> ΔA = 0.01 OD; A = 1, 0.5 OD -> g = 0.01, 0.02.
    g = cmf.dissymmetry_factor(np.array([329.821, 329.821, 329.821, 329.821]), np.array([1.0, 0.5, 0.0, -0.1]))
    np.testing.assert_allclose(g[:2], [0.01, 0.02], rtol=1e-6)
    assert np.isnan(g[2:]).all()             # A <= A_min = 0: undefined, not ±inf

    setup = cmf.MeasurementSetup(gcd_min_absorbance=0.05)
    g = cmf.dissymmetry_factor(np.array([32.9821, 32.9821]), np.array([0.04, 0.1]), setup)
    assert np.isnan(g[0]) and g[1] == pytest.approx(0.01, rel=1e-6)


def test_gcd_does_not_depend_on_the_ellipticity_constant():
    # g = ΔA/A: the CD formula's K cancels, leaving c_ac·X/(ln10·J1(δ0)·c_dc·V·A).
    theta = cmf.circular_dichrosim(0.1, 2.0)
    delta_a = math.sqrt(2) * 0.1 / (math.log(10) * 0.5187942106 * (math.pi / math.sqrt(2)) * 2.0)
    assert cmf.dissymmetry_factor(theta, 0.5) == pytest.approx(delta_a / 0.5, rel=1e-9)
