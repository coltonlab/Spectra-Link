# Changelog

Every user-visible change, and every change to a physics result, is listed here
(docs/ARCHITECTURE.md, "Testing, quality and documentation").

## Unreleased (v2-restructure branch)

### Changes to physics results

All four equations below, and the setup values they use, are now in
`src/spectralink/core/conventions.py` (`MeasurementSetup`), re-exported for 1.x
by `processors/public/colton_math_functions.py`. The setup
values are interim (2026-12-17) until the experiment table records each
setup; see `docs/PHYSICS_DECISIONS_2026-12-15.md`.

- **EA is ΔA in mOD: −1000·s·log10(1 + c_ac·X / (c_dc·T)).** Before:
  +1000·ln(1 + X/T). Interim values: c_ac = √2 (lock-in RMS), c_dc = π/√2 (T
  is the lock-in R of chopped light), s = −1 (the sign plots already had). EA
  values are 3.62 times smaller with the same sign (350 V at 435 nm, 16 K:
  −7.285 → −2.012 mOD), and T is now read from the lock-in R column. Peak
  positions and K-analysis exponents do not change; saved EA fit amplitudes
  were fitted to the old scale and need refitting.
- **CD is θ = s·32982.1·c_ac·X / (ln10·J1(δ0)·c_dc·V) mdeg.** The PEM argument
  is 2π·0.383 rad (0.383 waves; was 0.383π), the √2 now multiplies the RMS
  reading, and the chopped-DC factor π/√2 is included. CD values are 0.866
  times the old ones, same sign.
- **gCD is ΔA/A with one constant, 32982.1 mdeg/OD** (was 32980): 0.866 times
  the old values, following CD. Points with A ≤ 0 are gaps.
- **Absorbance needs a blank.** Without one, Absorption and ABS Temp Series
  show an error instead of −log10(volts). Signals are used as measured: a
  negative point is a gap instead of being made positive with |V|.
- **hc for nm ↔ eV is now 1239.84193 eV nm everywhere** (`src/spectralink/core/constants.py`).
  Before, 1240 and 1239.84 were mixed: energies computed with 1240 drop by
  about 0.013 % (≈ 0.3 meV at 2.5 eV).
- **Undefined points are NaN instead of being filled in.** Absorbance where
  I/I₀ ≤ 0 or is not finite, and EA/CD points where the DC signal is zero, are
  now gaps (with a logged warning). Before, they were computed with a 1e-9
  substitute. Valid points are unchanged; normalisation ignores the gaps.
- **No silent fallbacks.** An unknown technique, or Photoluminescence, raises
  a clear error instead of being processed as absorbance.
- **Fits use the measured data, not the plotted trace.** The modeling tab,
  K-analysis, the absorption, ABS-temperature and EA-absorption fitters now
  fit the physics quantity with only the wavelength window applied
  (`processors/fit_input.py`). Before, the plot's smoothing, normalise-to-peak,
  scaling factor, trace offset and sign flip reached the fit, so amplitudes
  and their uncertainties described the smoothed, rescaled curve. The fit
  x-axis is now always eV, which every fit dashboard assumes (before, it was
  nm when "convert to eV" was off). Points that are not finite are left out of
  the fit. Fits made with display options on will give different results;
  K-analysis ranges saved in nm need redrawing.
- **Scans are combined only where they overlap.** When the DC, blank or
  Trans scan is interpolated onto the AC or sample wavelengths, points
  outside its range are now gaps, with a warning that counts them. Before,
  the end value was repeated across the missing range. Scans that do not
  overlap at all are an error, and a scan recorded with decreasing
  wavelengths is sorted first; before, interpolating one gave wrong values
  with no error. Experiments whose scans cover the same range are unchanged.
- **Two-lock-in files: the lock-in is a setting.** `analysis_settings
  ["dual_lock_in"]` = "830" (default, as before) or "810" picks which lock-in's
  X, Y, R columns are read. An unknown value is an error. Before, the choice
  was a hard-coded toggle in `read_colton_files.py`.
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
- **Per-file phasing can flip a scan's sign near ±90°.** `phase_data`
  searches for the angle on a grid that ends at ±90.2°, and its refinement
  can step past the edge: a scan whose angle is +88° comes out at −92°, the
  equivalent angle with the opposite sign. EA Voltage and EA Temp series now
  warn when a scan's angle is within 10° of ±90°; Phase Mode "Per series"
  avoids it for voltage series. The lab's 2026 scans sit at 1–11°.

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

- **EA Temp and EA Voltage Series exports keep each scan's own wavelengths.**
  Before, every trace was written next to the first scan's wavelengths: scans with
  equally many points on a different grid were paired with the wrong
  wavelengths, and scans of different lengths could not be exported. Scans
  that do not share one grid now get their own wavelength (or energy) column.
  EA values are unchanged. Re-export older EA CSVs whose scans were not
  recorded on the same wavelengths.
- **EA Voltage Series export keeps repeated voltages.** Before, a second scan
  at the same voltage replaced the first in the CSV; now it is labelled "#2".

### Changed

- Exciton binding-energy tool: uncertainties are entered, shown and exported
  in meV (labels and CSV header say so).
- Bug-report dialog shows exactly what will be sent, can leave out file paths,
  replaces the home folder with `~`, and sends in the background.
- The Franz-Keldysh tools show an "under construction" notice.
- `processors/public/export_colton_data.py` and `plot_colton_graphs.py` are
  retired (they called functions that no longer exist) and raise on import.
- The physics equations, setup values, uncertainties and constants moved to
  the 2.0 core (`src/spectralink/core/conventions.py`, `constants.py`,
  `units.py`). The 1.x modules re-export them under their old names, so both
  versions use one implementation; the code is unchanged and results are
  identical. The 1.x app finds the package through `utils/v2_bridge.py`, and
  the PyInstaller spec now includes `src/`.
- The acquisition-settings parser moved to `src/spectralink/io/acquisition.py`
  (re-exported by `processors/public/acquisition_settings.py`). It now also
  reads the footer ("Scan k of n completed") of Oscope voltage-series files.
- `series_phase_angle` and `rotate_lock_in` (Phase Mode 'Per series') moved to
  `src/spectralink/processing/steps/phase.py`; 1.x re-exports them. No change
  in results.
- `tools/golden.py verify --engine 2.0` recomputes the golden sets with the
  2.0 techniques.

### Added

- **ABS Temp Series data export.** "Export Data" writes the plotted absorbance
  of every temperature to one CSV, laid out like the EA Temp Series export.
  A failed ABS Temp, EA Temp or EA Voltage Series export now says why.

- **Per-point uncertainties (1σ).** Each lock-in scan's noise is estimated
  from its quadrature channel (σ = std(diff Y′)/√2, `cmf.lock_in_noise`) and
  propagated to first order through the equations (`absorbance_sigma`,
  `ea_sigma`, `cd_sigma`, `gcd_sigma`; derivations and hand values in the
  docstrings, checked against Monte Carlo). Absorption, ABS Temp, EA Voltage,
  EA Temp and CD/gCD traces carry `absorbance_sigma`, `ea_sigma` or
  `cd_sigma` (None when a file has no phased Y). Values are unchanged; plots,
  exports and fits do not use σ yet. On the lab's 2026 EA series σ is
  0.5–0.9 µOD, a peak signal-to-noise of 30–120 (weak series) and 800–2800.

- **Phase Mode (EA Voltage Series).** "Per file" (default, as before) phases
  each lock-in scan on its own; "Per series" uses one angle for all voltage
  scans, from all of them together with each scan's mean removed, so the
  strong scans set it and weak scans no longer pick a noise-driven angle
  (`cmf.series_phase_angle`, closed form, derivation in the docstring).
  Every EA trace now records the angle used (`phase_angle_deg`). On the lab's
  2026 series the per-file angles spread over 1–5° (16 K) and 5–11° (300 K);
  "Per series" changes peak EA by up to 2 % on the noisiest low-voltage scans
  and by under 0.03 % on strong ones.

- `processors/public/acquisition_settings.py` reads what the scan program
  recorded about each scan: the file header (slits, lock-in model, serial,
  time constant, reference frequency, sensitivity, phase, dwell time), the
  footer (scans completed) and the `Settings/` files (`.reader`, `.scanner`,
  `.xml.scanreader`: scanner and reader choice). Disagreements between the
  header and a settings file are reported. `suggest_measurement_setup` turns
  an experiment's AC and DC scan settings into suggested `MeasurementSetup`
  factors (c_ac, c_dc), each with its reason, lists what the files cannot
  determine (PEM retardation, signs, A_min) and notes things to check, such as
  dwell times shorter than about 5 lock-in time constants. It changes no
  processing; it is there to fill in the experiment table.

### Repository

- `pyproject.toml` (package `spectralink`, `src/` layout, uv lock file),
  GitHub Actions CI (ruff, import-linter layer rule, tests on Windows and
  Ubuntu, Python 3.11 and 3.13), `src/spectralink` layer skeleton.
- Lab data, a thesis PDF and scratch files removed from git, and on
  2026-12-17 from the whole history (force-pushed; old clones must not be
  pushed).
- `tools/golden.py` makes candidate golden outputs from real experiments
  (values, input hashes, formula, code commit) for PI approval and verifies
  them; the sets stay out of git in `golden_candidates/`. It covers every
  settled technique (Absorption, ABS Temp, EA Voltage, EA Temp, CD and CD
  Series, with a gCD set when the experiment has a blank), stores each
  point's 1σ and the MeasurementSetup values used, and verifies both.
