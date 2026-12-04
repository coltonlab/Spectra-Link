import numpy as np
from scipy.special import erf


def gaussian(x, amp, cen, wid):
    return amp * np.exp(-((x - cen) ** 2) / (2 * wid ** 2))


def lorentzian(x, amp, cen, wid):
    return (amp * wid**2) / ((x - cen)**2 + wid**2)


def pseudo_voigt(x, amp, cen, wid, eta):
    return eta * lorentzian(x, amp, cen, wid) + (1 - eta) * gaussian(x, amp, cen, wid)


def asymmetric_exciton(x, amp, cen, wid, eta, asym):
    x = np.asarray(x, dtype=float)
    wid = max(float(wid), 1e-6)

    z = (x - cen) / wid
    g = np.exp(-0.5 * z**2)
    l = 1.0 / (1.0 + z**2)
    core = eta * l + (1 - eta) * g

    alpha = asym * 10.0
    skew = 0.5 * (1.0 + erf(alpha * z / np.sqrt(2)))

    return 2.0 * amp * core * skew


def linear_bg(x, m, b):
    return m * x + b


def sigmoid_step(x, amp, eg, dx):
    dx = max(dx, 1e-5)
    return amp / (1.0 + np.exp(-(x - eg) / dx))


def normalize_section_counts(bandgap_count, exciton_count):
    return max(0, int(bandgap_count)), max(0, int(exciton_count))


def evaluate_total_model(x, params):
    if isinstance(params, dict):
        x_arr = np.asarray(x, dtype=float)
        y = np.zeros_like(x_arr, dtype=float)

        for section in params.get("bandgaps", []):
            if not section.get("enabled", True):
                continue
            y += linear_bg(x_arr, float(section.get("m", 0.0)), float(section.get("b", 0.0)))
            y += sigmoid_step(x_arr, float(section.get("amp", 0.0)), float(section.get("eg", 0.0)), float(section.get("dx", 0.01)))

        for section in params.get("excitons", []):
            if not section.get("enabled", True):
                continue
            y += asymmetric_exciton(
                x_arr,
                float(section.get("amp", 0.0)),
                float(section.get("cen", 0.0)),
                float(section.get("wid", 0.01)),
                float(section.get("eta", 0.5)),
                float(section.get("asym", 0.5)),
            )
        return y

    p1_on, a1, c1, w1, e1, eu1, p2_on, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx = params
    y = np.zeros_like(x, dtype=float)
    if p1_on:
        y += asymmetric_exciton(x, a1, c1, w1, e1, eu1)
    if p2_on:
        y += asymmetric_exciton(x, a2, c2, w2, e2, eu2)
    y += linear_bg(x, m, b)
    y += sigmoid_step(x, bg_amp, eg, dx)
    return y
