"""Absorption and ABS Temp Series: A = -log10(V_sample / V_blank) in OD.

Both use the lock-in magnitude R of the sample and blank scans (as 1.x did),
with the blank interpolated onto each sample's wavelengths.
"""

from __future__ import annotations

from spectralink.core import conventions as conv
from spectralink.core.errors import ProcessingError
from spectralink.processing.steps.signals import absorbance
from spectralink.techniques.base import Technique, TechniqueResult, labelled, series_entries
from spectralink.techniques.registry import register_technique


def _blank(technique: Technique, what: str):
    ref = technique.experiment.data_files.get("blank_file")
    if not ref:
        raise ProcessingError(
            f"{what} needs a blank (I0) scan: without one, -log10(V) depends on the detector gain "
            "and is not an absorbance. Add a blank file to the experiment."
        )
    return technique.dc_signal(technique.scan(ref, "blank"))


@register_technique
class Absorption(Technique):
    id = "absorption"
    name = "Absorption"
    y_quantity, y_unit = "absorbance", "OD"
    offset_step = 0.15
    can_flip = False

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        files = self.experiment.data_files
        if not files.get("sample_file"):
            raise ProcessingError("Absorption needs a sample file; the experiment has none.")
        label = (self.settings.get("legend_label") or "").strip() or self.experiment.sample_name
        sample = self.dc_signal(self.scan(files["sample_file"], "sample"))
        trace = absorbance(sample, _blank(self, "Absorption"), "(Absorption)")
        return TechniqueResult(self.name, (labelled(trace, label),), settings=self.settings)


@register_technique
class AbsTempSeries(Technique):
    id = "abs_temp_series"
    name = "ABS Temp Series"
    y_quantity, y_unit = "absorbance", "OD"
    offset_step = 0.15
    can_flip = False

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        blank = _blank(self, "ABS Temp Series")
        entries = series_entries(self.experiment.data_files, "temperature_scans", "sample_scans")
        if not entries:
            raise ProcessingError("ABS Temp Series has no temperature scans and no sample file.")
        base = (self.settings.get("legend_label") or "").strip()
        traces = []
        for entry in entries:
            temp = entry.get("temperature", 0)
            if base:
                label = f"{base} ({temp} K)" if len(entries) > 1 and temp else base
            else:
                label = f"{temp} K" if temp else "Sample"
            sample = self.dc_signal(self.scan(entry.get("file"), f"{label} sample"))
            trace = absorbance(sample, blank, f"(ABS Temp Series, {temp} K)")
            traces.append(labelled(trace, label, temp))
        return TechniqueResult(self.name, traces, settings=self.settings)
