"""Per-point uncertainties (review item 3).

Noise is estimated from each lock-in scan's quadrature channel and propagated
through the equations; traces carry the 1-sigma error next to the values.
Hand values are worked in the docstrings of colton_math_functions; Monte Carlo
checks confirm the propagated sigma matches the scatter of simulated data.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from processors.abs_processor import ABSProcessor
from processors.cd_processor import CDProcessor
from processors.ea_processor import EAProcessor
from processors.public import colton_math_functions as cmf
from processors.public import read_colton_files as rcf

RNG = np.random.default_rng(1234)


# --------------------------------------------------------------------------
# Hand values (worked in the docstrings)
# --------------------------------------------------------------------------
def test_lock_in_noise_hand_value():
    assert cmf.lock_in_noise([0.0, 1.0, 0.0, 1.0]) == pytest.approx(np.sqrt(2.0 / 3.0), rel=1e-12)
    with pytest.raises(ValueError, match="at least 3"):
        cmf.lock_in_noise([1.0, np.nan, 2.0])


def test_absorbance_sigma_hand_value():
    assert cmf.absorbance_sigma(0.1, 1.0, 0.001, 0.01) == pytest.approx(0.00614185146, rel=1e-8)
    assert np.isnan(cmf.absorbance_sigma(-0.1, 1.0, 0.001, 0.01))


def test_ea_sigma_hand_value():
    assert cmf.ea_sigma(-1e-3, 1.0, 1e-5, 1e-3) == pytest.approx(2.78036421e-3, rel=1e-8)


# The CD hand values use K = 32982.1 mdeg/OD; the code's K is 32982.0995 (exact
# 1000·(180/π)·ln10/4), so they agree to 6 significant figures.
def test_cd_sigma_hand_value():
    assert cmf.cd_sigma(0.1, 2.0, 1e-3, 2e-3) == pytest.approx(8.83239, rel=1e-6)


def test_gcd_sigma_hand_value():
    assert cmf.gcd_sigma(329.821, 3.29821, 1.0, 0.01) == pytest.approx(1.41421e-4, rel=1e-5)
    assert np.isnan(cmf.gcd_sigma(329.821, 3.29821, 0.0, 0.01))


# --------------------------------------------------------------------------
# Monte Carlo: propagated sigma = scatter of the computed quantity
# --------------------------------------------------------------------------
N = 200_000


def test_ea_sigma_matches_monte_carlo():
    x0, t0, sx, st = -2e-4, 0.05, 2e-6, 5e-4
    ea = cmf.EA(x0 + RNG.normal(0, sx, N), t0 + RNG.normal(0, st, N))
    assert np.std(ea) == pytest.approx(float(cmf.ea_sigma(x0, t0, sx, st)), rel=0.01)


def test_absorbance_sigma_matches_monte_carlo():
    vs, vb, ss, sb = 0.02, 0.08, 2e-4, 5e-4
    a = cmf.absorbance_from_ratio((vs + RNG.normal(0, ss, N)) / (vb + RNG.normal(0, sb, N)))
    assert np.std(a) == pytest.approx(float(cmf.absorbance_sigma(vs, vb, ss, sb)), rel=0.01)


def test_cd_and_gcd_sigma_match_monte_carlo():
    x0, v0, sx, sv = 1e-4, 0.05, 1e-6, 2e-4
    theta = cmf.circular_dichrosim(x0 + RNG.normal(0, sx, N), v0 + RNG.normal(0, sv, N))
    s_theta = float(cmf.cd_sigma(x0, v0, sx, sv))
    assert np.std(theta) == pytest.approx(s_theta, rel=0.01)
    a0, sa = 0.8, 0.004
    g = cmf.dissymmetry_factor(theta, a0 + RNG.normal(0, sa, N))
    th0 = float(cmf.circular_dichrosim(x0, v0))
    assert np.std(g) == pytest.approx(float(cmf.gcd_sigma(th0, s_theta, a0, sa)), rel=0.01)


def test_lock_in_noise_recovers_white_noise_under_a_slow_residual():
    n = np.linspace(0, 1, 4000)
    residual = 5e-6 * np.sin(2 * np.pi * n)          # slow leftover signal in Y'
    y = residual + RNG.normal(0, 1e-7, n.size)
    assert cmf.lock_in_noise(y) == pytest.approx(1e-7, rel=0.05)
    assert np.std(y) > 10 * 1e-7                      # plain std would be far off


# --------------------------------------------------------------------------
# Processors put sigma on their traces
# --------------------------------------------------------------------------
WL = np.arange(400.0, 601.0, 1.0)
HEADER = "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)"


def _write(path, x, y, r=None):
    r = np.hypot(x, y) if r is None else r
    rows = [f"{w:.3f}\t{a:.9e}\t{b:.9e}\t{c:.9e}" for w, a, b, c in zip(WL, x, y, r)]
    path.write_text("\n".join(["Comments:\t", HEADER, *rows, "****", "end", "Scan 1 of 1 completed"]) + "\n",
                    encoding="latin-1")


def _noisy(level, sigma, seed):
    rng = np.random.default_rng(seed)
    x = level + rng.normal(0, sigma, WL.size)
    y = rng.normal(0, sigma, WL.size)
    return x, y


@pytest.fixture
def files(tmp_path):
    rcf._data_cache.clear()
    shape = np.exp(-((WL - 500.0) / 20.0) ** 2)
    x, y = _noisy(0.0, 3e-8, seed=1)
    _write(tmp_path / "ac.xls", x + 1e-5 * shape, y)
    _write(tmp_path / "dc.xls", *_noisy(0.05, 2e-5, seed=2))
    _write(tmp_path / "blank.xls", *_noisy(0.08, 2e-5, seed=3))
    _write(tmp_path / "sample.xls", *_noisy(0.02, 1e-5, seed=4))
    yield tmp_path
    rcf._data_cache.clear()


def _proc(cls, base):
    p = cls(SimpleNamespace(base_dir=str(base)))
    p.last_warning = None
    return p


def test_ea_trace_carries_its_sigma(files):
    proc = _proc(EAProcessor, files)
    md = {"core": {"technique": "EA Voltage Series"},
          "data_files": {"transmission_file": "dc.xls", "voltage_scans": [{"file": "ac.xls", "voltage": 100}]}}
    trace = proc._load_traces(md, {})[0]
    sx, st = proc.noise_of("ac.xls"), proc.noise_of("dc.xls")
    assert sx == pytest.approx(3e-8, rel=0.2) and st == pytest.approx(2e-5, rel=0.2)
    _, x = proc.load_raw_data("ac.xls")
    _, t = proc.load_raw_data("dc.xls", priority=proc.DC_COLUMN_PRIORITY)
    np.testing.assert_allclose(trace["ea_sigma"], cmf.ea_sigma(x, t, sx, st))
    # same in "Per series" mode (sigma from the series-rotated Y)
    series = proc._load_traces(md, {"phase_mode": "Per series"})[0]
    assert np.nanmedian(series["ea_sigma"]) == pytest.approx(np.nanmedian(trace["ea_sigma"]), rel=0.05)


def test_absorbance_trace_carries_its_sigma(files):
    proc = _proc(ABSProcessor, files)
    md = {"data_files": {"sample_file": "sample.xls", "blank_file": "blank.xls"}}
    trace = proc._load_traces(md, settings={})[0]
    _, vs = proc.load_raw_data("sample.xls", priority=["R (V)"])
    _, vb = proc.load_raw_data("blank.xls", priority=["R (V)"])
    expected = cmf.absorbance_sigma(vs, vb, proc.noise_of("sample.xls"), proc.noise_of("blank.xls"))
    np.testing.assert_allclose(trace["absorbance_sigma"], expected)
    assert np.nanmedian(trace["absorbance_sigma"]) == pytest.approx(
        np.hypot(1e-5 / 0.02, 2e-5 / 0.08) / np.log(10), rel=0.2)


def test_cd_and_gcd_traces_carry_their_sigma(files):
    proc = _proc(CDProcessor, files)
    md = {"data_files": {"trans_file": "dc.xls", "cd_file": "ac.xls", "blank_file": "blank.xls"}}
    cd = proc._load_traces(md, settings={})[0]
    assert cd["cd_sigma"] is not None and np.all(np.isfinite(cd["cd_sigma"]))
    g = proc._load_traces(md, settings={"show_gcd": True})[0]
    assert g["cd_sigma"] is not None
    assert np.nanmedian(g["cd_sigma"]) < np.nanmedian(cd["cd_sigma"])  # dimensionless vs mdeg


def test_no_quadrature_channel_means_no_sigma(tmp_path, monkeypatch):
    import processors.base_processor as bp

    for name in ("sample.xls", "blank.xls"):
        (tmp_path / name).write_text("placeholder")
    # a reader result with a signal column but no phased Y (no quadrature channel)
    monkeypatch.setattr(bp, "read_data_simple",
                        lambda path, lock_in="830": {"Digikrom Spectr.:0 (?)": WL, "R (V)": np.full(WL.size, 0.05)})
    proc = _proc(ABSProcessor, tmp_path)
    assert proc.noise_of("sample.xls") is None
    trace = proc._load_traces({"data_files": {"sample_file": "sample.xls", "blank_file": "blank.xls"}}, settings={})[0]
    assert trace["absorbance_sigma"] is None
