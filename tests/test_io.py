"""Tests of the 2.0 readers (Phase 3 step 2): profiles, readers, cache, validation.

Every format is also read with the 1.x reader, and the raw columns must agree.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pytest

import processors.public.read_colton_files as rcf
import spectralink.io as sio
from spectralink.core.errors import ReaderError
from spectralink.io import base as io_base
from spectralink.io.cache import ReadCache
from spectralink.io.profiles import ProfileOption, profile_from_dict

logging.getLogger("SpectraLink").setLevel(logging.CRITICAL)

ONE = ["Digikrom Spectr.:0 (?)", "X (V)", "Y (V)", "R (V)"]
TWO = ["Digikrom Spectr.:0 (?)", "X810 (V)", "Y810 (V)", "R810 (V)", "X830 (V)", "Y830 (V)", "R830 (V)"]
OSCOPE = ["O-scope 2024B:0 (?)", *ONE]

# A header as the scan program writes it, bare CR line ends included.
HEADER = (
    "Comments:\t\r\nLight Source:\tLamp A\r\nTimestamp:\t1:02:55.653 PM 2/17/2026\r\n==========\r"
    "Entrance slit: 300.000 um\rExit slit: 300.000 um\r"
    "Stanford_Research_Systems,SR830,s/n83267,ver1.07\rTime constant: 1.000 s\r"
    "Frequency: 983.015 Hz\rreference mode: external\rsensitivity: 1.000E-6 V\r"
    "Phase: 0.000 degrees\rDwell time:  3.000000s\r==========\r\n"
)
FOOTER = "****\r\n1:12:01.100 PM 2/17/2026\r\nScan 1 of 1 completed\r\n"


def _write(path: Path, columns, rows, header=HEADER, footer=FOOTER, sep="\t") -> Path:
    body = sep.join(columns) + "\r\n" + "".join(sep.join(f"{v:.6E}" for v in r) + "\r\n" for r in rows)
    path.write_bytes((header + body + footer).encode("latin-1"))
    return path


def _rows(n=6, start=500.0):
    return [(start + i, 1e-3 * (i + 1), -2e-4 * i, 0.5 + 0.01 * i) for i in range(n)]


@pytest.fixture(autouse=True)
def _fresh_caches():
    sio.DEFAULT_CACHE.clear()
    rcf._data_cache.clear()
    yield
    sio.DEFAULT_CACHE.clear()
    rcf._data_cache.clear()


def _same_as_1x(scan, old: dict):
    pairs = {"x": "Digikrom Spectr.:0 (?)", "lock_in_x": "X (V)", "lock_in_y": "Y (V)", "lock_in_r": "R (V)"}
    for role, col in pairs.items():
        np.testing.assert_array_equal(scan.column(role), np.asarray(old[col], float), err_msg=role)


# ------------------------------------------------------------------ profiles


def test_builtin_profiles():
    ids = [p.id for p in sio.builtin_profiles()]
    assert ids == ["colton_one_lock_in", "colton_oscope_series", "colton_two_lock_ins"]
    assert [p.id for p in sio.profiles_for("multi_scan")] == ["colton_one_lock_in"]
    two = sio.get_profile("colton_two_lock_ins")
    assert two.resolve_options({}) == {"lock_in": "830"}
    assert two.resolve_options({"lock_in": "SR810"}) == {"lock_in": "810"}
    with pytest.raises(ReaderError, match="Unknown lock_in '820'"):
        two.resolve_options({"lock_in": "820"})
    with pytest.raises(ReaderError, match="has no option"):
        sio.get_profile("colton_one_lock_in").resolve_options({"lock_in": "830"})
    with pytest.raises(ReaderError, match="Unknown profile"):
        sio.get_profile("nope")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"columns": {"x": "a", "colour": "b"}, "units": {"x": "nm", "colour": "V"}}, "unknown role 'colour'"),
        ({"units": {"x": "nm"}}, "no unit for the role 'lock_in_x'"),
        ({"units": {"x": "furlong", "lock_in_x": "V"}}, "Unknown unit 'furlong'"),
        ({"options": {"lock_in": {"choices": ["1"], "default": "2"}}}, "is not a choice"),
        ({"header": None}, "missing key 'header'"),
    ],
)
def test_bad_profiles_are_errors(change, message):
    data = {
        "id": "t",
        "readers": ["colton_xls"],
        "header": ["a", "b"],
        "columns": {"x": "a", "lock_in_x": "b"},
        "units": {"x": "nm", "lock_in_x": "V"},
    }
    data.update(change)
    data = {k: v for k, v in data.items() if v is not None}
    with pytest.raises(ReaderError, match=message):
        profile_from_dict(data)


def test_profile_option_accepts_numbers():
    assert ProfileOption("lock_in", ("830", "810"), "830").check(810) == "810"


# ------------------------------------------------------------- colton_xls


def test_one_lock_in_scan(tmp_path):
    path = _write(tmp_path / "scan.xls", ONE, _rows())
    before = path.read_bytes()
    scan = sio.read_one(path)
    assert scan.reader == "colton_xls" and scan.profile == "colton_one_lock_in"
    assert scan.source == str(path) and len(scan) == 6
    np.testing.assert_array_equal(scan.x, [500, 501, 502, 503, 504, 505])
    assert scan.units == {"x": "nm", "lock_in_x": "V", "lock_in_y": "V", "lock_in_r": "V"}
    assert scan.column_names["lock_in_r"] == "R (V)"
    assert scan.warnings == ()
    assert scan.acquisition.dwell_time_s == 3.0
    assert scan.acquisition.lock_ins[0].model == "SR830"
    assert scan.acquisition.scans_completed == 1
    assert scan.header_text.startswith("Comments:") and scan.footer_text.startswith("****")
    assert scan.axis().quantity == "wavelength"
    prov = scan.provenance().to_dict()
    assert prov["inputs"][0]["sha256"] == scan.input.sha256 and len(scan.input.sha256) == 64
    assert prov["steps"][0]["options"]["reader"] == "colton_xls"
    # raw data is read-only: nothing written, nothing changed
    assert path.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == ["scan.xls"]
    _same_as_1x(scan, rcf.read_data_simple(str(path)))


def test_comma_separated_scan_reads_like_the_tab_separated_one(tmp_path):
    comma = sio.read_one(_write(tmp_path / "scan.csv", ONE, _rows(), sep=","))
    tab = sio.read_one(_write(tmp_path / "scan.xls", ONE, _rows()))
    for role in tab.columns:
        np.testing.assert_array_equal(comma.column(role), tab.column(role))
    assert rcf.read_data_simple(str(tmp_path / "scan.csv")) is None  # 1.x needs tabs


@pytest.mark.parametrize("lock_in", ["830", "810"])
def test_two_lock_ins_match_1x(tmp_path, lock_in):
    rows = [(500 + i, 0.1 * i, 0.0, 0.1 * i + 0.05, 2.0 + i, 0.01, 3.0 + i) for i in range(5)]
    path = _write(tmp_path / "two.xls", TWO, rows)
    scan = sio.read_one(path, options={"lock_in": lock_in})
    assert scan.profile == "colton_two_lock_ins" and scan.options == {"lock_in": lock_in}
    assert scan.column_names["lock_in_r"] == f"R{lock_in} (V)"
    _same_as_1x(scan, rcf.read_data_simple(str(path), lock_in=lock_in))


def test_two_lock_ins_default_to_the_sr830(tmp_path):
    rows = [(500 + i, 0.1, 0.0, 0.2, 2.0, 0.0, 3.0 + i) for i in range(4)]
    scan = sio.read_one(_write(tmp_path / "two.xls", TWO, rows))
    np.testing.assert_array_equal(scan.column("lock_in_r"), [3, 4, 5, 6])


# ------------------------------------------------------------ oscope_series


def _oscope(tmp_path):
    rows = [(v, wl, 1.0 + v / 100 + i, 0.1 * (i + 1), 1.0) for v in (0, 100) for i, wl in enumerate((400, 500, 600))]
    return _write(tmp_path / "oscope.txt", OSCOPE, rows)


def test_oscope_series_matches_1x(tmp_path):
    path = _oscope(tmp_path)
    scan = sio.read_one(path)
    assert scan.reader == "oscope_series" and scan.units["series"] == "V"
    assert scan.acquisition.scans_completed == 1  # footer parsed after an Oscope column row
    assert scan.warnings == ()
    parts = scan.split_by("series")
    old = rcf.read_voltage_series_data(str(path))
    assert [v for v, _ in parts] == list(old) == [0.0, 100.0]
    for value, part in parts:
        _same_as_1x(part, {c: old[value][c].to_numpy() for c in old[value].columns})
        assert (part.column("series") == value).all()
    assert parts[0][1].axis("series").quantity == "voltage"


def test_series_split_leaves_out_rows_without_a_value(tmp_path):
    rows = [(0, 400, 1, 0, 1), (0, 500, 1, 0, 1), (float("nan"), 600, 1, 0, 1)]
    scan = sio.read_one(_write(tmp_path / "o.txt", OSCOPE, rows))
    (value, part), = scan.split_by()
    assert value == 0.0 and len(part) == 2
    assert "1 row(s) have no series value" in part.warnings[-1]


# --------------------------------------------------------------- multi_scan


def _multi(tmp_path, short_second=False):
    scans = [
        [(300, 1, 0.1, 1), (302, 2, 0.2, 2), (304, 3, 0.3, 3)],
        [(300, 4, 0.4, 4), (302, 5, 0.5, 5), (304, 6, 0.6, 6)],
        [(0, 0, 0, 0)] * 3,
    ]
    lines = ["\t".join(ONE * 3)]
    for i, row in enumerate(zip(*scans, strict=True)):
        cells = [f"{v}" for group in row for v in group]
        if short_second and i == 2:
            cells[4:8] = ["", "", "", ""]
        lines.append("\t".join(cells))
    text = "Instrument metadata\tvalue\n" + "\n".join(lines) + "\n****\nScan complete\nFooter\n"
    path = tmp_path / "combined.xls"
    path.write_text(text, encoding="latin-1")
    return path


def test_multi_scan_file_splits_in_memory_and_matches_1x(tmp_path):
    path = _multi(tmp_path)
    scans = sio.read(path)
    assert [s.source for s in scans] == [f"{path}|scan1", f"{path}|scan2"]  # the empty third is skipped
    assert {s.reader for s in scans} == {"multi_scan"}
    for s in scans:
        _same_as_1x(s, rcf.read_data_simple(s.source))
    (second,) = sio.read(f"{path}|scan2")
    np.testing.assert_array_equal(second.column("lock_in_x"), [4, 5, 6])
    assert [p.name for p in tmp_path.iterdir()] == ["combined.xls"]
    with pytest.raises(ReaderError, match="no such scan"):
        sio.read(f"{path}|scan3")
    with pytest.raises(ReaderError, match="holds 2 scans"):
        sio.read_one(path)


def test_multi_scan_shorter_scan_is_trimmed_with_a_warning(tmp_path):
    first, second = sio.read(_multi(tmp_path, short_second=True))
    assert len(first) == 3 and len(second) == 2
    assert any("Scan 2 has 2 rows" in w for w in second.warnings)


# ----------------------------------------------------------- errors, warnings


def test_unknown_files_are_errors(tmp_path):
    csv = tmp_path / "impedance n=5.csv"
    csv.write_text("F (Hz),Z,Phi,R,X,L,C\n100,1,2,3,4,5,6\n", encoding="latin-1")
    with pytest.raises(ReaderError, match=r"No reader understands .*colton_xls \(0\)"):
        sio.read(csv)
    junk = tmp_path / "picture.xls"
    junk.write_bytes(bytes(range(256)) * 4)
    with pytest.raises(ReaderError, match="No reader understands"):
        sio.read(junk)
    with pytest.raises(ReaderError, match="File not found"):
        sio.read(tmp_path / "missing.xls")
    plain = _write(tmp_path / "scan.xls", ONE, _rows())
    with pytest.raises(ReaderError, match="no such scan"):
        sio.read(f"{plain}|scan1")
    with pytest.raises(ReaderError, match="no column row matches the oscope_series"):
        sio.read(plain, reader="oscope_series")
    with pytest.raises(ReaderError, match="not for the colton_xls reader"):
        sio.read(plain, profile="colton_oscope_series")


def test_bad_cells_are_errors_and_empty_cells_are_missing(tmp_path):
    rows = "500\t1\t2\t3\r\n501\t1\tabc\t3\r\n"
    path = tmp_path / "bad.xls"
    path.write_bytes(("\t".join(ONE) + "\r\n" + rows + FOOTER).encode("latin-1"))
    with pytest.raises(ReaderError, match=r"line 3, column 'Y \(V\)': 'abc' is not a number"):
        sio.read(path)
    path.write_bytes(("\t".join(ONE) + "\r\n500\t1\t\t3\r\n501\t1\t2\t3\r\n502\t1\t2\t3\r\n" + FOOTER).encode())
    scan = sio.read_one(path)
    assert np.isnan(scan.column("lock_in_y")[0])
    assert "1 empty cell(s)" in scan.warnings[0]
    assert any("'Y (V)' (lock_in_y): 1 of 3 values missing" in w for w in scan.warnings)


def test_missing_footer_keeps_every_row_and_warns(tmp_path):
    path = _write(tmp_path / "stopped.xls", ONE, _rows(8), footer="")
    scan = sio.read_one(path)
    assert len(scan) == 8  # 1.x drops three lines from the end, here three data rows
    assert len(rcf.read_data_simple(str(path))["X (V)"]) == 5
    assert any("No end-of-scan marker '****'" in w for w in scan.warnings)


def test_incomplete_scan_and_x_problems_are_warnings(tmp_path):
    rows = [(500, 1, 0, 1), (501, 1, 0, 1), (501, 1, 0, 1), (500, 1, 0, 1)]
    footer = "****\r\n1:12:01.100 PM 2/17/2026\r\nScan 1 of 3 completed\r\n"
    scan = sio.read_one(_write(tmp_path / "s.xls", ONE, rows, footer=footer))
    text = " | ".join(scan.warnings)
    assert "1 value(s) repeat the previous one" in text
    assert "changes direction 1 time(s)" in text
    assert "Only 1 of 3 scans completed" in text


def test_tied_readers_are_an_error(tmp_path, monkeypatch):
    class Sure(io_base.Reader):
        id, name = "a", "A"

        @classmethod
        def sniff(cls, source):
            return 1.0

        def read(self, source, **kwargs):
            return []

    class AlsoSure(Sure):
        id = "b"

    reg = io_base.Registry("reader")
    reg.register("a", Sure)
    reg.register("b", AlsoSure)
    monkeypatch.setattr(io_base, "READERS", reg)
    with pytest.raises(ReaderError, match=r"Readers \['a', 'b'\] are equally sure"):
        sio.read(_write(tmp_path / "s.xls", ONE, _rows()))


# --------------------------------------------------------------------- cache


def test_cache_returns_immutable_data_and_rereads_changed_files(tmp_path):
    path = _write(tmp_path / "scan.xls", ONE, _rows())
    first = sio.read_one(path)
    assert sio.read_one(path) is first  # cached
    with pytest.raises(ValueError):
        first.column("lock_in_x")[0] = 99.0
    with pytest.raises(TypeError):
        first.columns["x"] = np.zeros(6)
    _write(path, ONE, _rows(7))  # changed on disk (size and mtime)
    second = sio.read_one(path)
    assert second is not first and len(second) == 7
    assert sio.read_one(path, cache=None) is not second


def test_read_cache_is_lru():
    cache = ReadCache(max_entries=2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)  # evicts b, the least recently used
    assert cache.get("b") is None and cache.get("a") == 1 and len(cache) == 2


# ------------------------------------------------------ 1.x shares the parser


def test_1x_acquisition_settings_is_the_io_module():
    import processors.public.acquisition_settings as old
    from spectralink.io import acquisition

    assert old.read_acquisition_settings is acquisition.read_acquisition_settings
    assert old.AcquisitionSettings is acquisition.AcquisitionSettings
    assert issubclass(old.AcquisitionSettingsError, ValueError)
    assert issubclass(old.AcquisitionSettingsError, ReaderError)


def test_reader_settings_apply_where_a_profile_has_them(tmp_path):
    one = _write(tmp_path / "one.xls", ONE, _rows())
    rows = [(500 + i, 0.1, 0.0, 0.2, 2.0, 0.0, 3.0 + i) for i in range(4)]
    two = _write(tmp_path / "two.xls", TWO, rows)
    assert sio.read_one(one, settings={"lock_in": "810"}).options == {}  # one lock-in: not applicable
    s810 = sio.read_one(two, settings={"lock_in": "810", "other": 1})
    assert s810.options == {"lock_in": "810"}
    np.testing.assert_array_equal(s810.column("lock_in_r"), [0.2] * 4)
    with pytest.raises(ReaderError, match="Unknown lock_in"):
        sio.read_one(two, settings={"lock_in": "820"})
    with pytest.raises(ReaderError, match="has no option"):
        sio.read_one(one, options={"lock_in": "810"})  # options are strict
