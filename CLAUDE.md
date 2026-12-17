# Spectra-Link: instructions for Claude Code

Spectra-Link is a PyQt6 desktop app for plotting and analysing spectroscopy data from the Colton Research Lab (BYU): absorption, electroabsorption (EA) voltage/temperature series, circular dichroism (CD), impedance calibration, plus fitting dashboards.

We are restructuring it into Spectra-Link 2.0. The target design is in `docs/ARCHITECTURE.md`. The code review that motivated it, with known bugs and open physics decisions, is in `docs/REVIEW_2026-12-15.md`. Read both before planning any change.

## Environment

- Windows 11, VS Code, PowerShell. Use `py`, never `python` (e.g. `py -m pytest`).
- Virtual environment: `.venv` in the repo root. Activate with `.venv\Scripts\Activate.ps1`.
- Run the current app: `py main.py`
- Run tests: `py -m pytest -q tests`
- The repo lives inside OneDrive; if a file is briefly locked, retry rather than working around it.
- GitHub remote: `SpectraLink` -> https://github.com/coltonlab/Spectra-Link.git

## Current test status (2026-12-17, after Phase 1 items 1-13, Phase 2, the interim physics equations, fits on unprocessed data, reader edge cases, the acquisition-settings reader, the phase mode, per-point uncertainties and Phase 3 steps 1-4: the 2.0 core, readers, processing steps and techniques)

342 pass on a machine with the local golden sets (335 pass, 2 skip without them: `tests/test_golden_tool.py` and `tests/test_techniques.py` verify the sets in `golden_candidates/`, which are not in git).

The physics equations (absorbance, EA, CD, gCD), their setup values (`MeasurementSetup`) and their uncertainties are in `src/spectralink/core/conventions.py`; `processors/public/colton_math_functions.py` re-exports them under their 1.x names (`EA`, `circular_dichrosim`, `ea_sigma`, ...), so 1.x and 2.0 share one implementation. Constants are in `src/spectralink/core/constants.py` (re-exported by `utils/constants.py`). The 1.x app finds `src/` through `utils/v2_bridge.py` when the package is not installed. The values are interim (adopted 2026-12-17 from the recommendations in `docs/PHYSICS_DECISIONS_2026-12-15.md`); the user will set the final ones after changing the experiment table, at which point processors should build a `MeasurementSetup` from each experiment's metadata. Impedance is set aside (a trial that is on hold). Phase 1's exit still needs the final values and PI-approved golden outputs; candidate golden outputs are made with `tools/golden.py` (Absorption, ABS Temp, EA Voltage and EA Temp so far; no CD data on this machine), and `py tools/golden.py verify --engine 2.0` recomputes them with the 2.0 techniques (`src/spectralink/techniques/`), which reproduce all six. CD, gCD and CD Series are checked against 1.x on synthetic files in `tests/test_techniques.py`. Phase 3 step 5 (`project/`) and step 6 wait for the experiment-table changes. The golden tool keeps a private list of experiments in `golden_candidates/experiments/`.

CI (`.github/workflows/ci.yml`) runs on every push: `uv sync --locked`, `ruff check`, a syntax/undefined-name ruff pass over everything, `lint-imports`, `pytest`, on Windows and Ubuntu with Python 3.11 and 3.13. Run the same locally with `uv run ...` (see README, Development).

## How to work

1. Follow the phases in `docs/ARCHITECTURE.md` ("From the current code to 2.0") in order. Do not start a phase before the previous phase's exit criteria are met.
2. Plan first. For anything beyond a small fix, write the plan, list the files you will touch, and wait for approval.
3. Ask clarifying questions when a request is ambiguous. Say when you are unsure; do not state guesses as facts.
4. Keep the 1.x app runnable (`py main.py`) until the GUI has moved to the new core (Phase 5).
5. Every change comes with tests. Run the full test suite before saying a task is done, and report the pass/fail counts.
6. Work on the restructure branch. Do not push, merge or force anything. When a piece of work is finished, propose a commit message in a code block; commit only when asked.
7. If files need copying, moving or deleting on disk outside normal edits, give PowerShell commands rather than doing it silently.

## Hard rules

- **Physics formulas need explicit approval.** Do not change `EA`, `circular_dichrosim`, gCD, absorbance or impedance formulas (in `processors/public/colton_math_functions.py`, `utils/colton_math.py` or their 2.0 replacements in `core/conventions.py`) without the user approving the exact formula and its derivation. Record the derivation in the docstring and add a hand-calculated test.
- **Raw data is read-only.** Never modify, move or rewrite files under `Data/` or any instrument data folder. Never commit lab data.
- **Layer rule (2.0 code).** `core`, `project`, `io`, `processing`, `techniques`, `models`, `analyses` and `plotting` must not import Qt. Only `gui/` imports PyQt6. The core must not call `matplotlib.use`.
- **No silent fallbacks.** An unknown technique, a missing column or a failed read must raise a clear error, not fall back to absorbance or return empty data.
- **Fit results keep their uncertainties.** Never store a fitted value only in a widget or round it through an integer slider.
- **Never embed tokens or credentials** in code, config or the built app.

## Style

- Python 3.11+, type hints on public functions, docstrings stating units.
- Physical constants come from one module (2.0: `core/constants.py`); use hc = 1239.84193 eV nm, not 1240.
- Prefer small pure functions; GUI code only displays and edits state.
