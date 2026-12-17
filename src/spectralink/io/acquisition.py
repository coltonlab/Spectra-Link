"""Acquisition settings recorded by the lab's LabVIEW scan program.

Every scan file ``<folder>/<name>.xls`` starts with a header written at scan
time, and the program also saves small settings files next to it in
``<folder>/Settings/``::

    <name>.xls.reader            "Dwell Time: 3.000000"
    <name>.xls.scanner           "Entrance slit (um): 300.000" / "Exit slit (um): ..."
    <name>.xls.xml.scanreader    LabVIEW cluster XML: Scanner, Scanner 2, Reader
                                 (each an enum: a list of <Choice> and the
                                 chosen index in <Val>)
    <name>.xls.xml               flattened LabVIEW objects (front-panel state)

The scan header looks like this (lines may be separated by CR only)::

    Comments:\t...
    Light Source:\t...
    Timestamp:\t1:02:55.653 PM 2/17/2026
    ==========
    Entrance slit: 300.000 um
    Exit slit: 300.000 um
    Stanford_Research_Systems,SR830,s/n83267,ver1.07
    Time constant: 1.000 s
    Frequency: 983.015 Hz
    reference mode: external
    sensitivity: 1.000E-6 V
    Phase: 0.000 degrees
    Dwell time:  3.000000s
    ==========
    Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)
    ... data ...
    ****
    1:02:55.657 PM 2/17/2026
    Scan 1 of 1 completed

This module reads the header, the footer and the three small settings files
into an ``AcquisitionSettings`` record, and ``suggest_measurement_setup``
turns the records of an experiment's scans into suggested ``MeasurementSetup``
values, each with its reason. Nothing here changes how data are processed;
the suggestions are for filling in the experiment table.

The ``.xls.xml`` file is not read: its flattened LabVIEW objects hold the
front panel's state, which can describe an earlier scan (one seen on
2026-02-17 carried another file's name and another lock-in's ID), so it is not
a reliable record of this scan.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from spectralink.core.conventions import DEFAULT_SETUP, MeasurementSetup
from spectralink.core.errors import ReaderError

#: Encoding of the scan program's text files (the XML spells "Digikröm" in Latin-1).
TEXT_ENCODING = "latin-1"

#: Suffixes of the settings files saved in <folder>/Settings/ for <name>.xls.
SETTINGS_SUFFIXES = {
    "reader": ".reader",
    "scanner": ".scanner",
    "scanreader": ".xml.scanreader",
}

_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?"
_UNIT_SCALE = {
    "s": 1.0,
    "ms": 1e-3,
    "us": 1e-6,
    "µs": 1e-6,
    "ks": 1e3,
    "hz": 1.0,
    "khz": 1e3,
    "mhz": 1e6,
    "v": 1.0,
    "mv": 1e-3,
    "uv": 1e-6,
    "µv": 1e-6,
    "nv": 1e-9,
    "a": 1.0,
    "ma": 1e-3,
    "ua": 1e-6,
    "µa": 1e-6,
    "na": 1e-9,
    "pa": 1e-12,
    "fa": 1e-15,
    "um": 1.0,
}


class AcquisitionSettingsError(ReaderError, ValueError):
    """A settings file or scan header could not be read as expected."""


@dataclass(frozen=True)
class LockInSettings:
    """One lock-in amplifier as the scan header records it.

    Units: time constant in s, reference frequency in Hz, phase in degrees,
    sensitivity in ``sensitivity_unit`` ("V" for voltage input, "A" for current).
    """

    model: str | None = None  # e.g. "SR830", from the *IDN? line
    serial: str | None = None
    firmware: str | None = None
    time_constant_s: float | None = None
    frequency_hz: float | None = None
    reference_mode: str | None = None  # "external" or "internal"
    sensitivity: float | None = None
    sensitivity_unit: str | None = None
    phase_deg: float | None = None


@dataclass(frozen=True)
class AcquisitionSettings:
    """What the scan program recorded about one scan file.

    Units: slits in µm, dwell time in s. ``None`` means not recorded.
    ``sources`` lists the files the values came from; ``conflicts`` lists
    values on which the header and a settings file disagree (the header
    value is kept, because it is written with the data).
    """

    scan_file: str
    comments: str | None = None
    light_source: str | None = None
    timestamp: datetime | None = None  # when the file was written (header; the footer agrees)
    entrance_slit_um: float | None = None
    exit_slit_um: float | None = None
    dwell_time_s: float | None = None
    lock_ins: tuple[LockInSettings, ...] = ()
    scans_completed: int | None = None
    scans_planned: int | None = None
    scanner: str | None = None  # e.g. "Wavelength Digikröm"
    scanner_2: str | None = None  # second scan axis, None if "None"
    reader: str | None = None  # e.g. "Lockin SR830", "Two Lockins"
    sources: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()

    @property
    def uses_lock_in(self) -> bool | None:
        """True if the reader is a lock-in, False if not, None if unknown."""
        if self.reader is not None:
            return "lockin" in self.reader.lower().replace("-", "").replace(" ", "")
        return True if self.lock_ins else None

    @property
    def uses_pem(self) -> bool | None:
        """True if a scan axis drives the photoelastic modulator (CD)."""
        if self.scanner is None and self.scanner_2 is None:
            return None
        return any(s is not None and "PEM" in s for s in (self.scanner, self.scanner_2))


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def _quantity(text: str, default_unit: str) -> tuple[float, str]:
    """'1.000E-6 V' -> (1e-6, 'V'); '3.000000s' -> (3.0, 's'). Raises on no number."""
    m = re.search(rf"({_NUMBER})\s*([A-Za-zµ]*)", text)
    if not m:
        raise AcquisitionSettingsError(f"No number in {text!r}.")
    value, unit = float(m.group(1)), (m.group(2) or default_unit)
    return value, unit


def _in_base_unit(text: str, default_unit: str) -> float:
    value, unit = _quantity(text, default_unit)
    scale = _UNIT_SCALE.get(unit.lower())
    if scale is None:
        raise AcquisitionSettingsError(f"Unknown unit {unit!r} in {text!r}.")
    return value * scale


def _timestamp(text: str) -> datetime | None:
    text = text.strip()
    for fmt in ("%I:%M:%S.%f %p %m/%d/%Y", "%I:%M:%S %p %m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _lines(text: str) -> list[str]:
    return [line.strip() for line in re.split(r"\r\n|\r|\n", text)]


# --------------------------------------------------------------------------
# Parsers, one per file kind (text in, values out; no file access)
# --------------------------------------------------------------------------
def parse_scan_header(text: str) -> dict:
    """Values from the header and footer of a scan file's text.

    Returns a dict with any of: comments, light_source, timestamp,
    entrance_slit_um, exit_slit_um, dwell_time_s, lock_ins (list of
    LockInSettings), scans_completed, scans_planned.
    """
    lines = _lines(text)
    out: dict = {}
    lock_ins: list[dict] = []

    def current_lock_in() -> dict:
        if not lock_ins:
            lock_ins.append({})  # parameters without an ID line: model unknown
        return lock_ins[-1]

    data_started = False
    for line in lines:
        if not line:
            continue
        low = line.lower()
        if (
            line.startswith("Digikrom Spectr.")
            or line.startswith("F (Hz)")
            or ("Digikrom Spectr." in line and "scope" in low)  # Oscope series: scope column first
        ):
            data_started = True
            continue
        if data_started:
            m = re.match(r"Scan (\d+) of (\d+) completed", line)
            if m:
                out["scans_completed"], out["scans_planned"] = int(m.group(1)), int(m.group(2))
            continue

        key, _, value = line.partition(":")
        key_low = key.strip().lower()
        value = value.strip()
        if low.startswith("stanford_research_systems"):
            parts = [p.strip() for p in line.split(",")]
            lock_ins.append(
                {
                    "model": parts[1] if len(parts) > 1 else None,
                    "serial": parts[2].removeprefix("s/n") if len(parts) > 2 else None,
                    "firmware": parts[3].removeprefix("ver") if len(parts) > 3 else None,
                }
            )
        elif key_low == "comments":
            out["comments"] = value or None
        elif key_low == "light source":
            out["light_source"] = value or None
        elif key_low == "timestamp":
            out["timestamp"] = _timestamp(value)
        elif key_low == "entrance slit":
            out["entrance_slit_um"] = _in_base_unit(value, "um")
        elif key_low == "exit slit":
            out["exit_slit_um"] = _in_base_unit(value, "um")
        elif key_low == "dwell time":
            out["dwell_time_s"] = _in_base_unit(value, "s")
        elif key_low == "time constant":
            current_lock_in()["time_constant_s"] = _in_base_unit(value, "s")
        elif key_low == "frequency":
            current_lock_in()["frequency_hz"] = _in_base_unit(value, "Hz")
        elif key_low == "reference mode":
            current_lock_in()["reference_mode"] = value or None
        elif key_low == "sensitivity":
            _, unit = _quantity(value, "V")
            base = unit[-1].upper() if unit else "V"
            current_lock_in()["sensitivity"] = _in_base_unit(value, "V")
            current_lock_in()["sensitivity_unit"] = base
        elif key_low == "phase":
            current_lock_in()["phase_deg"] = _quantity(value, "degrees")[0]

    out["lock_ins"] = [LockInSettings(**d) for d in lock_ins]
    return out


def parse_reader_file(text: str) -> dict:
    """'.xls.reader': {'dwell_time_s': 3.0}. Raises if the dwell time is missing."""
    for line in _lines(text):
        key, _, value = line.partition(":")
        if key.strip().lower() == "dwell time":
            return {"dwell_time_s": _in_base_unit(value, "s")}
    raise AcquisitionSettingsError("Reader settings file has no 'Dwell Time' line.")


def parse_scanner_file(text: str) -> dict:
    """'.xls.scanner': {'entrance_slit_um': ..., 'exit_slit_um': ...} (whichever are present)."""
    out = {}
    for line in _lines(text):
        key, _, value = line.partition(":")
        key_low = key.strip().lower()
        if key_low.startswith("entrance slit"):
            out["entrance_slit_um"] = _in_base_unit(value, "um")
        elif key_low.startswith("exit slit"):
            out["exit_slit_um"] = _in_base_unit(value, "um")
    if not out:
        raise AcquisitionSettingsError("Scanner settings file has no slit widths.")
    return out


def parse_scanreader_xml(text: str) -> dict:
    """'.xls.xml.scanreader': the chosen Scanner, Scanner 2 and Reader.

    Each <EW> (LabVIEW enum) lists its <Choice> items and the chosen index
    (0-based) in <Val>. Returns {'scanner', 'scanner_2', 'reader'}; a choice
    of "None" becomes None. Raises if an index is outside its choice list.
    """
    out = {}
    for name, body in re.findall(r"<EW>\s*<Name>(.*?)</Name>(.*?)</EW>", text, re.S):
        choices = re.findall(r"<Choice>(.*?)</Choice>", body, re.S)
        val = re.search(r"<Val>\s*(-?\d+)\s*</Val>", body)
        if val is None:
            raise AcquisitionSettingsError(f"Enum {name!r} has no <Val>.")
        index = int(val.group(1))
        if not 0 <= index < len(choices):
            raise AcquisitionSettingsError(f"Enum {name!r} chooses item {index} of {len(choices)}.")
        choice = choices[index].strip()
        key = name.strip().lower()
        if key == "scanner":
            out["scanner"] = choice
        elif key.startswith("scanner 2"):
            out["scanner_2"] = None if choice == "None" else choice
        elif key == "reader":
            out["reader"] = choice
    if "reader" not in out:
        raise AcquisitionSettingsError("Scan-reader settings have no 'Reader' enum.")
    return out


# --------------------------------------------------------------------------
# One scan file, with its settings files
# --------------------------------------------------------------------------
def settings_paths(scan_file: str | Path) -> dict[str, Path]:
    """Paths of the settings files the scan program saves for a scan file."""
    scan = Path(str(scan_file).split("|")[0])  # '<file>|scan<N>' -> the file
    folder = scan.parent / "Settings"
    return {kind: folder / (scan.name + suffix) for kind, suffix in SETTINGS_SUFFIXES.items()}


def read_acquisition_settings(scan_file: str | Path, text: str | None = None) -> AcquisitionSettings:
    """Read a scan file's header and footer and its Settings/ files (read-only).

    text: the scan file's text, if it has already been read (saves a read).

    Settings files that do not exist are skipped (older scans have none);
    one that exists but cannot be read raises AcquisitionSettingsError.
    Raises FileNotFoundError if the scan file itself does not exist.
    """
    scan = Path(str(scan_file).split("|")[0])
    if not scan.is_file():
        raise FileNotFoundError(f"Scan file not found: {scan}")
    if text is None:
        text = scan.read_bytes().decode(TEXT_ENCODING)
    values: dict = parse_scan_header(text)
    sources = [str(scan)]
    conflicts = []

    parsers = {
        "reader": parse_reader_file,
        "scanner": parse_scanner_file,
        "scanreader": parse_scanreader_xml,
    }
    for kind, path in settings_paths(scan).items():
        if not path.is_file():
            continue
        try:
            found = parsers[kind](path.read_bytes().decode(TEXT_ENCODING))
        except AcquisitionSettingsError as exc:
            raise AcquisitionSettingsError(f"{path}: {exc}") from exc
        sources.append(str(path))
        for key, value in found.items():
            header_value = values.get(key)
            if header_value is None:
                values[key] = value
            elif isinstance(value, float) and not math.isclose(header_value, value, rel_tol=1e-6):
                conflicts.append(f"{key}: scan header says {header_value:g}, {path.name} says {value:g}")

    return AcquisitionSettings(
        scan_file=str(scan),
        lock_ins=tuple(values.pop("lock_ins", [])),
        sources=tuple(sources),
        conflicts=tuple(conflicts),
        **values,
    )


# --------------------------------------------------------------------------
# Suggested MeasurementSetup values
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class SetupSuggestion:
    """Suggested ``MeasurementSetup`` values and why.

    ``values`` holds only fields the recorded settings determine; every other
    field is in ``not_determined`` with the reason. ``notes`` are things worth
    checking (e.g. readings that may not have settled).
    """

    values: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)
    not_determined: dict = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def apply_to(self, base: MeasurementSetup = DEFAULT_SETUP) -> MeasurementSetup:
        """``base`` with the suggested values put in."""
        return replace(base, **self.values)


#: Readers that measure a DC level directly (no modulation needed).
_DC_METERS = ("fluke multimeter", "keithley multimeter", "daqmx analog")


def _settling_notes(label: str, acq: AcquisitionSettings) -> list[str]:
    notes = []
    if acq.dwell_time_s is None:
        return notes
    for li in acq.lock_ins:
        if li.time_constant_s:
            ratio = acq.dwell_time_s / li.time_constant_s
            if ratio < 5:
                notes.append(
                    f"{label}: dwell time {acq.dwell_time_s:g} s is {ratio:.1f} time constants "
                    f"({li.time_constant_s:g} s, {li.model or 'lock-in'}). A lock-in output "
                    "settles to within 1 % after about 5 (6 dB/oct) to 10 (24 dB/oct) time "
                    "constants; the filter slope is not recorded. Shorter waits lag the "
                    "spectrum in the scan direction."
                )
    return notes


def suggest_measurement_setup(
    ac: AcquisitionSettings | None = None,
    dc: AcquisitionSettings | None = None,
) -> SetupSuggestion:
    """Suggest instrument factors for ``MeasurementSetup`` from recorded settings.

    ac: settings of a scan whose AC signal enters the equations (an EA
        voltage scan, a CD scan). dc: settings of the scan that gives the DC
        level (the Trans scan). Either may be None.

    Rules (see the MeasurementSetup docstring for the factors):

    - ac_factor = √2 when the AC scan is read with an SR810/SR830 lock-in,
      which reports RMS; amplitude = √2 · RMS.
    - dc_factor = π/√2 when the DC scan is read with a lock-in, which then
      measures light chopped with a 50 % duty cycle (an assumption the files
      do not record): V_DC = (π/√2) · R. dc_factor = 1 when it is read with a
      multimeter or DAQ input, which measures the DC level directly.
    - pem_retardation_waves, ea_sign, cd_sign and gcd_min_absorbance are not
      in the recorded settings.
    """
    values, reasons, unknown, notes = {}, {}, {}, []

    if ac is None:
        unknown["ac_factor"] = "no settings for an AC scan were given"
    elif ac.uses_lock_in:
        models = ", ".join(sorted({li.model for li in ac.lock_ins if li.model})) or "lock-in"
        values["ac_factor"] = math.sqrt(2.0)
        reasons["ac_factor"] = (
            f"AC scan read with {ac.reader or models} ({models}), which reports RMS; amplitude = √2 · RMS."
        )
    else:
        unknown["ac_factor"] = f"AC scan reader is {ac.reader!r}, not a lock-in; no rule for it"

    if dc is None:
        unknown["dc_factor"] = "no settings for a DC (Trans) scan were given"
    else:
        reader = (dc.reader or "").lower()
        if reader and any(m in reader for m in _DC_METERS) and "lockin" not in reader.replace(" ", ""):
            values["dc_factor"] = 1.0
            reasons["dc_factor"] = f"DC scan read with {dc.reader}, which measures the DC level."
        elif dc.uses_lock_in and not any(m in reader for m in _DC_METERS):
            values["dc_factor"] = math.pi / math.sqrt(2.0)
            reasons["dc_factor"] = (
                f"DC scan read with {dc.reader or 'a lock-in'}: the light is chopped "
                "(50 % duty cycle assumed, not recorded), so V_DC = (π/√2) · R."
            )
        else:
            unknown["dc_factor"] = (
                f"DC scan reader {dc.reader!r} records a lock-in and a meter, or is unknown; "
                "which column is the DC level must be set by hand"
            )

    for scan in (ac, dc):
        if scan is not None and scan.uses_pem:
            unknown["pem_retardation_waves"] = (
                f"{scan.scanner} drives the PEM, but its retardation is not in the settings files"
            )
            break
    else:
        unknown["pem_retardation_waves"] = "not in the settings files"
    unknown["ea_sign"] = "a sign convention: fix it once per setup from a sample of known sign"
    unknown["cd_sign"] = "a sign convention: fix it once per setup from a sample of known sign"
    unknown["gcd_min_absorbance"] = "an analysis choice, not an instrument setting"

    for label, scan in (("AC scan", ac), ("DC scan", dc)):
        if scan is None:
            continue
        notes.extend(_settling_notes(label, scan))
        notes.extend(f"{label}: {c}" for c in scan.conflicts)
        if scan.scans_planned is not None and scan.scans_completed != scan.scans_planned:
            notes.append(f"{label}: only {scan.scans_completed} of {scan.scans_planned} scans completed.")

    return SetupSuggestion(values=values, reasons=reasons, not_determined=unknown, notes=tuple(notes))
