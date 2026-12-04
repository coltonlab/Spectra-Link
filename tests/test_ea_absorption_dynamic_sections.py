import numpy as np

from modeling_engines.ea_absorption_fitter_dashboard import (
    normalize_section_counts,
    evaluate_total_model,
)


def test_normalize_section_counts_clamps_invalid_values():
    assert normalize_section_counts(-1, 3) == (0, 3)
    assert normalize_section_counts(2, -4) == (2, 0)
    assert normalize_section_counts(5, 7) == (5, 7)


def test_evaluate_total_model_accepts_multiple_sections():
    x = np.linspace(1.5, 3.5, 50)
    params = {
        "bandgaps": [
            {"enabled": True, "m": 0.0, "b": 0.0, "amp": 1.0, "eg": 2.5, "dx": 0.05},
            {"enabled": False, "m": 0.0, "b": 0.0, "amp": 1.0, "eg": 2.7, "dx": 0.05},
        ],
        "excitons": [
            {"enabled": True, "amp": 2.0, "cen": 2.3, "wid": 0.05, "eta": 0.5, "eu": 0.02},
            {"enabled": True, "amp": 1.5, "cen": 2.8, "wid": 0.04, "eta": 0.5, "eu": 0.03},
        ],
    }

    y = evaluate_total_model(x, params)

    assert y.shape == x.shape
    assert np.all(np.isfinite(y))
    assert np.max(y) > 0
