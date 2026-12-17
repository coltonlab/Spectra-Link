"""Tests of the 2.0 core: errors, units, constants, conventions, Dataset,
provenance and registry (Phase 3 step 1)."""

import math

import numpy as np
import pytest

from spectralink.core import (
    Axis,
    Dataset,
    InputRef,
    ProcessingError,
    Provenance,
    Registry,
    SpectraLinkError,
    UnitError,
    UnknownKeyError,
    stack,
)
from spectralink.core import constants as K
from spectralink.core import conventions as conv
from spectralink.core.units import convert, ev_to_nm, nm_to_ev

# ---------------------------------------------------------------- constants


def test_constants_hand_values():
    assert K.HC_EV_NM == 1239.84193
    # 1000 * (180/pi) * (ln10/4) by hand: 57295.779513 * 0.575646273 = 32982.10195
    assert K.ELLIPTICITY_MDEG_PER_OD == pytest.approx(32982.10195, rel=1e-9)


def test_one_home_for_constants():
    """The 1.x module re-exports the core's objects; it does not define its own."""
    import utils.constants as old
    from spectralink.core import units

    assert old.HC_EV_NM is K.HC_EV_NM
    assert old.ELLIPTICITY_MDEG_PER_OD is K.ELLIPTICITY_MDEG_PER_OD
    assert old.nm_to_ev is units.nm_to_ev
    assert old.ev_to_nm is units.ev_to_nm


# -------------------------------------------------------------------- units


def test_nm_ev_hand_values():
    # 1239.84193 / 500 = 2.47968386 eV; 1239.84193 / 2 eV = 619.920965 nm
    assert nm_to_ev(500.0) == pytest.approx(2.47968386, rel=1e-12)
    assert ev_to_nm(2.0) == pytest.approx(619.920965, rel=1e-12)
    out = nm_to_ev(np.array([400.0, 0.0, -1.0, np.nan]))
    assert out[0] == pytest.approx(3.099604825)
    assert np.isnan(out[1:]).all()


def test_convert_and_unit_errors():
    assert convert([1.5], "OD", "mOD")[0] == 1500.0
    assert convert([250.0], "mOD", "OD")[0] == 0.25
    assert convert([500.0], "nm", "eV")[0] == pytest.approx(2.47968386)
    with pytest.raises(UnitError, match="Unknown unit 'furlong'"):
        convert([1.0], "furlong", "nm")
    with pytest.raises(UnitError, match="No conversion from nm"):
        convert([1.0], "nm", "OD")
    # UnitError is also a ValueError, so 1.x callers that catch ValueError still work
    assert issubclass(UnitError, ValueError)


# -------------------------------------------------------------- conventions


def test_1x_names_are_the_core_functions():
    """1.x and 2.0 share one implementation of every formula."""
    import processors.public.colton_math_functions as cmf

    assert cmf.MeasurementSetup is conv.MeasurementSetup
    assert cmf.DEFAULT_SETUP is conv.DEFAULT_SETUP
    assert cmf.EA is conv.electroabsorption
    assert cmf.circular_dichrosim is conv.circular_dichroism
    assert cmf.dissymmetry_factor is conv.dissymmetry_factor
    assert cmf.absorbance_from_ratio is conv.absorbance_from_ratio
    assert cmf.lock_in_noise is conv.lock_in_noise
    assert cmf.absorbance_sigma is conv.absorbance_sigma
    assert cmf.ea_sigma is conv.electroabsorption_sigma
    assert cmf.cd_sigma is conv.circular_dichroism_sigma
    assert cmf.gcd_sigma is conv.dissymmetry_factor_sigma


def test_conventions_hand_values():
    # The hand checks in the docstrings (also in test_physics_equations / test_uncertainties).
    assert conv.absorbance_from_ratio(0.1) == pytest.approx(1.0)
    assert conv.electroabsorption(-1e-3, 1.0) == pytest.approx(-0.276568, rel=1e-5)
    assert conv.circular_dichroism(0.1, 2.0) == pytest.approx(878.856, rel=1e-5)
    assert conv.dissymmetry_factor(0.01 * K.ELLIPTICITY_MDEG_PER_OD, 1.0) == pytest.approx(0.01)
    assert conv.lock_in_noise([0, 1, 0, 1]) == pytest.approx(math.sqrt(2 / 3))
    assert conv.electroabsorption_sigma(-1e-3, 1.0, 1e-5, 1e-3) == pytest.approx(2.78036e-3, rel=1e-5)
    assert conv.circular_dichroism_sigma(0.1, 2.0, 1e-3, 2e-3) == pytest.approx(8.83239, rel=1e-5)


def test_conventions_do_not_import_qt_or_matplotlib():
    import ast
    from pathlib import Path

    core = Path(conv.__file__).parent
    for path in core.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(("PyQt", "pyqtgraph", "matplotlib")), f"{path.name} imports {name}"


# ------------------------------------------------------------------ Dataset


def _ds(**kw):
    x = Axis([400.0, 500.0, 600.0], "wavelength", "nm")
    args = dict(x=x, y=[0.1, 0.2, 0.3], y_quantity="absorbance", y_unit="OD")
    args.update(kw)
    return Dataset(**args)


def test_dataset_is_immutable_and_copies_input():
    y = np.array([0.1, 0.2, 0.3])
    d = _ds(y=y, meta={"sample": "s"})
    y[0] = 99.0
    assert d.y[0] == 0.1  # copied
    with pytest.raises(ValueError):
        d.y[0] = 5.0  # read-only
    with pytest.raises(ValueError):
        d.x.values[0] = 5.0
    with pytest.raises(TypeError):
        d.meta["sample"] = "other"
    with pytest.raises(AttributeError):
        d.y_unit = "mOD"


def test_dataset_validation():
    with pytest.raises(ValueError, match="2 points per trace but x has 3"):
        _ds(y=[1.0, 2.0])
    with pytest.raises(ValueError, match="y_err has shape"):
        _ds(y_err=[0.1, 0.1])
    with pytest.raises(UnitError):
        _ds(y_unit="furlong")
    with pytest.raises(ValueError, match="needs a series axis"):
        _ds(y=np.ones((2, 3)))
    with pytest.raises(ValueError, match="cannot have a series axis"):
        _ds(series=Axis([1.0], "voltage", "V"))


def test_dataset_to_energy_records_provenance():
    d = _ds(y_err=[0.01, 0.02, 0.03])
    e = d.to("eV")
    assert e.x.unit == "eV" and e.x.quantity == "energy"
    np.testing.assert_allclose(e.x.values, K.HC_EV_NM / np.array([400.0, 500.0, 600.0]))
    np.testing.assert_array_equal(e.y, d.y)
    np.testing.assert_array_equal(e.y_err, d.y_err)
    assert [s.name for s in e.provenance.steps] == ["to_unit"]
    assert e.provenance.steps[0].options["unit"] == "eV"
    assert d.provenance.steps == ()  # the original is unchanged
    assert d.to("nm") is d


def test_series_select_and_stack():
    volts = Axis([100.0, 200.0], "voltage", "V")
    s = _ds(y=[[1, 2, 3], [4, 5, 6]], y_err=[[0.1] * 3, [0.2] * 3], series=volts)
    assert s.is_series
    row = s.select(200.0)
    assert not row.is_series
    np.testing.assert_array_equal(row.y, [4, 5, 6])
    np.testing.assert_array_equal(row.y_err, [0.2] * 3)
    assert row.meta["series_value"] == 200.0
    with pytest.raises(ProcessingError, match="not found"):
        s.select(150.0)

    back = stack([s.select(100.0), row], volts)
    np.testing.assert_array_equal(back.y, s.y)
    np.testing.assert_array_equal(back.y_err, s.y_err)
    assert back.provenance.steps[-1].name == "stack"

    with pytest.raises(ProcessingError, match="only some traces"):
        stack([_ds(), _ds(y_err=[0.1] * 3)], volts)
    with pytest.raises(ProcessingError, match="same x axis"):
        stack([_ds(), _ds(x=Axis([401.0, 500.0, 600.0], "wavelength", "nm"))], volts)
    with pytest.raises(ProcessingError, match="same units"):
        stack([_ds(), _ds().to("eV")], volts)


# --------------------------------------------------------------- provenance


def test_provenance_records_steps_inputs_and_constants():
    p = Provenance.empty().with_inputs(InputRef("a.xls", "abc")).with_step("smooth", {"window": 5})
    q = p.with_step("crop", {"lo": 400})
    assert [s.name for s in p.steps] == ["smooth"]  # immutable
    assert [s.name for s in q.steps] == ["smooth", "crop"]
    d = q.to_dict()
    assert d["inputs"] == [{"path": "a.xls", "sha256": "abc"}]
    assert d["steps"][1] == {"name": "crop", "options": {"lo": 400}}
    assert d["constants"]["HC_EV_NM"] == K.HC_EV_NM
    assert d["app_version"].startswith("2.")
    with pytest.raises(TypeError):
        q.steps[0].options["window"] = 7

    merged = p.merged(Provenance.empty().with_inputs(InputRef("b.xls")).with_step("align"))
    assert [i.path for i in merged.inputs] == ["a.xls", "b.xls"]
    assert [s.name for s in merged.steps] == ["smooth", "align"]


# ----------------------------------------------------------------- registry


def test_registry_lookup_aliases_and_errors():
    reg: Registry[int] = Registry("technique")
    reg.register("absorption", 1, aliases=("Absorption",))

    @reg.register("cd")
    class CD:
        pass

    assert reg.get("absorption") == 1
    assert reg.get("Absorption") == 1
    assert reg.resolve("Absorption") == "absorption"
    assert reg.get("cd") is CD
    assert "Absorption" in reg and "nope" not in reg
    assert list(reg) == ["absorption", "cd"]

    with pytest.raises(UnknownKeyError) as info:
        reg.get("Photoluminescence")
    assert str(info.value) == "Unknown technique 'Photoluminescence'; registered: absorption, cd."
    assert isinstance(info.value, KeyError) and isinstance(info.value, SpectraLinkError)

    with pytest.raises(SpectraLinkError, match="already registered"):
        reg.register("cd", 3)
    with pytest.raises(SpectraLinkError, match="already registered"):
        reg.register("other", 3, aliases=("Absorption",))


def test_registry_decorator_uses_key_and_aliases():
    reg = Registry("reader")
    deco = reg.decorator(lambda cls: cls.id)

    @deco
    class R:
        id = "colton_xls"
        aliases = ("xls",)

    assert reg.get("xls") is R


def test_1x_imports_find_the_core_without_installing_it():
    """``py main.py`` from a checkout: utils.v2_bridge puts src/ on the path."""
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "import processors.public.colton_math_functions as cmf, spectralink.core.conventions as c; "
        "assert cmf.EA is c.electroabsorption; print('ok')"
    )
    # -I: no PYTHONPATH (so pytest's src entry is gone), no user site, no cwd
    out = subprocess.run(
        [sys.executable, "-I", "-c", code, str(repo)], capture_output=True, text=True, cwd=repo, timeout=120
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"
