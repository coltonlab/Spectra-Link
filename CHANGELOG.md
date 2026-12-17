# Changelog

Every user-visible change, and every change to a physics result, is listed here
(docs/ARCHITECTURE.md, "Testing, quality and documentation").

## Unreleased (v2-restructure branch)

### Changes to physics results

- **hc for nm ↔ eV is now 1239.84193 eV nm everywhere** (`utils/constants.py`).
  Before, 1240 and 1239.84 were mixed: energies computed with 1240 drop by
  about 0.013 % (≈ 0.3 meV at 2.5 eV).
- **Undefined points are NaN instead of being filled in.** Absorbance where
  I/I₀ ≤ 0 or is not finite, and EA/CD points where the DC signal is zero, are
  now gaps (with a logged warning). Before, they were computed with a 1e-9
  substitute. Valid points are unchanged; normalisation ignores the gaps.
- **No silent fallbacks.** An unknown technique, or Photoluminescence, raises
  a clear error instead of being processed as absorbance.
- **Fits keep their uncertainties.** The absorption, ABS-temperature and EA
  absorption fitters store exact fitted values (no longer rounded to the slider
  grid or clipped to the slider range) and report value ± 1σ from the fit
  covariance, with reduced χ²; errors are saved with the experiment.
- **Tauc auto-fit** picks the window of ≥ 10 points with the smallest band-gap
  uncertainty σ(E_g) (it used to maximise R², which favoured tiny windows) and
  reports E_g ± σ.
- **k-analysis** fails loudly when all voltages are identical, reports Cook's
  distance, and the peak fit keeps its covariance.

### Known problems

- **Impedance: R and X columns are read as G and B in Parallel mode.** The
  lab's meter writes G and B under the R and X headers, so Parallel mode
  reads them that way (as before this branch; an interim change that raised
  an error instead stopped every impedance file from loading). The Analysis
  tab now shows a warning when it does this. In files where the meter
  switches to R and X in ohms (|Z| below about 1 kOhm, usually above
  150 kHz) those rows are still wrong, and the circuit model saved with an
  experiment is not read (every experiment runs as Parallel). Waiting for the
  lab's answer: `docs/PHYSICS_DECISIONS_2026-12-15.md`, section 4. A file
  with neither G/B nor R/X columns raises an error.

### Fixed

- Crashes: comparison "Global Figure Legend", removed `cm.get_cmap`,
  `template_engine` logger, feature-spacing fits with two fields, discovery
  edits hitting the wrong row after a row was removed.
- Unhandled exceptions show a dialog (with "Report bug...") instead of closing
  the app.
- Raw data is never written: multi-scan files are split in memory, not into
  `_split_scans` folders next to the data.
- Metadata saves: opening an experiment no longer rewrites its JSON; pending
  edits are saved on switch, tab change, rename and close; saves can no longer
  overwrite a newer save or recreate a renamed/deleted experiment; loading a
  comparison basket no longer overwrites experiments' settings.
- Folder and experiment names are validated before touching the disk.
- Importing a fitting dashboard no longer switches the matplotlib backend for
  the whole app; invalid escape sequences removed.

### Changed

- Exciton binding-energy tool: uncertainties are entered, shown and exported
  in meV (labels and CSV header say so).
- Bug-report dialog shows exactly what will be sent, can leave out file paths,
  replaces the home folder with `~`, and sends in the background.
- The Franz-Keldysh tools show an "under construction" notice.
- `processors/public/export_colton_data.py` and `plot_colton_graphs.py` are
  retired (they called functions that no longer exist) and raise on import.

### Repository

- `pyproject.toml` (package `spectralink`, `src/` layout, uv lock file),
  GitHub Actions CI (ruff, import-linter layer rule, tests on Windows and
  Ubuntu, Python 3.11 and 3.13), `src/spectralink` layer skeleton.
- Lab data, a thesis PDF and scratch files removed from git (still in history).
- `tools/golden.py` makes candidate golden outputs from real experiments
  (values, input hashes, formula, code commit) for PI approval and verifies
  them; the sets stay out of git in `golden_candidates/`.
