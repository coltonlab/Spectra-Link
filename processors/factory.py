"""Technique name -> processor lookup.

Lookup is by exact technique name (case and surrounding spaces ignored), never
by substring, and never falls back to absorbance: an unknown or unsupported
technique raises an error the user sees.
"""
from utils.app_logger import logger # Import the global logger


class UnknownTechniqueError(ValueError):
    """The experiment's technique has no processor."""


class UnsupportedTechniqueError(UnknownTechniqueError):
    """The technique is declared in the app but cannot be processed yet."""


# Technique names exactly as in config.techniques.TECHNIQUE_CONFIG.
_PROCESSORS = {
    "Absorption": ("processors.abs_processor", "ABSProcessor"),
    "ABS Temp Series": ("processors.abs_temp_processor", "ABSTempProcessor"),
    "EA Voltage Series": ("processors.ea_processor", "EAProcessor"),
    "EA Temp Series": ("processors.ea_temp_processor", "EATempProcessor"),
    "Circular Dichroism (CD)": ("processors.cd_processor", "CDProcessor"),
    "CD Series": ("processors.cd_series_processor", "CDSeriesProcessor"),
    "Impedance Calibration": ("processors.impedance_calibration_processor", "ImpedanceCalibrationProcessor"),
}

# Declared in TECHNIQUE_CONFIG (users can create them) but not implemented.
_UNSUPPORTED = ("Photoluminescence (PL)",)


def _norm(name: str) -> str:
    return name.strip().casefold()


def get_processor(tech: str, parent_window):
    """Instantiate the processor for technique ``tech``.

    Raises UnknownTechniqueError for an empty or unknown name and
    UnsupportedTechniqueError for a declared technique with no processor.
    """
    if not tech or not str(tech).strip():
        raise UnknownTechniqueError("This experiment has no technique set, so it cannot be processed.")

    key = _norm(str(tech))
    if key in {_norm(name) for name in _UNSUPPORTED}:
        raise UnsupportedTechniqueError(
            f"'{tech}' is not supported yet: Spectra-Link cannot process or plot it."
        )

    for name, (module_path, class_name) in _PROCESSORS.items():
        if _norm(name) == key:
            module = __import__(module_path, fromlist=[class_name])
            return getattr(module, class_name)(parent_window)

    logger.error(f"Unknown technique '{tech}'.")
    raise UnknownTechniqueError(
        f"Unknown technique '{tech}'. Known techniques: {', '.join(_PROCESSORS)}."
    )
