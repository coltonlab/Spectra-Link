"""The lab's physics equations: the single home of every measurement formula.

    absorbance           A  = -log10(V_sample / V_blank)                       [OD]
    electroabsorption    ΔA = -1000 · s_EA · log10(1 + c_ac·X / (c_dc·T))      [mOD]
    circular_dichroism   θ  = s_CD · K · c_ac·X / (ln10 · J1(δ0) · c_dc·V)     [mdeg]
    dissymmetry_factor   g  = ΔA / A = θ / (K · A)                             [-]

    K = 1000·(180/π)·(ln10/4) = 32982.1 mdeg/OD (core.constants)

The setup values (c_ac, c_dc, δ0, s_EA, s_CD, A_min) are in MeasurementSetup
below. Derivations: docs/PHYSICS_CONVENTIONS_DRAFT.md; the decisions and their
effect on real files: docs/PHYSICS_DECISIONS_2026-12-15.md. The second half of
the module gives each quantity's 1-sigma uncertainty by first-order error
propagation through the same equations.

Changing a formula or a setup value changes physics results: it needs the PI's
approval, a hand-calculated test and a CHANGELOG entry (CLAUDE.md). The 1.x app
uses these same functions (processors/public/colton_math_functions.py
re-exports them under their 1.x names: EA, circular_dichrosim, ea_sigma,
cd_sigma, gcd_sigma).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.special as sps

from spectralink.core.constants import ELLIPTICITY_MDEG_PER_OD


@dataclass(frozen=True)
class MeasurementSetup:
    """How one setup measures its signals; the instrument factors in the equations.

    Interim values, adopted 2026-12-17 from the recommendations in
    docs/PHYSICS_DECISIONS_2026-12-15.md, until the experiment table records
    each setup. Then build one ``MeasurementSetup`` per experiment from its
    metadata and pass it to the functions below.

    ac_factor (c_ac)
        Converts the AC lock-in reading to the signal amplitude. The SR810/
        SR830 report RMS, and amplitude = √2 · RMS, so c_ac = √2. (A sine field
        with 2f detection, reporting ΔA at peak field, would need 2√2.)
    dc_factor (c_dc)
        Converts the DC reading to the true DC level. The Trans files are
        lock-in readings (R) of light chopped with a 50 % duty cycle: the
        square wave's fundamental has RMS (√2/π)·V_DC, so V_DC = (π/√2)·R and
        c_dc = π/√2 = 2.2214. A DC voltmeter would give c_dc = 1.
    pem_retardation_waves
        Peak retardation of the photoelastic modulator, in waves. 0.383 waves
        (δ0 = 2π·0.383 = 2.406 rad, where J0(δ0) ≈ 0 and J1(δ0) = 0.5188) is the
        standard CD setting.
    ea_sign, cd_sign (s_EA, s_CD)
        ±1, fixed once per setup from a sample of known sign. Interim: the
        signs the plots had before 2026-12-17 (EA: -1, the minus sign removed
        "due to phase shift in the data"; CD: +1).
    gcd_min_absorbance (A_min, OD)
        g is undefined where the absorbance is small; points with A ≤ A_min
        become gaps. Interim 0: only A ≤ 0 is masked.
    """

    ac_factor: float = float(np.sqrt(2.0))
    dc_factor: float = float(np.pi / np.sqrt(2.0))
    pem_retardation_waves: float = 0.383
    ea_sign: int = -1
    cd_sign: int = +1
    gcd_min_absorbance: float = 0.0

    def __post_init__(self):
        for name in ("ac_factor", "dc_factor", "pem_retardation_waves"):
            value = getattr(self, name)
            if not (np.isfinite(value) and value > 0):
                raise ValueError(f"MeasurementSetup.{name} must be a positive number, got {value!r}.")
        for name in ("ea_sign", "cd_sign"):
            if getattr(self, name) not in (-1, 1):
                raise ValueError(f"MeasurementSetup.{name} must be +1 or -1, got {getattr(self, name)!r}.")
        if not (np.isfinite(self.gcd_min_absorbance) and self.gcd_min_absorbance >= 0):
            raise ValueError(
                f"MeasurementSetup.gcd_min_absorbance must be >= 0 OD, got {self.gcd_min_absorbance!r}."
            )

    @property
    def pem_retardation_rad(self) -> float:
        """Peak PEM retardation δ0 in radians: δ0 = 2π · (retardation in waves)."""
        return 2.0 * np.pi * self.pem_retardation_waves


#: The setup used when none is given (every experiment, for now).
DEFAULT_SETUP = MeasurementSetup()


def absorbance_from_ratio(ratio) -> np.ndarray:
    """Absorbance in OD from the transmitted-intensity ratio I / I0.

    Beer-Lambert: I = I0 · 10^(-A), so A = -log10(I / I0). With the same
    detector and gain for the sample and blank scans, the voltage ratio
    V_sample / V_blank equals the intensity ratio, and any chopper factor
    cancels.

    A is defined only for 0 < I/I0 < ∞. Other points (zero or negative
    signal, zero blank, NaN) are NaN: a gap in the plot. The signals are not
    replaced by their absolute values, so a negative (mis-phased) signal shows
    as a gap instead of a valid-looking absorbance.

    Hand check: I/I0 = 0.1 -> 1 OD; I/I0 = 0.5 -> 0.30103 OD.
    """
    ratio = np.asarray(ratio, dtype=float)
    valid = np.isfinite(ratio) & (ratio > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(valid, -np.log10(np.where(valid, ratio, 1.0)), np.nan)


def electroabsorption(ac_x, dc_t, setup: MeasurementSetup = DEFAULT_SETUP):
    """Electroabsorption ΔA in mOD from the AC lock-in X and the DC transmission T.

    ΔA = -1000 · s_EA · log10(1 + c_ac·X / (c_dc·T))   [mOD]

    ac_x: phased lock-in X of the field-modulated scan (V, RMS).
    dc_t: transmission T of the Trans scan, lock-in R (V), on the same
    wavelengths. Points where T = 0 should already be NaN (masked).

    Derivation: with T(F) = I0·10^(-A(F)), T(F)/T(0) = 10^(-ΔA), so
    ΔA = -log10(1 + ΔT/T) in OD, ×1000 for mOD. The measured ratio is
    ΔT/T = c_ac·X / (c_dc·T) (see MeasurementSetup), and s_EA fixes the sign
    of the lock-in phase. For small signals ΔA ≈ -(1000/ln10)·s_EA·ΔT/T.
    (Before 2026-12-17 the code used +1000·ln(1 + X/T), with no instrument
    factors: 2.303·π/2 = 3.62 times larger.)

    Hand check (default setup): X/T = -1e-3 gives ΔT/T = -(2/π)·1e-3 =
    -6.3662e-4 and ΔA = +1000·log10(1 - 6.3662e-4) = -0.276568 mOD.
    """
    ratio = (setup.ac_factor * np.asarray(ac_x, dtype=float)) / (
        setup.dc_factor * np.asarray(dc_t, dtype=float)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        return -1000.0 * setup.ea_sign * np.log1p(ratio) / np.log(10.0)


def circular_dichroism(ac_x, dc_v, setup: MeasurementSetup = DEFAULT_SETUP):
    """Circular dichroism θ in millidegrees from the PEM 1f lock-in X and the DC level.

    θ = s_CD · K · c_ac·X / (ln10 · J1(δ0) · c_dc·V)   [mdeg],  K = 32982.1 mdeg/OD

    ac_x: phased lock-in X at the PEM frequency (V, RMS). dc_v: lock-in R of
    the Trans scan (V), on the same wavelengths.

    Derivation: light through a polarizer at 45° and a PEM of retardation
    δ(t) = δ0·sin ωt alternates between circular polarizations, so
    I(t) ≈ I_DC·[1 - (ln10/2)·ΔA·sin δ(t)] for ΔA = A_L - A_R ≪ 1. The
    Jacobi-Anger expansion sin(δ0 sin ωt) = 2·J1(δ0)·sin ωt + ... gives a 1f
    amplitude I_1f = ln10 · J1(δ0) · I_DC · ΔA. With I_1f = c_ac·X and
    I_DC = c_dc·V, ΔA = c_ac·X / (ln10·J1(δ0)·c_dc·V), and θ = K·ΔA.
    (Before 2026-12-17 the code used 32982/(ln10·J1(0.383π))·X/(√2·V):
    1/0.866 times the value here.)

    Hand check (default setup): X = 0.1 V, V = 2 V gives
    θ = 32982.1 · √2·0.1 / (2.302585 · 0.518794 · 2.221441·2) = 878.856 mdeg.
    """
    delta_a = (setup.ac_factor * np.asarray(ac_x, dtype=float)) / (
        np.log(10.0) * sps.j1(setup.pem_retardation_rad) * setup.dc_factor * np.asarray(dc_v, dtype=float)
    )
    return setup.cd_sign * ELLIPTICITY_MDEG_PER_OD * delta_a


def dissymmetry_factor(cd_mdeg, absorbance_od, setup: MeasurementSetup = DEFAULT_SETUP):
    """Kuhn dissymmetry factor g = ΔA / A from CD in mdeg and absorbance in OD.

    g = ΔA / A = θ / (K · A),  K = 32982.1 mdeg/OD   [dimensionless]

    Derivation: g = (A_L - A_R) / ((A_L + A_R)/2) = ΔA / A, and ΔA = θ / K
    (the same K as circular_dichroism, so it cancels). Where A ≤ A_min or is
    not finite, g is NaN (a gap) rather than diverging.

    Hand check: θ = 329.821 mdeg (ΔA = 0.01 OD), A = 1 OD -> g = 0.01.
    """
    cd_mdeg = np.asarray(cd_mdeg, dtype=float)
    absorbance_od = np.asarray(absorbance_od, dtype=float)
    valid = np.isfinite(absorbance_od) & (absorbance_od > setup.gcd_min_absorbance)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(
            valid, (cd_mdeg / ELLIPTICITY_MDEG_PER_OD) / np.where(valid, absorbance_od, 1.0), np.nan
        )


# ==========================================================================
# UNCERTAINTIES (1 sigma) of the quantities above
# ==========================================================================
# First-order (linear) propagation of independent errors through the
# equations above: sigma_f^2 = sum_i (df/dx_i)^2 sigma_i^2. The equations are
# not changed. Errors of different files are independent; the small
# correlation through a shared Trans file in gCD is neglected (its relative
# error is ~1e-3 in the lab's scans). Inputs are per-point 1-sigma errors in
# the same units as the readings (V); scalars broadcast.


def lock_in_noise(y_quadrature) -> float:
    """Per-point noise (1 sigma, V) of a lock-in scan from its quadrature channel.

    sigma = std(diff(Y'), ddof=1) / sqrt(2)

    Y' is the phased Y (the channel with no signal). If Y'_i = r_i + n_i with
    r a slowly varying residual and n white noise of variance sigma^2, then
    Y'_{i+1} - Y'_i = (r_{i+1} - r_i) + (n_{i+1} - n_i) and
    Var(n_{i+1} - n_i) = 2 sigma^2; differencing removes the slow residual.

    Assumes: the lock-in noise is the same in X' and Y' (true for additive
    white noise), consecutive points are independent (dwell time of several
    time constants), and the residual signal in Y' varies slowly. Noise that
    scales with the signal (lamp drift) appears in X' only, so where the
    signal is large this is a lower bound.

    Hand check: Y' = [0, 1, 0, 1] -> diffs [1, -1, 1], std (ddof 1) = sqrt(4/3),
    sigma = sqrt(4/3)/sqrt(2) = sqrt(2/3) = 0.816497.

    Raises ValueError with fewer than 3 finite points.
    """
    y = np.asarray(y_quadrature, dtype=float)
    y = y[np.isfinite(y)]
    if y.size < 3:
        raise ValueError(f"lock_in_noise needs at least 3 finite points, got {y.size}.")
    return float(np.std(np.diff(y), ddof=1) / np.sqrt(2.0))


def absorbance_sigma(v_sample, v_blank, sigma_sample, sigma_blank) -> np.ndarray:
    """1-sigma error of A = -log10(V_s / V_b), in OD.

    dA/dV_s = -1/(ln10 V_s),  dA/dV_b = +1/(ln10 V_b), so
    sigma_A = (1/ln10) sqrt((sigma_s/V_s)^2 + (sigma_b/V_b)^2).

    Hand check: V_s = 0.1, V_b = 1, sigma_s = 0.001, sigma_b = 0.01 V ->
    sqrt(0.01^2 + 0.01^2)/2.302585 = 0.00614185 OD. NaN where A is undefined.
    """
    vs = np.asarray(v_sample, dtype=float)
    vb = np.asarray(v_blank, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = vs / vb
        valid = np.isfinite(ratio) & (ratio > 0)
        s = np.hypot(np.asarray(sigma_sample, dtype=float) / vs, np.asarray(sigma_blank, dtype=float) / vb)
    return np.where(valid, s / np.log(10.0), np.nan)


def electroabsorption_sigma(
    ac_x, dc_t, sigma_x, sigma_t, setup: MeasurementSetup = DEFAULT_SETUP
) -> np.ndarray:
    """1-sigma error of the EA signal (function electroabsorption), in mOD.

    With r = c_ac X / (c_dc T) and dA = -(1000 s/ln10) ln(1 + r):
        d(dA)/dX = -(1000 s/ln10) c_ac / (c_dc T (1 + r))
        d(dA)/dT = +(1000 s/ln10) r / (T (1 + r))
    so sigma = (1000/ln10) / |1 + r| * sqrt((c_ac sigma_X / (c_dc T))^2 + (r sigma_T / T)^2).

    Hand check (default setup, c_ac/c_dc = 2/pi): X = -1e-3 V, T = 1 V,
    sigma_X = 1e-5 V, sigma_T = 1e-3 V: r = -6.36620e-4, terms 6.36620e-6
    and -6.36620e-7, sigma = 434.2945 * 6.39795e-6 / 0.999363 = 2.78036e-3 mOD.
    """
    x = np.asarray(ac_x, dtype=float)
    t = np.asarray(dc_t, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = setup.ac_factor * x / (setup.dc_factor * t)
        a = setup.ac_factor * np.asarray(sigma_x, dtype=float) / (setup.dc_factor * t)
        b = r * np.asarray(sigma_t, dtype=float) / t
        return 1000.0 / np.log(10.0) / np.abs(1.0 + r) * np.hypot(a, b)


def circular_dichroism_sigma(
    ac_x, dc_v, sigma_x, sigma_v, setup: MeasurementSetup = DEFAULT_SETUP
) -> np.ndarray:
    """1-sigma error of the CD signal (function circular_dichroism), in mdeg.

    theta = G X / V with G = s K c_ac / (ln10 J1(delta0) c_dc), so
    sigma = |G| sqrt((sigma_X / V)^2 + (X sigma_V / V^2)^2).

    Hand check (default setup, G = 17577.116 mdeg): X = 0.1 V, V = 2 V,
    sigma_X = 1e-3 V, sigma_V = 2e-3 V: sqrt(2.5e-7 + 2.5e-9) = 5.02494e-4,
    sigma = 8.83239 mdeg (theta = 878.856 mdeg).
    """
    g = ELLIPTICITY_MDEG_PER_OD * setup.ac_factor / (
        np.log(10.0) * sps.j1(setup.pem_retardation_rad) * setup.dc_factor
    )
    x = np.asarray(ac_x, dtype=float)
    v = np.asarray(dc_v, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return abs(g) * np.hypot(
            np.asarray(sigma_x, dtype=float) / v, x * np.asarray(sigma_v, dtype=float) / v**2
        )


def dissymmetry_factor_sigma(
    cd_mdeg, sigma_cd, absorbance_od, sigma_absorbance, setup: MeasurementSetup = DEFAULT_SETUP
) -> np.ndarray:
    """1-sigma error of g = theta / (K A) (function dissymmetry_factor), dimensionless.

    sigma_g = (1/K) sqrt((sigma_theta / A)^2 + (theta sigma_A / A^2)^2), NaN where
    g is (A <= A_min or not finite).

    Hand check: theta = 329.821 mdeg, sigma_theta = 3.29821 mdeg, A = 1 OD,
    sigma_A = 0.01 OD -> sqrt(3.29821^2 + 3.29821^2)/32982.1 = 1.41421e-4 (g = 0.01).
    """
    th = np.asarray(cd_mdeg, dtype=float)
    a = np.asarray(absorbance_od, dtype=float)
    valid = np.isfinite(a) & (a > setup.gcd_min_absorbance)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.hypot(
            np.asarray(sigma_cd, dtype=float) / a, th * np.asarray(sigma_absorbance, dtype=float) / a**2
        )
    return np.where(valid, s / ELLIPTICITY_MDEG_PER_OD, np.nan)
