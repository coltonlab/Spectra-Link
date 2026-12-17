from types import SimpleNamespace

import numpy as np
from matplotlib.figure import Figure

from config.techniques import TECHNIQUE_CONFIG
from processors.abs_processor import ABSProcessor
from processors.cd_processor import CDProcessor
from processors.factory import get_processor
import processors.public.colton_math_functions as cmf


def expected_gcd(x_ac, v_dc, v_trans, v_blank):
    """g = ΔA / A by hand, for the default setup (√2 RMS, π/√2 chopped DC, PEM 0.383 waves).

    ΔA = c_ac·X / (ln10·J1(2π·0.383)·c_dc·V) = (2/π)·X / (2.302585·0.5187942·V); the
    32982.1 mdeg/OD constant cancels. A = -log10(V_trans / V_blank).
    """
    delta_a = (2 / np.pi) * x_ac / (2.302585093 * 0.5187942106 * v_dc)
    return delta_a / -np.log10(v_trans / v_blank)


def test_cd_scan_types_and_factory_use_cd_processor():
    config = TECHNIQUE_CONFIG["Circular Dichroism (CD)"]

    assert config["scan_types"] == ["Trans", "CD", "Blank", "None"]
    assert config["json_key_map"]["Trans"] == "trans_file"
    assert config["json_key_map"]["CD"] == "cd_file"
    assert config["json_key_map"]["Blank"] == "blank_file"
    assert config["local_param"] is None
    assert isinstance(get_processor("Circular Dichroism (CD)", SimpleNamespace()), CDProcessor)
    assert "flip_sign" in config["analysis_options"]


def test_cd_processor_uses_transmittance_and_phased_cd_with_wavelength_alignment():
    processor = CDProcessor.__new__(CDProcessor)
    processor.data_path = None
    trans_wavelengths = np.array([400.0, 600.0])
    cd_wavelengths = np.array([400.0, 500.0])
    calls = []

    def load_raw_data(path, priority=None):
        calls.append((path, priority))
        if path == "trans.csv":
            return trans_wavelengths, np.array([2.0, 6.0])
        return cd_wavelengths, np.array([0.2, 0.4])

    processor.load_raw_data = load_raw_data
    traces = processor._load_traces(
        {"data_files": {"trans_file": "trans.csv", "cd_file": "cd.csv"}}
    )

    expected = cmf.circular_dichrosim(
        np.array([0.2, 0.4]),
        np.array([2.0, 4.0]),
    )
    assert [call[0] for call in calls] == ["trans.csv", "cd.csv"]
    assert calls[0][1][0] == "R (V)"
    assert calls[1][1][0] == "X (V) Phased"
    np.testing.assert_array_equal(traces[0]["wavelengths"], cd_wavelengths)
    np.testing.assert_allclose(traces[0]["cd"], expected)


def test_cd_processor_calculates_gcd_from_blank_absorbance():
    processor = CDProcessor.__new__(CDProcessor)
    processor.data_path = None
    trans_wavelengths = np.array([400.0, 600.0])
    cd_wavelengths = np.array([400.0, 500.0])

    def load_raw_data(path, priority=None):
        if path == "trans.csv":
            return trans_wavelengths, np.array([2.0, 6.0])
        if path == "blank.csv":
            return trans_wavelengths, np.array([4.0, 8.0])
        return cd_wavelengths, np.array([0.2, 0.4])

    processor.load_raw_data = load_raw_data
    traces = processor._load_traces(
        {
            "data_files": {
                "trans_file": "trans.csv",
                "cd_file": "cd.csv",
                "blank_file": "blank.csv",
            }
        },
        settings={"show_gcd": True},
    )

    # 400 nm: X = 0.2, V = 2, A = -log10(2/4); 500 nm: X = 0.4, V = 4 (interpolated),
    # A = -log10(4/6). g = 0.177035 and 0.302644.
    expected = expected_gcd(np.array([0.2, 0.4]), np.array([2.0, 4.0]), np.array([2.0, 4.0]), np.array([4.0, 6.0]))
    np.testing.assert_allclose(expected, [0.177035, 0.302644], rtol=2e-6)
    np.testing.assert_allclose(traces[0]["cd"], expected, rtol=1e-9)


def test_cd_processor_requires_blank_when_gcd_is_enabled():
    processor = CDProcessor.__new__(CDProcessor)
    processor.data_path = None
    processor.load_raw_data = lambda path, priority=None: {
        "trans.csv": (np.array([400.0]), np.array([2.0])),
        "cd.csv": (np.array([400.0]), np.array([0.2])),
    }.get(path, (None, None))

    assert processor._load_traces(
        {
            "data_files": {
                "trans_file": "trans.csv",
                "cd_file": "cd.csv",
            }
        },
        settings={"show_gcd": True},
    ) == []


def test_cd_formula_hand_value():
    # θ = K·√2·X / (ln10·J1(2π·0.383)·(π/√2)·V) with X/V = ±0.05:
    # 32982.10195·1.414214·0.05 / (2.302585·0.5187942·2.221441) = 878.8558 mdeg
    ac = np.array([0.1, -0.2])
    dc = np.array([2.0, 4.0])

    np.testing.assert_allclose(
        cmf.circular_dichrosim(ac, dc),
        np.array([878.855849, -878.855849]),
        rtol=1e-9,
    )


def test_cd_processor_draws_calculated_trace_in_interactive_figure():
    processor = CDProcessor.__new__(CDProcessor)
    processor.data_path = None
    data = {
        "analysis_settings": {
            "show_title": False,
            "min_wavelength": 300.0,
            "max_wavelength": 700.0,
        }
    }
    processor.get_json_data = lambda path=None: data
    processor._load_traces = lambda json_data, json_path=None, settings=None: [{
        "wavelengths": np.array([400.0, 500.0, 600.0]),
        "cd": np.array([1.0, -2.0, 1.0]),
        "label": "sample",
    }]
    figure = Figure()

    assert processor.generate_plot(figure)

    axis = figure.axes[0]
    assert axis.get_ylabel() == "Circular Dichroism (mdeg)"
    assert len(axis.lines) == 1
    np.testing.assert_array_equal(axis.lines[0].get_ydata(), [1.0, -2.0, 1.0])


def test_cd_trace_processing_matches_abs_analysis_options():
    wavelengths = np.array([300.0, 400.0, 500.0, 600.0])
    values = np.array([1.0, -2.0, 3.0, -4.0])
    settings = {
        "min_wavelength": 350.0,
        "max_wavelength": 550.0,
        "normalize_to_peak": True,
        "scaling_factor": 2.0,
        "convert_to_ev": True,
    }

    cd_x, cd_y = CDProcessor.__new__(CDProcessor)._process_trace(
        wavelengths, values, settings, 0
    )
    abs_x, abs_y = ABSProcessor.__new__(ABSProcessor)._process_trace(
        wavelengths, values, settings, 0
    )

    np.testing.assert_array_equal(cd_x, abs_x)
    np.testing.assert_array_equal(cd_y, abs_y)


def test_cd_trace_processing_flips_sign_when_enabled():
    wavelengths = np.array([400.0, 500.0, 600.0])
    values = np.array([1.0, -2.0, 3.0])

    _, flipped = CDProcessor.__new__(CDProcessor)._process_trace(
        wavelengths, values, {"flip_sign": True}, 0
    )
    _, unchanged = CDProcessor.__new__(CDProcessor)._process_trace(
        wavelengths, values, {}, 0
    )

    np.testing.assert_array_equal(flipped, -values)
    np.testing.assert_array_equal(unchanged, values)
