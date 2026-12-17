'''
This is a conveniant spot to put all of the mathematical functions that the colton group uses. 
'''
import numpy as np
from scipy.signal import savgol_filter, find_peaks
import scipy.special as sps
from scipy.optimize import minimize, curve_fit
from scipy.interpolate import CubicSpline
from dataclasses import dataclass
from utils.app_logger import logger
from utils.constants import ELLIPTICITY_MDEG_PER_OD


# ══════════════════════════════════════════════════════════════════════════════
# PHYSICS EQUATIONS
#
# Every formula that turns measured voltages into a physics quantity is here:
#
#   absorbance          A     = -log10(V_sample / V_blank)                          [OD]
#   EA                  ΔA    = -1000 · s_EA · log10(1 + c_ac·X / (c_dc·T))         [mOD]
#   circular_dichrosim  θ     = s_CD · K · c_ac·X / (ln10 · J1(δ0) · c_dc·V)        [mdeg]
#   dissymmetry_factor  g     = ΔA / A = θ / (K · A)                                [-]
#
#   K = 1000·(180/π)·(ln10/4) = 32982.1 mdeg/OD (utils/constants.py)
#
# The setup values (c_ac, c_dc, δ0, s_EA, s_CD, A_min) are in MeasurementSetup
# below. Derivations: docs/PHYSICS_CONVENTIONS_DRAFT.md; the decisions and
# their effect on real files: docs/PHYSICS_DECISIONS_2026-12-15.md.
# Changing a formula or a setup value changes physics results: it needs the
# PI's approval, a hand-calculated test and a CHANGELOG entry (CLAUDE.md).
# ══════════════════════════════════════════════════════════════════════════════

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
            raise ValueError(f"MeasurementSetup.gcd_min_absorbance must be >= 0 OD, got {self.gcd_min_absorbance!r}.")

    @property
    def pem_retardation_rad(self) -> float:
        """Peak PEM retardation δ0 in radians: δ0 = 2π · (retardation in waves)."""
        return 2.0 * np.pi * self.pem_retardation_waves


#: The setup used when a processor does not pass its own (all of them, for now).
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


def EA(voltage_X, trans, setup: MeasurementSetup = DEFAULT_SETUP):
    """Electroabsorption ΔA in mOD from the AC lock-in X and the DC transmission T.

    ΔA = -1000 · s_EA · log10(1 + c_ac·X / (c_dc·T))   [mOD]

    voltage_X: phased lock-in X of the field-modulated scan (V, RMS).
    trans: transmission T of the Trans scan, lock-in R (V), on the same
    wavelengths. Points where T = 0 should already be NaN (mask_zero_dc).

    Derivation: with T(F) = I0·10^(-A(F)), T(F)/T(0) = 10^(-ΔA), so
    ΔA = -log10(1 + ΔT/T) in OD, ×1000 for mOD. The measured ratio is
    ΔT/T = c_ac·X / (c_dc·T) (see MeasurementSetup), and s_EA fixes the sign
    of the lock-in phase. For small signals ΔA ≈ -(1000/ln10)·s_EA·ΔT/T.
    (Before 2026-12-17 the code used +1000·ln(1 + X/T), with no instrument
    factors: 2.303·π/2 = 3.62 times larger.)

    Hand check (default setup): X/T = -1e-3 gives ΔT/T = -(2/π)·1e-3 =
    -6.3662e-4 and ΔA = +1000·log10(1 - 6.3662e-4) = -0.276568 mOD.
    """
    ratio = setup.ac_factor * np.asarray(voltage_X, dtype=float) / (setup.dc_factor * np.asarray(trans, dtype=float))
    with np.errstate(divide="ignore", invalid="ignore"):
        return -1000.0 * setup.ea_sign * np.log1p(ratio) / np.log(10.0)


def circular_dichrosim(AC, DC, setup: MeasurementSetup = DEFAULT_SETUP):
    """Circular dichroism θ in millidegrees from the PEM 1f lock-in X and the DC level.

    θ = s_CD · K · c_ac·X / (ln10 · J1(δ0) · c_dc·V)   [mdeg],  K = 32982.1 mdeg/OD

    AC: phased lock-in X at the PEM frequency (V, RMS). DC: lock-in R of the
    Trans scan (V), on the same wavelengths.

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
    delta_a = (setup.ac_factor * np.asarray(AC, dtype=float)) / (
        np.log(10.0) * sps.j1(setup.pem_retardation_rad) * setup.dc_factor * np.asarray(DC, dtype=float)
    )
    return setup.cd_sign * ELLIPTICITY_MDEG_PER_OD * delta_a


def dissymmetry_factor(cd_mdeg, absorbance_od, setup: MeasurementSetup = DEFAULT_SETUP):
    """Kuhn dissymmetry factor g = ΔA / A from CD in mdeg and absorbance in OD.

    g = ΔA / A = θ / (K · A),  K = 32982.1 mdeg/OD   [dimensionless]

    Derivation: g = (A_L - A_R) / ((A_L + A_R)/2) = ΔA / A, and ΔA = θ / K
    (the same K as circular_dichrosim, so it cancels). Where A ≤ A_min or is
    not finite, g is NaN (a gap) rather than diverging.

    Hand check: θ = 329.821 mdeg (ΔA = 0.01 OD), A = 1 OD -> g = 0.01.
    """
    cd_mdeg = np.asarray(cd_mdeg, dtype=float)
    absorbance_od = np.asarray(absorbance_od, dtype=float)
    valid = np.isfinite(absorbance_od) & (absorbance_od > setup.gcd_min_absorbance)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(valid, (cd_mdeg / ELLIPTICITY_MDEG_PER_OD) / np.where(valid, absorbance_od, 1.0), np.nan)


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


def ea_sigma(voltage_X, trans, sigma_X, sigma_T, setup: MeasurementSetup = DEFAULT_SETUP) -> np.ndarray:
    """1-sigma error of the EA signal (function EA), in mOD.

    With r = c_ac X / (c_dc T) and dA = -(1000 s/ln10) ln(1 + r):
        d(dA)/dX = -(1000 s/ln10) c_ac / (c_dc T (1 + r))
        d(dA)/dT = +(1000 s/ln10) r / (T (1 + r))
    so sigma = (1000/ln10) / |1 + r| * sqrt((c_ac sigma_X / (c_dc T))^2 + (r sigma_T / T)^2).

    Hand check (default setup, c_ac/c_dc = 2/pi): X = -1e-3 V, T = 1 V,
    sigma_X = 1e-5 V, sigma_T = 1e-3 V: r = -6.36620e-4, terms 6.36620e-6
    and -6.36620e-7, sigma = 434.2945 * 6.39795e-6 / 0.999363 = 2.78036e-3 mOD.
    """
    x = np.asarray(voltage_X, dtype=float)
    t = np.asarray(trans, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = setup.ac_factor * x / (setup.dc_factor * t)
        a = setup.ac_factor * np.asarray(sigma_X, dtype=float) / (setup.dc_factor * t)
        b = r * np.asarray(sigma_T, dtype=float) / t
        return 1000.0 / np.log(10.0) / np.abs(1.0 + r) * np.hypot(a, b)


def cd_sigma(AC, DC, sigma_AC, sigma_DC, setup: MeasurementSetup = DEFAULT_SETUP) -> np.ndarray:
    """1-sigma error of the CD signal (function circular_dichrosim), in mdeg.

    theta = G X / V with G = s K c_ac / (ln10 J1(delta0) c_dc), so
    sigma = |G| sqrt((sigma_X / V)^2 + (X sigma_V / V^2)^2).

    Hand check (default setup, G = 17577.116 mdeg): X = 0.1 V, V = 2 V,
    sigma_X = 1e-3 V, sigma_V = 2e-3 V: sqrt(2.5e-7 + 2.5e-9) = 5.02494e-4,
    sigma = 8.83239 mdeg (theta = 878.856 mdeg).
    """
    g = ELLIPTICITY_MDEG_PER_OD * setup.ac_factor / (
        np.log(10.0) * sps.j1(setup.pem_retardation_rad) * setup.dc_factor
    )
    x = np.asarray(AC, dtype=float)
    v = np.asarray(DC, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return abs(g) * np.hypot(np.asarray(sigma_AC, dtype=float) / v, x * np.asarray(sigma_DC, dtype=float) / v**2)


def gcd_sigma(cd_mdeg, sigma_cd, absorbance_od, sigma_absorbance, setup: MeasurementSetup = DEFAULT_SETUP) -> np.ndarray:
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
        s = np.hypot(np.asarray(sigma_cd, dtype=float) / a, th * np.asarray(sigma_absorbance, dtype=float) / a**2)
    return np.where(valid, s / ELLIPTICITY_MDEG_PER_OD, np.nan)



def series_phase_angle(xs, ys) -> float:
    """One lock-in phase angle (rad) for several scans of the same setup.

    Rotating (X, Y) by a gives, as in phase_data,
        X' = X cos a - Y sin a,    Y' = X sin a + Y cos a.
    The angle minimises the summed variance of Y' over all scans, with each
    scan's own mean removed (offsets can differ from file to file):
        F(a) = Sxx sin^2 a + Syy cos^2 a + 2 Sxy sin a cos a
             = (Sxx + Syy)/2 + (Syy - Sxx)/2 cos 2a + Sxy sin 2a,
    where Sxx = sum (X - <X>)^2, Syy = sum (Y - <Y>)^2, Sxy = sum (X - <X>)(Y - <Y>),
    summed over every point of every scan. F is smallest where the vector
    (cos 2a, sin 2a) points opposite to ((Syy - Sxx)/2, Sxy):
        a = 1/2 atan2(-2 Sxy, Sxx - Syy),   a in (-90 deg, 90 deg].
    For one scan this is the angle phase_data finds (its grid search is good
    to about 0.02 deg), except near +-90 deg: phase_data's refinement can step
    past the edge of its grid and return the equivalent angle 180 deg away
    (e.g. -92 instead of +88 deg), which flips the sign of X'. Scans with
    large signals dominate the sums, so they set the angle; low-signal scans
    no longer pick their own noise-driven angle.

    xs, ys: sequences of 1-D arrays (V), one pair per scan; non-finite points
    are ignored. Raises ValueError if there is no signal to phase (Sxx = Syy
    and Sxy = 0).
    """
    sxx = syy = sxy = 0.0
    for x, y in zip(xs, ys, strict=True):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        good = np.isfinite(x) & np.isfinite(y)
        if np.count_nonzero(good) < 2:
            continue
        dx = x[good] - x[good].mean()
        dy = y[good] - y[good].mean()
        sxx += float(dx @ dx)
        syy += float(dy @ dy)
        sxy += float(dx @ dy)
    if np.hypot(sxx - syy, 2.0 * sxy) == 0.0:
        raise ValueError("series_phase_angle: the scans have no signal to set a phase from.")
    angle = 0.5 * float(np.arctan2(-2.0 * sxy, sxx - syy))
    return angle + np.pi if angle <= -np.pi / 2 else angle  # (-90, 90] deg


def rotate_lock_in(x, y, angle_rad: float):
    """(X', Y') = (X cos a - Y sin a, X sin a + Y cos a), the rotation phase_data applies."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    return x * c - y * s, x * s + y * c


''' This program uses a for loop and finds the min value for Y in 10 iterations, it then does another 10 at a smaller step size '''
def phase_data(dataAll, x_name='X (V)', y_name='Y (V)'):
    """Phase one scan: the angle in (-90, 90] deg that minimises std(Y').

    Adds the columns 'X (V) Phased' and 'Y (V) Phased' and records the angle
    used, in radians, in data.attrs['phase_angle_rad'].
    """
    data = dataAll.copy()

    X = data[x_name]
    Y = data[y_name]

    # Calculate Y values for each angle
    min_y = float('inf')
    min_angle = 0
    BC = 3.15/2 # boundry conditions

    # # This double four loop allows us to go through 60 values of Y to get an accuracy within 1.8e-4 degrees.
    for i in range(4): # Increase this number to increase your tolerance. Change this number if you want 1.8e-(n-2) order of accuracy
        angles = np.linspace(min_angle - BC , min_angle + BC, 10)  # Range from -pi/2 to pi/2 radians

        # Looking for the smallest abs value of Y with in 10 data points 
        for angle in angles:
            y_rotated = X * np.sin(angle) + Y * np.cos(angle)
            min_y_angle = np.std(y_rotated)

            # Keeps the smallest angle
            if min_y_angle < min_y:
                min_y = min_y_angle
                min_angle = angle

        # Makes BC smaller for a better step size
        BC = BC/10

    logger.debug('Phased Angle: {:>7.2f} degrees'.format(min_angle * 180 / np.pi))

    data['X (V) Phased'] = X * np.cos(min_angle) - Y * np.sin(min_angle)
    data['Y (V) Phased'] = X * np.sin(min_angle) + Y * np.cos(min_angle)
    data.attrs['phase_angle_rad'] = float(min_angle)

    # import matplotlib.pyplot as plt
    # plt.plot(data['X (V) Phased'])
    # plt.plot(data['Y (V) Phased'])
    # plt.show()
    return data


''' This program uses a for loop and finds the min value for Y in 10 iterations, it then does another 10 at a smaller step size '''
def phase_data_experiemnt(data, x_name='X (V)', y_name='Y (V)'):    
    X = data[x_name]
    Y = data[y_name]

    # Fixes any offsets
    # X -= np.mean(X)
    # Y -= np.mean(Y)

    # Calculate Y values for each angle
    min_y = float('inf')
    min_angle = 0
    BC = 3.15/2 # boundry conditions

    # # This double four loop allows us to go through 60 values of Y to get an accuracy within 1.8e-4 degrees.
    for i in range(4): # Increase this number to increase your tolerance. Change this number if you want 1.8e-(n-2) order of accuracy
        angles = np.linspace(min_angle - BC, min_angle + BC, 10)

        # Looking for the smallest abs value of Y with in 10 data points 
        for angle in angles:
            # Vectorized calculation
            std_y = np.std(X * np.sin(angle) + Y * np.cos(angle))

            if std_y < min_y:
                min_y = std_y
                min_angle = angle

        # Makes BC smaller for a better step size
        BC = BC/10

    # min_angle = -97.8540506127646*np.pi/180
    # min_angle = -105.206*np.pi/180
    # min_angle = np.pi
    # min_angle = 99.83940792614993
    logger.debug(f'Phased Angle: {min_angle*180/np.pi}')

    data['X (V) Phased'] = X * np.cos(min_angle) - Y * np.sin(min_angle)
    data['Y (V) Phased'] = X * np.sin(min_angle) + Y * np.cos(min_angle)

    # print(-
    # data['X (V) Phased'] += 2.02e-13
    return data



# '''Calculates the EA signal with the input ea data and transmission data '''
# def EA_smooth(voltage_X, trans):
#     trans_smooth = savitzky_golay_smoothing(trans)
#     voltage_X_smooth = savitzky_golay_smoothing(voltage_X)
#     return -np.log(1 + voltage_X_smooth/trans_smooth)
#
# '''Calculates the absorption given a blank and transmission data '''
# def absorption(trans, blank):
#     return -np.log10(trans / blank)
#
#
# def reflection(trans, total):
#     return trans / total
#
#
# '''Calculates the absorption given a blank and transmission data '''
# def reflection_smooth(trans, total):
#     trans_smooth = savitzky_golay_smoothing(trans)
#     total_smooth = savitzky_golay_smoothing(total)
#     return trans_smooth / total
#
#
# def transmition(trans, blank):
#     return trans / blank
#
#
# '''Calculates the absorption given a blank and transmission data '''
# def transmition_smooth(trans, blank):
#     trans_smooth = savitzky_golay_smoothing(trans)
#     blank_smooth = savitzky_golay_smoothing(blank)
#     return trans_smooth/blank_smooth
#
#
# '''Calculates the absorption given a blank and transmission data '''
# def absorption_smooth(trans, blank):
#     trans_smooth = savitzky_golay_smoothing(trans)
#     blank_smooth = savitzky_golay_smoothing(blank)
#     return -np.log10(trans_smooth/blank_smooth)
#
#
#
# '''Calculate CD in millidegrees'''
# def circular_dichrosim(AC,DC):
#     return (-32982/(np.log(10)*sps.j1(0.587*np.pi)))*(AC/DC)*(2**0.5)
#
# '''Calculates the absorption given a blank and transmission data '''
# def circular_dichrosim_smooth(AC,DC):
#     AC = savitzky_golay_smoothing(AC)
#     DC = savitzky_golay_smoothing(DC)
#     CD = (AC/DC) * (1/0.5191) * (180*1000/np.pi)
#     return CD
#
#
#
# '''Converts wavelength to energy'''
# def wavelength_to_energy(wavelength): 
#     return 1239.84193 / wavelength
#
#
#
# '''Apply Savitzky-Golay smoothing to the given data.'''
# def savitzky_golay_smoothing(y, window_length=10, polyorder=3):
#     """
#     Parameters:
#         y (array-like): Dependent variable (e.g., measured values).
#         window_length (int): Length of the window over which the polynomial is fit.
#         polyorder (int): Order of the polynomial that is fit to the data within each window.
#
#     Returns:
#         array-like: Smoothed data.
#     """
#     smoothed_y = savgol_filter(y, window_length, polyorder)
#     return smoothed_y
#
#
# 
# ''' This program uses a for loop and finds the min value for Y in 10 iterations, it then does another 10 at a smaller step size '''
# def phase_data_experiemnt_bad(data, x_name='X (V)', y_name='Y (V)'):
#     X = data[x_name]
#     Y = data[y_name]
#
#     def std_phase(guess, offset):
#         angle = guess
#         x_rotated = X * np.cos(angle) - Y * np.sin(angle)
#         y_rotated = X * np.sin(angle) + Y * np.cos(angle)
#         return np.std(x_rotated - (y_rotated + offset))
#     
#
#     # Initial guess for the coefficients
#     std_guess = 2*np.pi/360*55
#     offset = 0
#     # Use SciPy's minimize function to find the best fit coefficients
#     result_phase = minimize(std_phase, std_guess, args=(offset))
#     print(result_phase)
#     min_angle = result_phase.x
#     # print(result_phase)
#
#
#     X_offset, Y_offset = 0, 0
#     factor = 1e-6 # This helps since the numbers are so small - change to mean(X)?
#
#
#     # # Fixes any offsets that occur - I don't know if this can be used
#     # def offset(guess):
#     #     X_new = X - guess[0]*factor
#     #     Y_new = Y - guess[1]*factor
#
#     #     y_rotated = X_new * np.sin(min_angle) + Y_new * np.cos(min_angle)
#     #     return np.sum(abs(y_rotated))
#     
#
#     # # Initial guess for the coefficients
#     # offset_guess = [np.mean(X)/factor,np.mean(Y)/factor]
#
#     # # Use SciPy's minimize function to find the best fit coefficients
#     # result_offset = minimize(offset, offset_guess)#, bounds=[(0, None)])
#     # X_offset, Y_offset = result_offset.x
#     # # print(result_offset)
#
#
#     X = X - X_offset*factor
#     Y = Y - Y_offset*factor
#
#     data['X (V) Phased'] = X * np.cos(min_angle) - Y * np.sin(min_angle)
#     data['Y (V) Phased'] = X * np.sin(min_angle) + Y * np.cos(min_angle)
#
#     return data
#
#
#
#
#
#
# def finite_difference_derivative(x, y, order=1, dx=1):
#     """
#     Compute the derivative of a dataset using finite difference method.
#
#     Parameters:
#         x (array_like): Independent variable values.
#         y (array_like): Dependent variable values.
#         order (int, optional): Order of the finite difference method. Default is 1.
#         dx (float, optional): Step size between points. Default is 1.
#
#     Returns:
#         ndarray: Array containing the derivative values.
#     """
#     derivative = np.diff(y, n=order) / (dx ** order)
#     return derivative
#
#
#
#
def FK_fit(d_1, d_2, d_3, data_to_fit):
    """Minimizes the difference between EA data and absorption derivatives."""
    def objective(guess):
        a, b, c = guess
        fit = a * d_1 + b * d_2 + c * d_3
        return np.sum((fit - data_to_fit) ** 2)

    initial_guess = [0.01, 0.01, 0.01]
    result = minimize(objective, initial_guess)
    
    if not result.success:
        logger.error(f"FK_fit failed: {result.message}")
        return data_to_fit * 0

    a, b, c = result.x
    return a * d_1 + b * d_2 + c * d_3

#
#
# def difference_to_sum_ratio(A,B):
#     return (A-B)/(A+B)
#
#
#
#
# def FWHM(x,y):
#     from scipy.interpolate import interp1d
#     # Find all peaks
#     peaks, _ = find_peaks(y)
#     if len(peaks) == 0:
#         raise ValueError("No peaks found in the data.")
#
#     # Find the max peak
#     max_peak_index = peaks[np.argmax(y[peaks])]
#     peak_x = x[max_peak_index]
#     peak_y = y[max_peak_index]
#     
#     # Half maximum
#     half_max = peak_y / 2.0
#
#     # Interpolation for more accurate crossing points
#     interp = interp1d(x, y - half_max, kind='linear', bounds_error=False, fill_value='extrapolate')
#
#     # Find where the curve crosses the half max
#     sign_changes = np.where(np.diff(np.sign(y - half_max)))[0]
#
#     # Find left and right crossing points around the peak
#     left = None
#     right = None
#     for idx in sign_changes:
#         if x[idx] < peak_x and x[idx+1] < peak_x:
#             left = (x[idx], x[idx+1])
#         elif x[idx] < peak_x and x[idx+1] >= peak_x:
#             left = (x[idx], x[idx+1])
#         elif x[idx] >= peak_x and x[idx+1] > peak_x:
#             right = (x[idx], x[idx+1])
#             break
#
#     if left is None or right is None:
#         raise ValueError("Unable to find FWHM crossing points.")
#
#     # Interpolated crossing x-values
#     # x_left = interp1d(x[left[0]:left[1]+1], y[left[0]:left[1]+1] - half_max)([0])[0]
#     # x_right = interp1d(x[right[0]:right[1]+1], y[right[0]:right[1]+1] - half_max)([0])[0]
#     x_left = left
#     x_right = right
#
#     fwhm = x_right - x_left
#     return fwhm, [half_max, half_max] , [x_right, x_left]
#
#
# def TCSPC_decay_rate_2(time,intensity, fit=2):
#     # Define the exponential decay function
#     def exponential_decay(t, I0, I1, tau, t0):
#         return I0 + I1 * np.exp(-(t - t0) / tau)
#
#     
#     def exponential_decay2(t, I0, I1, tau1, t1, I2, tau2, t2):
#         return I0 + I1 * np.exp(-(t - t1) / tau1) + I2 * np.exp(-(t - t2) / tau2)
#
#
#     index = np.argmax(intensity)#+6 # A few points afetr the peak
#     time = time[index:]
#     intensity = intensity[index:]#-min(intensity)
#
#     # if fit == 1:
#     #     p1 = (intensity.max(), 5)
#     #     popt, pcov = curve_fit(exponential_decay1, time, intensity, p0=p1)
#     #     print(popt, pcov)
#     # elif fit == 2:
#     #     p2 = (intensity.max()/3, 5, intensity.max()*2/3, 1)
#     #     popt, pcov = curve_fit(exponential_decay2, time, intensity, p0=p2)
#     #     print(popt, pcov)
#     # else: # This else block is commented out in the original
#     #     p3 = (intensity.max()*2/3, 1, intensity.max()*1/6, 5, intensity.max()*1/6, 10)
#     #     popt, pcov = curve_fit(exponential_decay3, time, intensity, p0=p3)
#     #     print(popt, pcov)
#
#     p2 = (intensity.min(), intensity.max(), 2.5, 2.0, intensity.max()/100, 0.1, 2.5)
#     popt2, pcov2 = curve_fit(exponential_decay2, time, intensity, p0=p2)
#     # print(popt2[0]/intensity.max(),popt2[1],popt2[2]/intensity.max(),popt2[3])#, pcov2)
#     logger.debug(f"TCSPC_decay_rate_2 popt: {popt2}")
#
#     # print(decay_rate+decay_rate2)
#
#     import matplotlib.pyplot as plt
#     # Plot the data and the fit
#     fig = plt.figure()
#     plt.plot(time, intensity, label='Data',linewidth=2 ,color='blue')
#     plt.plot(time, exponential_decay2(time, *p2), label='1 Exponential Fit', color='red')
#     plt.plot(time, exponential_decay2(time, *popt2), label='2 Exponential Fit', color='orange')
#     plt.xlabel('Time (ns)')
#     # plt.ylabel('Intensity (Counts)')
#     plt.legend()
#     plt.show()
#     return True, True #popt2[:-3], pcov2[:-3] 
#
#
#
# def TCSPC_decay_rate(time,intensity, fit=2):
#     # Define the exponential decay function
#     def exponential_decay(t, I0, I1, tau, t0):
#         return I0 + I1 * np.exp(-(t - t0) / tau)
#
#     index = np.argmax(intensity)#+10 # A few points afetr the peak
#     time = time[index:]
#     intensity = intensity[index:]#-min(intensity)
#
#
#     p1 = (intensity.min(), intensity.max()*1.5, 2.5, 2.0)
#     popt1, pcov1 = curve_fit(exponential_decay, time, intensity, p0=p1)
#
#
#
#
#     # Compute fitted y values
#     y_fit = exponential_decay(time, *popt1)
#
#     # Compute residuals
#     residuals = (intensity - y_fit)
#
#     # Compute chi-squared
#     chi_squared = np.std(residuals)
#
#     logger.debug(f"TCSPC_decay_rate Chi-squared: {chi_squared:.3f}")
#
#     # print(decay_rate+decay_rate2)
#
#     import matplotlib.pyplot as plt
#     # Plot the data and the fit
#     fig = plt.figure()
#     plt.plot(time, intensity, label='Data',linewidth=2 ,color='blue')
#     plt.plot(time, exponential_decay(time, *popt1), label='Exponential Fit', color='orange')
#     # plt.plot(time, exponential_decay(time, *p1), label='Exponential Fit', color='red')
#     plt.xlabel('Time (ns)')
#     plt.ylabel('Intensity (Counts)')
#     plt.legend()
#     plt.title(f'{chi_squared}')
#     # plt.show()
#     return popt1, pcov1 
#
#
# def electric_field_kV_per_cm(V):
#     """
#     Calculate electric field in kV/cm between IDE fingers.
#
#     Parameters:
#     V : float
#         Applied voltage in volts.
#
#     Returns:
#     E : float
#         Electric field in kV/cm.
#     """
#     gap_microns=50
#     return (V / gap_microns) * 10
#
#
#
#
# def refine_peak_positions(x, y, energy=True, window=5, resolution=1000):
#     """
#     Refines peak positions using cubic spline interpolation.
#     
#     Parameters:
#         x (np.array): x-axis data (e.g., energy or voltage)
#         y (np.array): y-axis data (e.g., electroabsorption)
#         peak_indices (array-like): indices of rough peaks (e.g., from find_peaks)
#         window (int): number of points to include on each side of peak
#         resolution (int): number of interpolated points within window
#
#     Returns:
#         List of (x_peak_refined, y_peak_refined)
#     """
#     # If energy, then back to wavelength since we need even spacing in wavelength
#     if energy:
#         x = 1239.84193/x
#
#     pos_peak_indices, _ = find_peaks(y, width=3)
#     neg_peak_indices, _ = find_peaks(-y, width=3)
#     
#     refined_peaks_x = []
#     refined_peaks_y = []
#     
#     x = np.asarray(x)
#     y = np.asarray(y)
#
#     for i in pos_peak_indices:
#         if i < window or i + window >= len(x):
#             continue  # skip edge cases
#
#         x_win = x[i - window : i + window + 1]
#         y_win = y[i - window : i + window + 1]
#
#         spline = CubicSpline(x_win, y_win)
#         x_dense = np.linspace(x_win[0], x_win[-1], resolution)
#         y_dense = spline(x_dense)
#
#         idx_max = np.argmax(y_dense)  # use abs if you want both pos/neg peaks
#         refined_peaks_x.append(x_dense[idx_max])
#         refined_peaks_y.append(y_dense[idx_max])
#
#     for i in neg_peak_indices:
#         if i < window or i + window >= len(x):
#             continue  # skip edge cases
#
#         x_win = x[i - window : i + window + 1]
#         y_win = -y[i - window : i + window + 1]
#
#         spline = CubicSpline(x_win, y_win)
#         x_dense = np.linspace(x_win[0], x_win[-1], resolution)
#         y_dense = spline(x_dense)
#
#         idx_max = np.argmax(y_dense)  # use abs if you want both pos/neg peaks
#         refined_peaks_x.append(x_dense[idx_max])
#         refined_peaks_y.append(-y_dense[idx_max])
#
#     refined_peaks_x = np.array(refined_peaks_x)
#     refined_peaks_y = np.array(refined_peaks_y)
#
#     sorted_indices = np.argsort(refined_peaks_x)
#     x_sorted = refined_peaks_x[sorted_indices]
#     y_sorted = refined_peaks_y[sorted_indices]
#
#     if energy:
#         x_sorted = 1239.84193/x_sorted  # Convert back to energy
#
#
#     return x_sorted, y_sorted
#
#
#
#
#
# def match_peaks_across_curves(peak_sets, max_distance=0.05):
#     """
#     Match peaks across multiple curves by proximity in x.
#
#     Parameters:
#         peak_sets: list of np.array, each containing peak x-positions for one curve
#         max_distance: max allowed difference between peaks to be considered a match
#
#     Returns:
#         matches: list of lists of matched peak x-positions, one per curve
#                  e.g. [[1.01, 1.03, 1.00], [1.52, 1.53, 1.54]]
#                  where each sublist is a group of matched peaks across curves
#     """
#     reference = peak_sets[0]
#     num_curves = len(peak_sets)
#     matches = []
#
#     for xi in reference:
#         group = [xi]  # start with reference peak
#         valid = True
#
#         for k in range(1, num_curves):
#             xk = peak_sets[k]
#             diffs = np.abs(xk - xi)
#             if len(diffs) == 0 or np.min(diffs) > max_distance:
#                 valid = False
#                 break
#             closest = xk[np.argmin(diffs)]
#             group.append(closest)
#
#         if valid:
#             matches.append(group)
#
#     return matches
#
#
#
#
# def select_and_find_nearby_peaks(x_datasets, y_datasets, num_peaks=None, search_window=0.2, peak_type="both"):
#     """
#     User selects approximate peak locations on a plot.
#     The function finds the nearest local peak (max or min) in each dataset near each click.
#
#     Parameters:
#         x_datasets: list of np.array — one for each curve
#         y_datasets: list of np.array — one for each curve
#         num_peaks: int or None — how many peaks to select (clicks)
#         search_window: float — x-range to search around each click (in x-units)
#         peak_type: 'max', 'min', or 'both'
#
#     Returns:
#         selected_x: list of clicked x-values
#         refined_x_groups: list of lists of actual peak x-values (one per dataset, per peak)
#         matched_y_groups: list of lists of actual peak y-values (same shape)
#     """
#     import matplotlib.pyplot as plt
#     # Plot all datasets
#     for x, y in zip(x_datasets, y_datasets):
#         plt.plot(x, y)
#     plt.title("Click on 6 approximate peak positions")
#     plt.xlabel("x")
#     plt.ylabel("y")
#     plt.grid(True)
#
#     # Collect click input
#     if num_peaks is None:
#         print("Click on peaks, then close the window when done.")
#         clicks = plt.ginput(n=-1, timeout=0)
#         print("Clicked positions:", clicks)
#     else:
#         print(f"Click on {num_peaks} peaks.")
#         clicks = plt.ginput(n=num_peaks, timeout=0)
#
#     plt.close()
#
#     selected_x = [pt[0] for pt in clicks]
#     refined_x_groups = []
#     matched_y_groups = []
#
#     for sel_x in selected_x:
#         refined_x = []
#         matched_y = []
#
#         for x, y in zip(x_datasets, y_datasets):
#             # Find indices within the search window
#             mask = (x >= sel_x - search_window/2) & (x <= sel_x + search_window/2)
#             if not np.any(mask):
#                 refined_x.append(np.nan)
#                 matched_y.append(np.nan)
#                 continue
#
#             x_win = x[mask]
#             y_win = y[mask]
#
#             # print(f"x range: {sel_x - search_window/2} to {sel_x + search_window/2}, points found: {len(x_win)}")
#
#             # Determine peaks (max or min)
#             peak_indices = []
#             if peak_type in ['max', 'both']:
#                 peaks, _ = find_peaks(y_win)
#                 peak_indices.extend(peaks)
#             if peak_type in ['min', 'both']:
#                 inv_peaks, _ = find_peaks(-y_win)
#                 peak_indices.extend(inv_peaks)
#
#             if peak_indices:
#                 # Choose the peak closest to clicked x
#                 peak_xs = x_win[peak_indices]
#                 closest_idx = np.argmin(np.abs(peak_xs - sel_x))
#                 true_idx = peak_indices[closest_idx]
#                 refined_x.append(x_win[true_idx])
#                 matched_y.append(y_win[true_idx])
#             else:
#                 # No peak found
#                 refined_x.append(np.nan)
#                 matched_y.append(np.nan)
#
#         refined_x_groups.append(refined_x)
#         matched_y_groups.append(matched_y)
#
#     return selected_x, refined_x_groups, matched_y_groups