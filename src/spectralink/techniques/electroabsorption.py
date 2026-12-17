"""EA Voltage Series and EA Temp Series: ΔA in mOD from a phased AC scan and a DC transmission.

The equation and its setup values are in core.conventions. The AC scan is
phased per file (the 1.x search) or, for EA Voltage Series with Phase Mode
"Per series", with one angle for all its regular scans. An Oscope file holds
every voltage; it is phased as a whole and split by voltage.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from spectralink.core import conventions as conv
from spectralink.core.errors import ProcessingError
from spectralink.processing.steps.phase import phase_edge_warning, phase_one, phase_together
from spectralink.processing.steps.signals import absorbance, electroabsorption, lock_in_signal
from spectralink.techniques.base import (
    Technique,
    TechniqueResult,
    file_ref,
    labelled,
    phase_mode,
    series_entries,
)
from spectralink.techniques.registry import register_technique

OSCOPE_SCAN_TYPE = "Voltage Series"


def guess_scan_type(entry: Mapping[str, Any], guesses: Mapping[str, tuple[str, ...]]):
    """The entry's scan type, or one guessed from its file name as 1.x did.

    guesses: type -> words; the first type with a word in the lower-case path
    wins. Returns (type or None, the warning if it was guessed).
    """
    stype = entry.get("type") or entry.get("scan_type")
    if stype:
        return stype, None
    ref = entry.get("file")
    if isinstance(ref, Mapping):
        ref = ref.get("path") or ref.get("file")
    if not ref:
        return None, None
    low = str(ref).lower()
    for kind, words in guesses.items():
        if any(w in low for w in words):
            return kind, f"Scan type of {ref} guessed from its name: {kind}. Set it in the experiment table."
    return None, None


@register_technique
class EAVoltageSeries(Technique):
    id = "ea_voltage_series"
    name = "EA Voltage Series"
    y_quantity, y_unit = "electroabsorption", "mOD"
    offset_step = 1.0

    def _label(self, entry: Mapping[str, Any], n_entries: int) -> str:
        base = (self.settings.get("legend_label") or "").strip()
        if base:
            if n_entries > 1:
                if "voltage" in entry:
                    return f"{base} ({entry['voltage']} V)"
                if "temperature" in entry:
                    return f"{base} ({entry['temperature']} K)"
            return base
        if "voltage" in entry:
            return f"{entry['voltage']} V"
        if "temperature" in entry:
            return f"{entry['temperature']} K"
        return "EA Trace"

    def _oscope_traces(self, entry, dc, setup) -> list:
        scan = self.scan(entry.get("file"), "Oscope voltage series")
        p = phase_one(*self.lock_in_xy(scan))  # one angle for the whole file
        volts = scan.column("series")
        base = (self.settings.get("legend_label") or "").strip()
        out = []
        for voltage in np.unique(volts[np.isfinite(volts)]):
            rows = volts == voltage
            voltage = float(voltage)
            ac = lock_in_signal(
                scan.x[rows],
                p.x[rows],
                p.y[rows],
                meta={"source": scan.source, "phase_angle_deg": p.angle_deg},
                provenance=scan.provenance().with_step(
                    "phase", {"mode": "Per file", "angle_deg": p.angle_deg, "series_value": voltage}
                ),
            )
            trace = electroabsorption(ac, dc, setup, f"(EA Voltage Series, {voltage:g} V)")
            label = f"{voltage:g} V" if not base else f"{base} ({voltage:g} V)"
            out.append(labelled(trace, label, voltage))
        return out

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        files = self.experiment.data_files
        if not files.get("transmission_file"):
            raise ProcessingError(
                "EA Voltage Series needs a transmission (DC) file; the experiment has none."
            )
        dc = self.dc_signal(self.scan(files["transmission_file"], "transmission (DC)"))
        entries = series_entries(files, "voltage_scans", "temperature_scans")
        if not entries:
            raise ProcessingError("EA Voltage Series has no voltage scans and no sample file.")
        mode = phase_mode(self.settings)

        series_phased = {}
        if mode == "Per series":
            refs = [
                file_ref(e.get("file"), "scan")
                for e in entries
                if e.get("scan_type") != OSCOPE_SCAN_TYPE and e.get("file")
            ]
            if refs:
                scans = [self.scan(r, "scan") for r in refs]
                xy = [self.lock_in_xy(s) for s in scans]
                phased = phase_together([x for x, _ in xy], [y for _, y in xy])
                series_phased = {r: (s, p) for r, s, p in zip(refs, scans, phased, strict=True)}

        traces, file_angles = [], {}
        for entry in entries:
            if entry.get("scan_type") == OSCOPE_SCAN_TYPE:
                traces += self._oscope_traces(entry, dc, setup)
                continue
            label = self._label(entry, len(entries))
            ref = file_ref(entry.get("file"), f"{label} scan")
            if ref in series_phased:
                scan, p = series_phased[ref]
                ac = self.ac_signal(scan, p, mode="Per series")
            else:
                ac = self.ac_signal(self.scan(ref, f"{label} scan"))
                file_angles[label] = ac.meta["phase_angle_deg"]
            trace = electroabsorption(ac, dc, setup, f"(EA, {label})")
            value = entry.get("voltage") or entry.get("temperature") or 0
            traces.append(labelled(trace, label, value))
        return TechniqueResult(self.name, traces, (phase_edge_warning(file_angles),), self.settings)


@register_technique
class EATempSeries(Technique):
    id = "ea_temp_series"
    name = "EA Temp Series"
    y_quantity, y_unit = "electroabsorption", "mOD"
    offset_step = 1.0
    GUESSES = {"Transmission": ("trans", "dc"), "Voltage": ("volt", "ac")}

    def traces(self, setup: conv.MeasurementSetup = conv.DEFAULT_SETUP) -> TechniqueResult:
        files = self.experiment.data_files
        entries = files.get("temperature_scans") or []
        if not entries:
            raise ProcessingError("EA Temp Series has no temperature scans.")
        warnings: list = []
        groups: dict[float, dict[str, Any]] = {}
        for entry in entries:
            try:
                temp = float(entry.get("temperature", 0))
            except (TypeError, ValueError):
                raise ProcessingError(
                    f"EA Temp Series: temperature {entry.get('temperature')!r} is not a number."
                ) from None
            stype, guessed = guess_scan_type(entry, self.GUESSES)
            warnings.append(guessed)
            if stype:
                groups.setdefault(temp, {})[stype] = entry.get("file")

        base = (self.settings.get("legend_label") or "").strip()
        traces, pairs = [], {}
        for temp in sorted(groups):
            ac_ref, dc_ref = groups[temp].get("Voltage"), groups[temp].get("Transmission")
            if not ac_ref or not dc_ref:
                warnings.append(
                    f"EA Temp Series: {temp} K left out, it needs a Voltage and a Transmission scan."
                )
                continue
            ac = self.ac_signal(self.scan(ac_ref, f"{temp} K voltage"))
            dc = self.dc_signal(self.scan(dc_ref, f"{temp} K transmission"))
            trace = electroabsorption(ac, dc, setup, f"(EA Temp Series, {temp} K)")
            if base:
                label = (f"{base} ({temp} K)" if temp else base) if len(groups) > 1 else base
            else:
                label = f"{temp} K"
            traces.append(labelled(trace, label, temp, phase_angle_deg=ac.meta["phase_angle_deg"]))
            pairs[temp] = dc

        warnings.append(phase_edge_warning({t.meta["label"]: t.meta["phase_angle_deg"] for t in traces}))

        if self.settings.get("overlay_absorption"):
            if not files.get("blank_file"):
                warnings.append("Absorption overlay needs a blank file; the experiment has none.")
            else:
                blank = self.dc_signal(self.scan(files["blank_file"], "blank"))
                traces = [
                    labelled(
                        t,
                        t.meta["label"],
                        t.meta["value"],
                        absorption=absorbance(
                            pairs[t.meta["value"]], blank, f"(EA Temp overlay, {t.meta['value']} K)"
                        ),
                    )
                    for t in traces
                ]
        return TechniqueResult(self.name, traces, warnings, self.settings)
