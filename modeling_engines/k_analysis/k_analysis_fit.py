import numpy as np
from scipy.optimize import curve_fit


def calculate_v_off(v_on, delta_v):
    """Return the baseline voltage with the lower absolute magnitude."""
    v_on = float(v_on)
    delta_v = abs(float(delta_v))

    candidates = (v_on - delta_v, v_on + delta_v)
    return min(candidates, key=lambda voltage: abs(voltage))


def calculate_delta_v_squared(v_on, delta_v):
    """Calculate V_on**2 - V_off**2 for an applied/baseline voltage pair."""
    v_off = calculate_v_off(v_on, delta_v)
    return float(v_on**2 - v_off**2)


def calculate_V_off(V_on, delta_V):
    """Camel-case compatibility alias for calculate_v_off."""
    return calculate_v_off(V_on, delta_V)


def calculate_delta_V_squared(V_on, delta_V):
    """Camel-case compatibility alias for calculate_delta_v_squared."""
    return calculate_delta_v_squared(V_on, delta_V)


def baseline_power_law(V_on, K, n, V_off):
    """Signal = K * (V_on**n - V_off**n)."""
    V_on = np.asarray(V_on, dtype=float)
    V_off = float(V_off)
    def signed_power(voltage):
        voltage = np.asarray(voltage, dtype=float)
        return np.sign(voltage) * np.power(np.abs(voltage), n)

    return K * (signed_power(V_on) - signed_power(V_off))


def fit_baseline_power_law(V_on, amplitudes, V_off, equal_weights=False):
    V_on = np.asarray(V_on, dtype=float)
    amplitudes = np.asarray(amplitudes, dtype=float)
    V_off = float(V_off)

    mask = (
        np.isfinite(V_on)
        & np.isfinite(amplitudes)
        & (V_on >= 0)
        & (V_on > V_off)
        & (amplitudes > 0)
    )
    V_on = V_on[mask]
    amplitudes = amplitudes[mask]
    if len(V_on) < 3:
        raise ValueError("At least three positive data points are required for a stable power-law fit.")

    order = np.argsort(V_on)
    V_on = V_on[order]
    amplitudes = amplitudes[order]
    differences = np.power(V_on, 2) - np.power(V_off, 2)
    positive = differences > 0
    K_guess = np.max(amplitudes[positive] / differences[positive]) if np.any(positive) else 1e-6

    weights = None if equal_weights else 1.0 / np.maximum(amplitudes, 1e-12)
    parameters, covariance = curve_fit(
        lambda voltage, K, n: baseline_power_law(voltage, K, n, V_off),
        V_on,
        amplitudes,
        p0=(K_guess, 2.0),
        bounds=((0.0, 0.1), (np.inf, 10.0)),
        sigma=weights,
        absolute_sigma=False,
        maxfev=10000,
    )
    K, n = parameters
    fitted = baseline_power_law(V_on, K, n, V_off)
    residuals = amplitudes - fitted
    n_error = float(np.sqrt(max(covariance[1, 1], 0.0))) if covariance is not None else np.nan

    return {
        "K": float(K),
        "n": float(n),
        "n_error": n_error,
        "fitted_amplitudes": fitted,
        "studentized_res": residuals,
        "covariance": covariance,
        "V_off": V_off,
    }


def power_law(voltages, a, b):
    return a * np.power(voltages, b)


def pade_model(V, A, B):
    voltage_squared = np.asarray(V, dtype=float) ** 2
    return (A * voltage_squared) / (1.0 + B * voltage_squared)


def pade_approximation(voltages, A, B):
    return pade_model(voltages, A, B)


def fit_pade_approximation(electric_fields, amplitudes, equal_weights=False):
    electric_fields = np.asarray(electric_fields, dtype=float)
    amplitudes = np.asarray(amplitudes, dtype=float)

    mask = (
        np.isfinite(electric_fields)
        & np.isfinite(amplitudes)
        & (electric_fields > 0)
        & (amplitudes > 0)
    )
    electric_fields = electric_fields[mask]
    amplitudes = amplitudes[mask]

    if len(electric_fields) < 3:
        raise ValueError("At least three positive data points are required for a stable Pade fit.")

    order = np.argsort(electric_fields)
    inverse_order = np.argsort(order)
    electric_fields = electric_fields[order]
    amplitudes = amplitudes[order]
    field_squared = electric_fields ** 2
    initial_A = amplitudes[0] / field_squared[0]
    parameters, covariance = curve_fit(
        pade_model,
        electric_fields,
        amplitudes,
        p0=(initial_A, 1e-7),
        bounds=(0.0, np.inf),
        x_scale="jac",
        maxfev=10000,
    )
    A, B = parameters
    fitted_amplitudes = pade_model(electric_fields, A, B)

    denominator = 1.0 + B * field_squared
    jacobian = np.column_stack(
        (
            field_squared / denominator,
            -A * field_squared ** 2 / denominator ** 2,
        )
    )
    q_matrix, _ = np.linalg.qr(jacobian, mode="reduced")
    leverage = np.sum(q_matrix ** 2, axis=1)
    residuals = amplitudes - fitted_amplitudes
    residual_scale = np.sqrt(
        np.sum(residuals**2)
        / (len(amplitudes) - 2)
        * np.maximum(1.0 - leverage, 0.0)
    )
    residual_scale = np.where(residual_scale == 0, 1e-10, residual_scale)

    return {
        "A": float(A),
        "B": float(B),
        "fitted_amplitudes": fitted_amplitudes[inverse_order],
        "studentized_res": (residuals / residual_scale)[inverse_order],
        "covariance": covariance,
    }


def _compute_weighted_studentized_residuals(voltages, amplitudes, equal_weights=False):
    """Calculates internally studentized residuals, weighted slope (k), 

    intercept, and the standard error of the slope for a log-log fit.
    By default, weights are based on squared linear amplitudes (w = Amp^2).
    """
    # 1. Transform coordinates to the log domain
    x = np.log10(voltages)
    y = np.log10(amplitudes)
    n = len(x)
    p = 2  # Number of parameters (slope and intercept)
    if np.ptp(x) == 0:
        # Every voltage/field is the same, so the slope k is undefined
        # (X^T W X is singular). Fail loudly instead of returning NaN.
        raise ValueError(
            "Power-law fit is undefined: the voltages/fields do not span a range "
            "(X^T W X is singular)."
        )

    # 2. Use unit weights on request; otherwise weight by squared amplitudes.
    weights = np.ones_like(amplitudes) if equal_weights else amplitudes ** 2
    
    # 3. Perform Weighted Linear Regression in the log-log domain
    slope, intercept = np.polyfit(x, y, 1, w=np.sqrt(weights))
    y_pred = slope * x + intercept
    raw_residuals = y - y_pred
    
    # 4. Calculate Weighted Design Matrix components for Error and Leverage
    W = np.diag(weights)
    X = np.column_stack((np.ones(n), x))  # Design matrix
    
    try:
        # Covariance matrix calculation: (X^T * W * X)^-1
        xt_w_x_inv = np.linalg.inv(np.dot(np.dot(X.T, W), X))
    except np.linalg.LinAlgError as exc:
        # X^T W X is singular only when every log10(voltage) is the same,
        # in which case the slope k is undefined. Fail loudly.
        raise ValueError(
            "Power-law fit is undefined: the voltages/fields do not span a range "
            "(X^T W X is singular)."
        ) from exc

    # Calculate Weighted Mean Squared Error (MSE)
    weighted_rss = np.sum(weights * (raw_residuals ** 2))
    mse_weighted = weighted_rss / (n - p)

    # Parameter variances are the diagonal of (MSE * Covariance Matrix)
    param_cov = mse_weighted * xt_w_x_inv
    slope_err = np.sqrt(param_cov[1, 1])  # Standard error of the slope (k)

    # Leverage extraction for studentized residuals
    hat_matrix = np.dot(np.dot(np.dot(X, xt_w_x_inv), X.T), W)
    leverage = np.diag(hat_matrix)

    # 5. Compute Weighted (internally) Studentized Residuals
    denom = np.sqrt(mse_weighted * (1.0 - leverage) / weights)
    denom = np.where(denom == 0, 1e-10, denom)
    studentized_res = raw_residuals / denom

    # 6. Cook's distance: D_i = r_i^2 / p * h_i / (1 - h_i), with r_i the
    #    internally studentized residual and h_i the (weighted) leverage.
    one_minus_h = np.where(1.0 - leverage == 0, 1e-10, 1.0 - leverage)
    cooks_distance = (studentized_res ** 2 / p) * (leverage / one_minus_h)

    # Returns EVERYTHING you need for your UI text and plots
    return studentized_res, slope, intercept, slope_err, cooks_distance

def fit_power_law(voltages, amplitudes, p0=None, equal_weights=False):
    voltages = np.asarray(voltages, dtype=float)
    amplitudes = np.asarray(amplitudes, dtype=float)

    mask = np.isfinite(voltages) & np.isfinite(amplitudes) & (voltages > 0) & (amplitudes > 0)
    voltages = voltages[mask]
    amplitudes = amplitudes[mask]

    if len(voltages) < 3:
        raise ValueError("At least three positive data points are required for a stable power-law fit.")

    if p0 is None:
        a_guess = max(amplitudes) / max(voltages) ** 2
        p0 = [a_guess, 1.0]

    # Errors propagate to the caller (no silent NaN result); callers such as
    # k_analysis_analysis already catch and report fit failures.
    studentized_res, slope, intercept, slope_err, cooks_distance = (
        _compute_weighted_studentized_residuals(
            voltages, amplitudes, equal_weights=equal_weights
        )
    )
    return {
        "a": float(10**intercept),
        "k": float(slope),
        "k_error": float(slope_err),
        "fitted_amplitudes": 10**(intercept + slope * np.log10(voltages)),
        "studentized_res": studentized_res,
        "cooks_distance": cooks_distance,
        "covariance": None,
    }