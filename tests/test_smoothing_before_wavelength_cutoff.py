import numpy as np
import pytest
from scipy.signal import savgol_filter

from processors.abs_processor import ABSProcessor
from processors.abs_temp_processor import ABSTempProcessor
from processors.ea_processor import EAProcessor
from processors.ea_temp_processor import EATempProcessor


@pytest.mark.parametrize(
    ("processor_type", "signal_name"),
    [
        (ABSProcessor, "absorbance"),
        (ABSTempProcessor, "absorbance"),
        (EAProcessor, "ea"),
        (EATempProcessor, "ea"),
    ],
)
def test_smoothing_uses_samples_outside_wavelength_cutoff(processor_type, signal_name):
    processor = processor_type.__new__(processor_type)
    wavelengths = np.arange(30, dtype=float)
    signal = np.sin(wavelengths / 2)
    signal[9] += 10
    settings = {
        "smooth_data": True,
        "smooth_window": 11,
        "smooth_poly": 3,
        "min_wavelength": 10,
        "max_wavelength": 20,
    }

    _, processed = processor._process_trace(wavelengths, signal, settings, 0)

    expected = savgol_filter(signal, window_length=11, polyorder=3)[10:21]
    np.testing.assert_allclose(processed, expected)
