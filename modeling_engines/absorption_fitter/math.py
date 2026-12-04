import numpy as np


def gaussian(x, amp, cen, wid):
    return amp * np.exp(-((x - cen) ** 2) / (2 * wid ** 2))


def lorentzian(x, amp, cen, wid):
    return (amp * wid**2) / ((x - cen)**2 + wid**2)


def pseudo_voigt(x, amp, cen, wid, eta):
    return eta * lorentzian(x, amp, cen, wid) + (1 - eta) * gaussian(x, amp, cen, wid)


def asymmetric_exciton(x, amp, cen, wid, eta, eu):
    eu = max(eu, 1e-5)
    core = pseudo_voigt(x, amp, cen, wid, eta)
    tail = amp * np.exp((x - cen) / eu)
    return np.where(x >= cen, core, np.maximum(core, tail))


def linear_bg(x, m, b):
    return m * x + b


def sigmoid_step(x, amp, eg, dx):
    dx = max(dx, 1e-5)
    return amp / (1.0 + np.exp(-(x - eg) / dx))


def evaluate_total_model(x, params):
    p1_on, a1, c1, w1, e1, eu1, p2_on, a2, c2, w2, e2, eu2, m, b, bg_amp, eg, dx = params
    y = np.zeros_like(x, dtype=float)
    if p1_on:
        y += asymmetric_exciton(x, a1, c1, w1, e1, eu1)
    if p2_on:
        y += asymmetric_exciton(x, a2, c2, w2, e2, eu2)
    y += linear_bg(x, m, b)
    y += sigmoid_step(x, bg_amp, eg, dx)
    return y
