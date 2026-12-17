"""Reading the scan program's acquisition settings (review item 4).

Synthetic files in the format the LabVIEW scan program writes; no lab data.
"""

from __future__ import annotations

import math
from datetime import datetime

import pytest

from processors.public.acquisition_settings import (
    AcquisitionSettings,
    AcquisitionSettingsError,
    LockInSettings,
    parse_reader_file,
    parse_scan_header,
    parse_scanner_file,
    parse_scanreader_xml,
    read_acquisition_settings,
    settings_paths,
    suggest_measurement_setup,
)
from processors.public.colton_math_functions import MeasurementSetup

# Header lines are partly CR-separated, as in the real files.
HEADER = (
    "Comments:\t\n"
    "Light Source:\tLamp A\n"
    "Timestamp:\t1:02:55.653 PM 2/17/2026\n"
    "==========\n"
    "\n"
    "Entrance slit: 300.000 um\n"
    "Exit slit: 250.000 um\rStanford_Research_Systems,SR830,s/n12345,ver1.07 \n"
    "Time constant: 1.000 s\n"
    "Frequency: 983.015 Hz\n"
    "reference mode: external\n"
    "sensitivity: 1.000E-6 V\n"
    "Phase: -2.500 degrees\rDwell time:  3.000000s\r\n"
    "==========\n"
    "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)\r\n"
    "350.000000000000\t2.6E-8\t-7.4E-8\t7.8E-8\r\n"
    "351.000000000000\t1.5E-8\t1.8E-9\t1.6E-8\r\n"
    "****\n"
    "1:02:55.657 PM 2/17/2026\n"
    "Scan 1 of 1 completed"
)

ENUMS = {
    "Scanner": ["Dummy Scan", "Wavelength Digikröm", "Wavelength PEM and Digikröm", "None"],
    "Scanner 2 (second scan axis)": ["Dummy Scan", "Wavelength Digikröm", "None"],
    "Reader": ["Dummy", "Fluke Multimeter", "Lockin SR810", "Lockin SR830",
               "Lockin and Fluke Multimeter", "Two Lockins"],
}


def scanreader_xml(scanner=1, scanner_2=2, reader=3) -> str:
    parts = ["<Cluster>", "<Name></Name>", "<NumElts>3</NumElts>"]
    for (name, choices), val in zip(ENUMS.items(), (scanner, scanner_2, reader)):
        parts += ["<EW>", f"<Name>{name}</Name>", *[f"<Choice>{c}</Choice>" for c in choices],
                  f"<Val>{val}</Val>", "</EW>"]
    parts.append("</Cluster>")
    return "\n".join(parts)


def write_scan(folder, name="Test scan.xls", header=HEADER, reader="Dwell Time: 3.000000",
               scanner="Entrance slit (um): 300.000\nExit slit (um): 250.000\n", xml=None):
    folder.mkdir(parents=True, exist_ok=True)
    scan = folder / name
    scan.write_bytes(header.encode("latin-1"))
    paths = settings_paths(scan)
    paths["reader"].parent.mkdir(exist_ok=True)
    if reader is not None:
        paths["reader"].write_bytes(reader.encode("latin-1"))
    if scanner is not None:
        paths["scanner"].write_bytes(scanner.encode("latin-1"))
    if xml is not None:
        paths["scanreader"].write_bytes(xml.encode("latin-1"))
    return scan


# --------------------------------------------------------------------------
# Parsers
# --------------------------------------------------------------------------
def test_scan_header_values_and_units():
    v = parse_scan_header(HEADER)
    assert v["comments"] is None and v["light_source"] == "Lamp A"
    assert v["timestamp"] == datetime(2026, 2, 17, 13, 2, 55, 653000)
    assert v["entrance_slit_um"] == 300.0 and v["exit_slit_um"] == 250.0
    assert v["dwell_time_s"] == 3.0
    assert (v["scans_completed"], v["scans_planned"]) == (1, 1)
    assert v["lock_ins"] == [LockInSettings(
        model="SR830", serial="12345", firmware="1.07", time_constant_s=1.0,
        frequency_hz=983.015, reference_mode="external", sensitivity=1e-6,
        sensitivity_unit="V", phase_deg=-2.5,
    )]


def test_scan_header_with_two_lock_ins_and_prefixed_units():
    header = (
        "Stanford_Research_Systems,SR810,s/n1,ver1.04\nTime constant: 300 ms\n"
        "Frequency: 0.330 kHz\nsensitivity: 200 nV\nPhase: -115.820 degrees\n"
        "Stanford_Research_Systems,SR830,s/n2,ver1.07\nTime constant: 1.000 s\n"
        "Frequency: 983.015 Hz\nsensitivity: 1.000E-6 V\nPhase: 0.000 degrees\n"
        "Digikrom Spectr.:0 (?)\tX810 (V)\n"
    )
    li = parse_scan_header(header)["lock_ins"]
    assert [x.model for x in li] == ["SR810", "SR830"]
    assert li[0].time_constant_s == pytest.approx(0.3)
    assert li[0].frequency_hz == pytest.approx(330.0)
    assert li[0].sensitivity == pytest.approx(2e-7) and li[0].sensitivity_unit == "V"
    assert li[1].phase_deg == 0.0


def test_unknown_unit_is_an_error():
    with pytest.raises(AcquisitionSettingsError, match="Unknown unit"):
        parse_scan_header("Time constant: 3 fortnights\n")


def test_reader_and_scanner_files():
    assert parse_reader_file("Dwell Time: 0.300000") == {"dwell_time_s": 0.3}
    assert parse_scanner_file("Entrance slit (um): 300.000\r\nExit slit (um): 150.000") == {
        "entrance_slit_um": 300.0, "exit_slit_um": 150.0}
    with pytest.raises(AcquisitionSettingsError, match="Dwell Time"):
        parse_reader_file("something else")
    with pytest.raises(AcquisitionSettingsError, match="slit"):
        parse_scanner_file("")


def test_scanreader_enums_are_decoded_by_index():
    assert parse_scanreader_xml(scanreader_xml(1, 2, 3)) == {
        "scanner": "Wavelength Digikröm", "scanner_2": None, "reader": "Lockin SR830"}
    assert parse_scanreader_xml(scanreader_xml(2, 1, 5))["scanner_2"] == "Wavelength Digikröm"
    with pytest.raises(AcquisitionSettingsError, match="chooses item 9"):
        parse_scanreader_xml(scanreader_xml(reader=9))


# --------------------------------------------------------------------------
# One scan with its Settings/ files
# --------------------------------------------------------------------------
def test_read_scan_with_all_settings_files(tmp_path):
    scan = write_scan(tmp_path / "2026-01-01", xml=scanreader_xml())
    acq = read_acquisition_settings(scan)
    assert isinstance(acq, AcquisitionSettings)
    assert len(acq.sources) == 4
    assert acq.reader == "Lockin SR830" and acq.scanner == "Wavelength Digikröm"
    assert acq.uses_lock_in is True and acq.uses_pem is False
    assert acq.conflicts == ()
    # a multi-scan reference names the same file
    assert read_acquisition_settings(f"{scan}|scan1").reader == "Lockin SR830"


def test_scan_without_settings_files_reads_its_header_only(tmp_path):
    scan = write_scan(tmp_path, reader=None, scanner=None)
    acq = read_acquisition_settings(scan)
    assert acq.sources == (str(scan),) and acq.reader is None
    assert acq.uses_lock_in is True     # an SR830 is in the header
    assert acq.uses_pem is None         # not recorded


def test_disagreeing_settings_file_is_reported_header_kept(tmp_path):
    scan = write_scan(tmp_path, reader="Dwell Time: 1.000000")
    acq = read_acquisition_settings(scan)
    assert acq.dwell_time_s == 3.0
    assert acq.conflicts == ("dwell_time_s: scan header says 3, Test scan.xls.reader says 1",)


def test_unreadable_settings_file_and_missing_scan_raise(tmp_path):
    scan = write_scan(tmp_path, reader="garbage")
    with pytest.raises(AcquisitionSettingsError, match=r"Test scan\.xls\.reader"):
        read_acquisition_settings(scan)
    with pytest.raises(FileNotFoundError):
        read_acquisition_settings(tmp_path / "missing.xls")


# --------------------------------------------------------------------------
# Suggested MeasurementSetup values
# --------------------------------------------------------------------------
def _acq(reader, scanner="Wavelength Digikröm", tc=1.0, dwell=10.0, done=(1, 1)):
    return AcquisitionSettings(
        scan_file="x.xls", reader=reader, scanner=scanner, dwell_time_s=dwell,
        lock_ins=(LockInSettings(model="SR830", time_constant_s=tc),) if "Lockin" in reader else (),
        scans_completed=done[0], scans_planned=done[1],
    )


def test_lock_in_ac_and_chopped_lock_in_dc():
    s = suggest_measurement_setup(_acq("Lockin SR830"), _acq("Lockin SR810"))
    assert s.values == {"ac_factor": math.sqrt(2), "dc_factor": math.pi / math.sqrt(2)}
    assert "RMS" in s.reasons["ac_factor"] and "chopped" in s.reasons["dc_factor"]
    assert set(s.not_determined) == {"pem_retardation_waves", "ea_sign", "cd_sign", "gcd_min_absorbance"}
    assert s.notes == ()
    setup = s.apply_to()
    assert isinstance(setup, MeasurementSetup) and setup.ac_factor == math.sqrt(2)


def test_dc_from_a_meter_and_ambiguous_readers():
    assert suggest_measurement_setup(dc=_acq("Fluke Multimeter")).values == {"dc_factor": 1.0}
    s = suggest_measurement_setup(_acq("Fluke Multimeter"), _acq("Lockin and Fluke Multimeter"))
    assert s.values == {}
    assert "not a lock-in" in s.not_determined["ac_factor"]
    assert "by hand" in s.not_determined["dc_factor"]


def test_pem_scan_short_dwell_and_incomplete_scan_are_noted():
    s = suggest_measurement_setup(
        _acq("Lockin SR830", scanner="Wavelength PEM and Digikröm", tc=1.0, dwell=3.0, done=(2, 3))
    )
    assert "drives the PEM" in s.not_determined["pem_retardation_waves"]
    assert any("3.0 time constants" in n for n in s.notes)
    assert any("only 2 of 3 scans completed" in n for n in s.notes)
