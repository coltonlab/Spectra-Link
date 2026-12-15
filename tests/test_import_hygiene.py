"""Item 12 of the 2026-12-15 review: modules that break on import or change global state.

- No module calls matplotlib.use: importing a dashboard must not switch the
  backend for the whole process (ARCHITECTURE.md: one QtAgg canvas, created by the GUI).
- No source file has invalid escape sequences (SyntaxWarning now, an error later).
- The retired export_colton_data / plot_colton_graphs modules fail loudly on import.
"""
import ast
import importlib
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SOURCE_FOLDERS = ("config", "modeling_engines", "processors", "src", "tests", "ui", "utils")


def project_sources():
    files = [REPO / "main.py"]
    for folder in SOURCE_FOLDERS:
        files += [p for p in (REPO / folder).rglob("*.py") if "__pycache__" not in p.parts]
    return files


def test_no_source_file_has_invalid_escape_sequences():
    problems = []
    for path in project_sources():
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            compile(path.read_bytes(), str(path), "exec")
        problems += [f"{path.relative_to(REPO)}:{w.lineno}: {w.message}" for w in caught]
    assert problems == []


def _calls_matplotlib_use(tree):
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "use" and isinstance(node.func.value, ast.Name)
                and node.func.value.id in ("matplotlib", "mpl")):
            yield node.lineno


def test_no_module_calls_matplotlib_use_or_the_qt5_backend():
    offenders = []
    for path in project_sources():
        if path.name == "test_import_hygiene.py":
            continue
        text = path.read_text(encoding="utf-8-sig", errors="ignore")
        offenders += [f"{path.relative_to(REPO)}:{n}: matplotlib.use" for n in _calls_matplotlib_use(ast.parse(text))]
        if "backend_qt5agg" in text:
            offenders.append(f"{path.relative_to(REPO)}: imports backend_qt5agg (use backend_qtagg)")
    assert offenders == []


def test_importing_the_dashboards_keeps_the_chosen_backend():
    code = (
        "import matplotlib\n"
        "import modeling_engines.registry\n"
        "import modeling_engines.ea_bandgap_gui, modeling_engines.Fit_gand_gap_features\n"
        "print(matplotlib.get_backend())\n"
    )
    env = dict(os.environ, MPLBACKEND="agg", QT_QPA_PLATFORM="offscreen")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().lower() == "agg"


@pytest.mark.parametrize("module", [
    "processors.public.export_colton_data",
    "processors.public.plot_colton_graphs",
])
def test_retired_modules_fail_loudly_on_import(module):
    sys.modules.pop(module, None)
    with pytest.raises(ImportError, match="retired"):
        importlib.import_module(module)
