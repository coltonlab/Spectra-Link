"""Circular Dichroism (CD) and CD Series: θ in mdeg, or the dissymmetry factor g with show_gcd.

θ from the PEM-frequency lock-in X (phased per file) and the Trans scan's R;
g = θ / (K A) with A = -log10(V_trans / V_blank). Formulas: core.conventions.
"""

from __future__ import annotations

from typing import Any

from spectralink.core import conventions as conv
from spectralink.core.errors import ProcessingError
from spectralink.processing.steps.signals import circular_dichroism, dissymmetry_factor
from spectralink.techniques.base import Technique, TechniqueResult, labelled
from spectralink.techniques.electroabsorption import guess_scan_type
from spectralink.techniques.registry import register_technique


class _CDBase(Technique):
    y_quantity, y_unit = "circular dichroism", "mdeg"
    offset_step = 0.15

    def _blank(self):
        if not self.settings.get("show_gcd"):
            return None
        ref = self.experiment.data_files.get("blank_file")
        if not ref:
            raise ProcessingError("gCD needs a blank file (for the absorbance A); the experiment has none.")
        return self.dc_signal(self.scan(ref, "blank"))

    def _trace(self, cd_ref, trans_ref, blank, setup, context: str):
        trans = self.dc_signal(self.scan(trans_ref, "Trans (DC)"))
        ac = self.ac_signal(self.scan(cd_ref, "CD (AC)"))
        theta = circular_dichroism(ac, trans, setup, context)
        if blank is None:
            return theta
        return dissymmetry_factor(theta, trans, blank, setup, context.replace("(CD", "(gCD"))


@register_technique
class CircularDichroism(_CDBase):
    id = "circular_dichroism"
    name = "Circular Dichroism (CD)"
    aliases = ("CD",)

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        files = self.experiment.data_files
        trans_ref = files.get("trans_file") or files.get("transmission_file") or files.get("background_file")
        cd_ref = files.get("cd_file") or files.get("sample_file")
        if not trans_ref or not cd_ref:
            raise ProcessingError("Circular Dichroism needs a Trans (DC) file and a CD (AC) file.")
        label = (self.settings.get("legend_label") or "").strip() or self.experiment.sample_name
        trace = self._trace(cd_ref, trans_ref, self._blank(), setup, "(CD)")
        return TechniqueResult(self.name, (labelled(trace, label),), settings=self.settings)


@register_technique
class CDSeries(_CDBase):
    id = "cd_series"
    name = "CD Series"
    GUESSES = {"Trans": ("trans", "dc"), "CD": ("cd", "ac")}

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        entries = self.experiment.data_files.get("temperature_scans") or []
        if not entries:
            raise ProcessingError("CD Series has no temperature scans.")
        blank = self._blank()
        warnings: list = []
        groups: dict[float, dict[str, Any]] = {}
        for entry in entries:
            try:
                temp = float(entry.get("temperature", 0))
            except (TypeError, ValueError):
                raise ProcessingError(
                    f"CD Series: temperature {entry.get('temperature')!r} is not a number."
                ) from None
            stype, guessed = guess_scan_type(entry, self.GUESSES)
            warnings.append(guessed)
            if stype in ("Trans", "CD") and entry.get("file"):
                groups.setdefault(temp, {})[stype] = entry.get("file")

        base = (self.settings.get("legend_label") or "").strip()
        traces = []
        for temp in sorted(groups):
            trans_ref, cd_ref = groups[temp].get("Trans"), groups[temp].get("CD")
            if not trans_ref or not cd_ref:
                warnings.append(f"CD Series: {temp:g} K left out, it needs a Trans and a CD scan.")
                continue
            trace = self._trace(cd_ref, trans_ref, blank, setup, f"(CD Series, {temp:g} K)")
            label = f"{base} ({temp:g} K)" if base and len(groups) > 1 else (base or f"{temp:g} K")
            traces.append(labelled(trace, label, temp))
        return TechniqueResult(self.name, traces, warnings, self.settings)
