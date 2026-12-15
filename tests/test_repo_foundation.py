"""Phase 2 (repository foundation): package metadata, layer rule, CI and git hygiene."""
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
LAYERS = ["core", "project", "io", "processing", "techniques", "models", "analyses", "plotting", "gui"]


def test_version_has_a_single_source():
    project = PYPROJECT["project"]
    assert "version" not in project and "version" in project["dynamic"]
    assert PYPROJECT["tool"]["hatch"]["version"]["path"] == "src/spectralink/_version.py"
    import spectralink
    from spectralink._version import __version__
    assert spectralink.__version__ == __version__
    assert re.fullmatch(r"\d+\.\d+\.\d+((a|b|rc)\d+)?(\.dev\d+)?", __version__)


def test_every_layer_package_exists_and_is_in_the_layer_contract():
    contract = next(c for c in PYPROJECT["tool"]["importlinter"]["contracts"] if c["type"] == "layers")
    named = set(re.findall(r"\w+", " ".join(contract["layers"])))
    assert named == set(LAYERS)
    for layer in LAYERS:
        assert (REPO / "src" / "spectralink" / layer / "__init__.py").is_file()


def test_import_layer_contracts_are_kept():
    pytest.importorskip("importlinter")
    exe = Path(sys.executable).with_name("lint-imports.exe" if os.name == "nt" else "lint-imports")
    if not exe.exists():
        pytest.skip("lint-imports not installed")
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"), PYTHONIOENCODING="utf-8")
    out = subprocess.run([str(exe)], cwd=REPO, env=env, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "0 broken" in out.stdout


def test_requirements_txt_mirrors_pyproject_dependencies():
    def name(req):
        return re.split(r"[<>=!~ \[]", req, maxsplit=1)[0].strip().lower()

    declared = {name(d) for d in PYPROJECT["project"]["dependencies"]}
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    listed = {name(line) for line in lines if line.strip() and not line.startswith("#")}
    assert listed == declared


def test_ci_runs_lint_layer_check_and_tests():
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for command in ("uv sync --locked", "ruff check", "--select E9,F63,F7,F82", "lint-imports", "pytest"):
        assert command in ci, command
    assert (REPO / "uv.lock").is_file()


def test_lab_data_and_scratch_files_are_ignored_by_git():
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in ("/Data/", "last_config.json", "/*.xls", "/*.csv", "/Images/*.pdf"):
        assert pattern in ignore, pattern
