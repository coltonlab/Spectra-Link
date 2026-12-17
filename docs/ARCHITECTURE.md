# Spectra-Link 2.0 architecture and structure

Source: claude.ai design doc https://claude.ai/artifact/7pCvGWf8dn2XC4MWasiggk (exported 2026-12-15). Edit the doc or this file, but keep them in step.

## Goals and design principles

Spectra-Link 2.0 keeps every feature of the current app but splits it into a GUI-free scientific core and a thin Qt interface. Lab members can then plot reliably, a new data format or experiment needs one file, and the app ships as a signed installer that updates itself from GitHub Releases.

**Who uses it**

- Most users load data, apply standard processing, make publication plots, compare datasets and run existing fits. They never touch code.
- A few maintainers occasionally add an experiment type, a file reader or a fit model.
- Every user needs results they can trust and reproduce months later.

**Features carried over from the current app**

| Area | Current feature | Where it lives in 2.0 |
| --- | --- | --- |
| Data browsing | Local or lab-server (SMB) workspace tree, experiment folders with JSON metadata | `gui/browser` + `core/project` |
| Discovery | Assign scan files to roles (Trans, CD, Blank, voltage and temperature scans) | `gui/discovery` + `techniques/*` |
| Analysis | Absorption, EA voltage and temperature series, CD, CD series, impedance calibration | `techniques/*` + `processing/*` |
| Plot options | Smoothing, cut-offs, nm/eV, normalize, scale, offset, flip sign, colormaps, reference lines | `processing/steps` + `plotting/` |
| Comparison basket | Multi-panel grid overlaying datasets from different experiments | `gui/compare` + `plotting/layout` |
| Modeling | K-analysis, FK, absorption and EA fitters, abs-temp fitter, impedance calibration | `models/*` + `gui/fitting` |
| Export | Figures and processed CSV | `io/export` + `plotting/export` |
| Support | Bug-report dialog, logging, light and dark themes | `gui/app` + `core/logging` |

**Design principles**

1. The core never imports Qt. Anything the GUI can do, a script or notebook can do with the same code.
2. One data object, `Dataset`, flows through every layer. It carries units and provenance.
3. Extension by registration. Readers, techniques, processing steps and fit models register themselves, so adding one never means editing a central list.
4. Fail loudly. An unknown technique, a missing column or an impossible unit is an error the user sees, never a silent fallback.
5. Raw files are read-only. All state lives in versioned metadata next to the data.
6. Every exported number can be traced to its input files, settings, constants and app version.
7. Physics conventions live in one module, each with its derivation and a test.
8. Fits report uncertainties. A parameter is never stored only in a widget.

## Architecture at a glance

Spectra-Link 2.0 has six layers. The GUI, the command line and Jupyter notebooks are three front ends on the same scientific library, so a plot made in a notebook and a plot made in the app use identical code.

Layers (each may import only the layers below it; Qt only in `gui/`):

```text
gui/ (PyQt6)          cli.py          notebooks / scripts
        \                |               /
                    plotting/
               /                 \
        techniques/        models/ + analyses/
        /     |      \               |
  project/   io/   processing/ <-----+
        \     |      /
                core/   (no Qt, no matplotlib)
```

A CI check enforces the arrows: a lower layer that imports a higher one fails the build. Plugins (readers, techniques, steps, models) register themselves in `core/registry.py`, so new ones need no edits elsewhere.

## Repository and package layout

The repository becomes an installable Python package, `spectralink`, under `src/`, plus tests, docs and build scripts. Data never lives in the repo; a small `examples/` set of real lab files is used by tests and tutorials.

```text
Spectra-Link/
├── pyproject.toml              # package metadata, dependencies, entry points, tool config
├── uv.lock                     # exact pinned versions for reproducible builds
├── README.md  CHANGELOG.md  LICENSE  CONTRIBUTING.md
├── src/spectralink/
│   ├── __init__.py             # public API: load(), Project, Dataset, fit(), plot()
│   ├── _version.py             # single version string, read by app, installer, updater
│   │
│   ├── core/                   # NO Qt, NO matplotlib
│   │   ├── dataset.py          # Dataset, Axis, Series: data + units + metadata
│   │   ├── units.py            # nm<->eV, OD/mOD, V, K; one conversion table
│   │   ├── constants.py        # hc = 1239.84193 eV nm, 32980 mdeg/OD, PEM J1 factor ...
│   │   ├── conventions.py      # EA, CD, gCD, absorbance formulas + derivations
│   │   ├── provenance.py       # Provenance record attached to every Dataset/result
│   │   ├── registry.py         # generic plugin registry used by io, techniques, models
│   │   ├── errors.py           # SpectraLinkError, ReaderError, SchemaError, FitError
│   │   └── logging.py          # rotating log in the user data dir
│   │
│   ├── project/                # experiments on disk
│   │   ├── schema.py           # pydantic models for experiment metadata (versioned)
│   │   ├── migrations.py       # v1 JSON (today's files) -> v2, v2 -> v3 ...
│   │   ├── store.py            # atomic read/write, file locking, autosave queue
│   │   ├── workspace.py        # local root, lab-server root, folder tree, search
│   │   └── remote.py           # SMB/network-share discovery (from network_service.py)
│   │
│   ├── io/
│   │   ├── base.py             # Reader ABC: sniff(), read() -> Dataset
│   │   ├── readers/
│   │   │   ├── colton_xls.py   # lab .xls exports (Digikrom + lock-in columns)
│   │   │   ├── oscope_series.py# multi-voltage Oscope files
│   │   │   ├── multi_scan.py   # split multi-scan files (from utils/multi_scan_import.py)
│   │   │   ├── impedance_csv.py
│   │   │   └── generic_table.py# any CSV/TSV/XLSX via a column-mapping profile
│   │   ├── profiles/           # *.toml column maps per instrument setup
│   │   └── export.py           # CSV/XLSX/HDF5 export with provenance header
│   │
│   ├── processing/
│   │   ├── pipeline.py         # Pipeline = ordered list of Steps, serialisable
│   │   └── steps/              # align, phase, absorbance, ea, cd, gcd, smooth,
│   │                           # crop, to_energy, normalize, scale, offset, flip
│   │
│   ├── techniques/             # one file per experiment type
│   │   ├── base.py             # Technique ABC: inputs, pipeline, plot, models, options
│   │   ├── absorption.py  abs_temp_series.py
│   │   ├── ea_voltage_series.py  ea_temp_series.py
│   │   ├── circular_dichroism.py  cd_series.py
│   │   ├── impedance_calibration.py
│   │   └── photoluminescence.py  # stub: declared, raises NotImplemented clearly
│   │
│   ├── models/                 # fitting, NO Qt
│   │   ├── parameters.py       # Parameter / ParameterSet (or lmfit.Parameters)
│   │   ├── engine.py           # fit(), joint fits, bounds, weights, results
│   │   ├── results.py          # FitResult: values, stderr, covariance, chi2, residuals
│   │   └── library/            # gaussian, voigt, urbach, tauc, erf_edge,
│   │                           # aspnes_tdff, airy_fk, power_law, pade, exciton_T,
│   │                           # impedance_rc ...
│   │
│   ├── analyses/               # multi-step workflows built on models
│   │   ├── k_analysis.py       # EA amplitude vs field -> exponent k
│   │   ├── feature_spacing.py  # F^(2/3) peak-spacing analysis
│   │   ├── tauc.py  exciton_binding.py  impedance_calibration.py
│   │
│   ├── plotting/               # matplotlib only, no Qt
│   │   ├── spec.py             # FigureSpec / PanelSpec / TraceSpec (serialisable)
│   │   ├── render.py           # FigureSpec -> matplotlib Figure
│   │   ├── styles/             # *.mplstyle: aps_single, aps_double, acs, talk, screen
│   │   └── export.py           # PNG/PDF/SVG at exact size + sidecar provenance
│   │
│   ├── gui/                    # the ONLY package that imports Qt
│   │   ├── app.py              # QApplication, main window, excepthook, settings
│   │   ├── state.py            # AppState: current project/experiment, undo stack
│   │   ├── workers.py          # QThreadPool jobs for load/process/fit/export
│   │   ├── theme/              # tokens.py, qss.py, palette.py (one colour system)
│   │   ├── widgets/            # canvas, parameter table, option form, toggles
│   │   ├── browser/  discovery/  analysis/  compare/  fitting/
│   │   ├── dialogs/            # bug report, preferences, about, update
│   │   └── updater.py          # check GitHub Releases, download, hand off install
│   │
│   ├── cli.py                  # `spectralink batch ...`, `spectralink migrate ...`
│   └── resources/              # icons, splash, default styles (package data)
│
├── tests/
│   ├── unit/                   # pure functions: conventions, steps, models
│   ├── golden/                 # real lab files + approved outputs (regression)
│   ├── integration/            # project load -> technique -> plot -> export
│   └── gui/                    # pytest-qt smoke tests, run under xvfb in CI
├── examples/                   # small public sample datasets + notebooks
├── docs/                       # user guide, developer guide, physics notes
├── packaging/
│   ├── spectralink.spec        # PyInstaller spec
│   ├── windows/installer.iss   # Inno Setup script
│   └── macos/                  # entitlements, dmg settings, notarisation script
└── .github/workflows/
    ├── ci.yml                  # lint + tests on every push / PR
    └── release.yml             # on tag vX.Y.Z: build, sign, upload installers
```

**Dependency rule.** `core` depends on nothing in the package. `project`, `io` and `processing` depend only on `core`. `techniques`, `models` and `analyses` sit above those, `plotting` above them, and `gui` on top. A CI check (import-linter) fails the build if a lower layer imports a higher one. That keeps Qt out of the science.

## Core data model, units and physics conventions

Every reader returns, every step consumes and every plot draws one object: `Dataset`. Units travel with the numbers, so a conversion happens in exactly one place.

```python
@dataclass(frozen=True)
class Axis:
    values: np.ndarray
    quantity: str          # "wavelength", "energy", "frequency", "voltage"
    unit: str              # "nm", "eV", "Hz", "V"

@dataclass(frozen=True)
class Dataset:
    x: Axis
    y: np.ndarray                      # 1-D, or 2-D for a series (n_series, n_x)
    y_quantity: str                    # "absorbance", "EA", "CD", "gCD", "impedance"
    y_unit: str                        # "OD", "mOD", "mdeg", "", "Ohm"
    series: Axis | None = None         # voltages or temperatures for a series
    y_err: np.ndarray | None = None    # propagated uncertainty, when known
    meta: Mapping[str, Any] = field(default_factory=dict)
    provenance: Provenance = field(default_factory=Provenance.empty)

    def to(self, unit: str) -> "Dataset": ...   # x-axis conversion, e.g. nm -> eV
    def select(self, series_value) -> "Dataset": ...
```

The class is frozen, so a processing step returns a new `Dataset` and appends itself to `provenance`. Nothing is modified in place, which removes a whole class of current bugs where input dicts were mutated and signs flipped twice.

**Units.** `core/units.py` holds one conversion table: nm and eV use hc = 1239.84193 eV nm everywhere, and OD and mOD differ by 1000. The plotting layer reads axis labels from `quantity` and `unit`, so a label can never disagree with the data. The optional `pint` package is not needed; a small explicit table is easier to audit.

**Physics conventions.** `core/conventions.py` is the single home for the lab's measurement formulas. Each function states its derivation, its assumptions and the instrument settings it depends on, and has a unit test with a hand-computed value.

| Function | Computes | Open decision to settle before 2.0 |
| --- | --- | --- |
| `absorbance(I_sample, I_ref)` | A = −log10(I/I0) | Refuse, rather than guess, when no reference is given |
| `electroabsorption(ac, dc, lockin)` | ΔA in mOD | Current code uses ln, not log10 (factor 2.303); RMS-vs-peak and sign convention |
| `circular_dichroism(ac, dc, pem)` | θ in mdeg | PEM retardation argument to J1, direction of the √2 factor, sign; tests and code disagree by −1.72 |
| `dissymmetry_g(theta_mdeg, A)` | g = θ / (32980 A) | Matches current code; tests need the 32980 factor |
| `capacitance_from_z(f, z_imag)` | C = −1/(2π f Z″) | Confirm the stored sign of Z″ |

Instrument settings that enter these formulas (PEM retardation, lock-in output mode, chopper use) become fields in the experiment metadata, with lab defaults. A different instrument setup is then a metadata change, not a code change.

## File readers

Reading a new file format means adding one reader class or, more often, one column-mapping profile. No other code changes.

```python
class Reader(ABC):
    name: ClassVar[str]
    extensions: ClassVar[tuple[str, ...]]

    @classmethod
    def sniff(cls, path: Path) -> float:
        """Confidence 0..1 that this reader understands the file."""

    def read(self, path: Path, profile: Profile | None = None) -> list[RawScan]:
        """Return raw columns + instrument metadata, never processed values."""

@register_reader
class ColtonXlsReader(Reader):
    name = "Colton lab .xls export"
    extensions = (".xls", ".xlsx")
    ...
```

- **`RawScan`** holds the named raw columns (wavelength, X, Y, R, phased X), units and the header metadata the instrument wrote. Phasing and every physics formula happen later, in processing steps, so readers stay simple.
- **Sniffing.** `io.open(path)` asks every registered reader for a confidence and uses the highest. Ties or zero confidence raise a clear `ReaderError` that lists what was tried.
- **Profiles.** Instrument column names such as `"Digikrom Spectr.:0 (?)"` move out of code into TOML profiles in `io/profiles/`. A profile maps file columns to roles (`x`, `ac_x`, `ac_y`, `dc_r`), sets units and footer rows to skip, and replaces the current hard-coded `USE_830` toggle and fixed `skipfooter=3`.
- **Generic table reader.** Any CSV, TSV or XLSX can be imported through a dialog that previews the file, lets the user pick columns and units, and saves the choice as a new profile. This covers most “new instrument” cases with no code.
- **Caching.** Reads are cached by path plus modification time and return immutable data, fixing the current shared mutable cache.
- **Validation.** Readers check monotonic x, NaN runs and length mismatches, and attach warnings that the GUI shows next to the dataset.

**Built-in readers at 2.0**

| Reader | Replaces | Files |
| --- | --- | --- |
| `colton_xls` | `read_colton_files.read_data_simple` | Lab .xls lock-in exports |
| `oscope_series` | `read_voltage_series_data` | Multi-voltage Oscope files |
| `multi_scan` | `utils/multi_scan_import.py` | Files with several scans; split in memory, no `_split_scans` folders written |
| `impedance_csv` | impedance processor loading | `n=` impedance CSVs and `_individual` files |
| `generic_table` | none | Any table via a profile |
| `spectralink_export` | none | Re-import of 2.0 CSV/HDF5 exports, with provenance |

## Techniques and the processing pipeline

A technique is a short declarative file: its named inputs, the ordered processing steps, the options users may change, its default plot and the models that apply. The GUI builds the Discovery table, the settings panel and the Modeling menu from it, so adding an experiment touches one file.

```python
@register_technique
class CircularDichroism(Technique):
    id = "cd"                                   # stable key stored in metadata
    label = "Circular Dichroism (CD)"
    inputs = {
        "trans": Input(role="dc", required=True),
        "cd":    Input(role="ac", required=True),
        "blank": Input(role="reference", required=False),
    }
    instrument = [Setting("pem_retardation_waves", default=0.383),
                  Setting("lockin_output", default="rms")]
    pipeline = [
        Phase("cd"),
        Align("cd", onto="trans"),
        CircularDichroismStep(),                 # calls core.conventions
        Optional(DissymmetryG(), when="show_gcd", needs="blank"),
        Smooth(), Crop(), FlipSign(), Normalize(), Scale(), Offset(), ToEnergy(),
    ]
    default_plot = LinePlot(y_label_from_data=True)
    models = []
```

**Steps.** Each step is a small class with typed options (`Smooth(window=11, poly=3)`), a `run(dataset) -> dataset` method and a `to_dict()` / `from_dict()` pair. Options carry their own UI metadata (label, range, units, tooltip), replacing `ANALYSIS_OPTION_META` in `config/techniques.py`. The shared steps (smooth, crop, normalize, scale, offset, flip, to-energy) exist once instead of being copied into every processor.

**Order is explicit and visible.** The settings panel shows the pipeline as an ordered list, so the user can see that smoothing happens before cropping. A saved experiment stores the exact pipeline that produced its plot.

**Registry.** Techniques are looked up by `id`, never by substring match. Metadata from the current app maps old names (“EA Voltage Series”) to new ids in the migration. An unknown id raises an error the user sees; nothing falls back to absorbance.

**Techniques at 2.0:** Absorption, ABS Temp Series, EA Voltage Series, EA Temp Series, Circular Dichroism, CD Series, Impedance Calibration, and Photoluminescence as a declared stub with a clear “not yet supported” message.

**Running a technique** is the same call from the GUI, a script or the CLI:

```python
import spectralink as sl
exp = sl.Project.open("C:/Data/SpectraLink_Data").experiment("Collaborator/Sample/EA 16K")
ds = exp.process()              # runs the technique's pipeline with saved settings
fig = sl.plot(ds, style="aps_single")
fig.save("ea_16K.pdf")          # writes ea_16K.pdf + ea_16K.provenance.json
```

## Fitting and modeling framework

Fitting is built on lmfit rather than written from scratch. lmfit already provides parameters with bounds, fixed or free flags and expressions, composite models, many minimisers, and standard errors and correlations from the covariance. Spectra-Link adds a lab model library, joint fits across datasets, and a GUI that edits parameters without storing them.

**Layers**

1. **Model functions** in `models/library/` are pure NumPy functions with physical units in their signatures and docstrings: Gaussian, Voigt, error-function edge, Urbach tail, Tauc, Aspnes third-derivative lineshape, Airy-function Franz-Keldysh, power law, Padé, exciton energy versus temperature, RC impedance. Each one exists once and has a test.
2. **Fit specifications** combine models and parameters into a serialisable recipe, for example “exciton Gaussian + band-edge erf + Urbach tail, sharing E0 with the EA first-derivative term”. Specs are saved in the experiment metadata.
3. **Engine.** `models.engine.fit(spec, datasets, weights)` runs single or joint fits through lmfit and returns a `FitResult`.
4. **Analyses** in `analyses/` chain fits into workflows: K-analysis (amplitude versus field gives the exponent k), F^(2/3) feature spacing, Tauc, exciton binding energy, impedance calibration.
5. **GUI** in `gui/fitting/` shows a parameter table and the plot. Sliders are an optional convenience bound to the parameter, never the storage.

**What every FitResult contains**

| Field | Meaning |
| --- | --- |
| `params` | Best value, standard error, bounds, fixed or free, for every parameter |
| `correlation` | Parameter correlation matrix; strong correlations are flagged in the GUI |
| `chi2`, `reduced_chi2`, `aic`, `bic` | Goodness of fit and model comparison |
| `residuals` | Residual array, plotted under the fit by default |
| `x_range`, `weights` | Exactly what data entered the fit |
| `provenance` | Input datasets, spec, engine, lmfit version, app version |

Uncertainties propagate into derived quantities, for example an exciton binding energy from Eg and Eex, through the covariance rather than by adding independent errors in quadrature.

**Fixes this design builds in**

- Values are never rounded through integer sliders, and slider ranges never clip a fitted value.
- Every bound in the GUI matches the bound in the fit, so “initial guess outside bounds” cannot happen.
- Derivative bases (EA as a sum of derivatives of absorption) are computed on the energy grid with correct spacing and keep their physical scale, so the coefficients mean ΔE and Δμ.
- Each fit runs in a background worker, with a Cancel button, so the window never freezes.
- Fits are undoable: every accepted fit is a command on the undo stack.
- Results export as a table (CSV/XLSX) and as a one-paragraph text summary for lab notebooks.

## Plotting, publication figures and comparison

Plotting is the main daily use, so it gets its own layer. A figure is described as data, a `FigureSpec`, and rendered with matplotlib. The same spec drives the on-screen plot, the exported PDF and a re-made figure months later.

```python
FigureSpec(
    style="aps_single",                 # 3.4 in wide, 8 pt fonts, set by the style file
    layout=Grid(rows=2, cols=1, sharex=True),
    panels=[
        Panel(traces=[Trace("Collaborator/Sample/EA 16K", series="all", cmap="viridis")],
              x=AxisSpec(unit="eV", limits=(2.3, 2.6)), colorbar=True),
        Panel(traces=[Trace("Collaborator/Sample/ABS 16K")], x=AxisSpec(unit="eV")),
    ],
    annotations=[VLine(2.45, unit="eV", label="X1")],
    legend="figure",
)
```

**Plotting library.** Matplotlib handles every figure: it gives exact sizes, vector output and journal styles. pyqtgraph stays only for live interactive views where speed matters, such as dragging fit windows over large series. The current mix of matplotlib backends (Qt5Agg, QtAgg) collapses to one QtAgg canvas created by the GUI. The core never calls `matplotlib.use`.

**Styles.** Styles are `.mplstyle` files plus a size preset, so changing journals is one dropdown:

| Style | Width | Use |
| --- | --- | --- |
| `aps_single` | 3.4 in | Physical Review single column |
| `aps_double` | 7.0 in | Physical Review full width |
| `acs_single` | 3.25 in | ACS journals single column |
| `talk` | 10 × 5.6 in | Slides, larger fonts and lines |
| `screen` | window | Interactive work in the app |

Export renders a new figure at the target size with the style's fonts, instead of shrinking the screen figure. That fixes the current export, where fonts are not rescaled. Check the column widths against each journal's current author guidelines before relying on them.

**Plot features carried over and extended**

- Colour by series value (voltage, temperature) with a colorbar, using perceptually uniform, colour-blind-safe maps by default.
- Offsets, normalise, scale, flip, nm or eV axis, zero line, reference lines with labels in either unit.
- Legends per panel or for the whole figure, with a fixed legend so the Comparison crash cannot recur.
- Insets, twin y-axes and shared axes declared in the spec.
- Plot templates: save a spec without data (“EA series, 16 K, APS single”) and apply it to any experiment.

**Comparison basket.** The basket becomes a saved `FigureSpec` whose traces reference experiments by id. Loading a basket never writes to the referenced experiments; per-trace overrides live in the basket file. Panels render in a background worker, with one cached `Dataset` per experiment instead of a new processor per cell.

**Export.** Every saved figure writes a sidecar `*.provenance.json` and, optionally, the plotted data as CSV. The figure can be rebuilt exactly with `spectralink replot figure.provenance.json`.

## Experiment metadata, storage and provenance

The current folder layout and its per-experiment JSON files stay, so the lab keeps its data where it is. The JSON gains a schema version, validation and safe writes.

**Folder layout (unchanged in shape)**

```text
SpectraLink_Data/
└── <Collaborator>/<Sample>/
    ├── JSON/<Experiment>.json        # metadata, schema_version 2
    ├── fits/<Experiment>/*.json      # saved FitResults
    └── figures/                      # exported figures + provenance sidecars
```

Raw instrument files stay in the date folders (`C:/Data/2026-05-06/...`). Metadata stores paths relative to the workspace root, so the same project opens from the lab PC, a laptop or the network share.

**Metadata schema (pydantic)**

```python
class ExperimentMeta(BaseModel):
    schema_version: Literal[2] = 2
    id: UUID
    technique: str                         # technique id, e.g. "ea_voltage_series"
    sample: SampleInfo                     # name, collaborator, substrate, notes
    inputs: dict[str, list[FileRef]]       # role -> files (+ voltage / temperature)
    instrument: dict[str, Any]             # PEM retardation, lock-in mode, ...
    pipeline: list[StepConfig]             # exact processing used
    plot: FigureSpec | None
    fits: list[FitRef]
    created: datetime; modified: datetime; modified_by: str

class FileRef(BaseModel):
    path: PurePosixPath                    # relative to workspace root
    sha256: str                            # detects a changed or replaced raw file
    value: float | None = None             # voltage or temperature for series
```

- **Migration.** `project/migrations.py` upgrades today's files (no `schema_version`) on first open. It keeps a `.v1.bak` copy and logs every change. `spectralink migrate <folder> --dry-run` previews the result for a whole folder.
- **Safe writes.** Keep the current temp-file-then-replace write, add a unique temp name per write and a lock file per experiment, and put every save through one ordered queue. That fixes out-of-order saves and the shared `.json.tmp` collision.
- **No surprise writes.** Opening an experiment, loading a comparison or populating a form never writes. Rename and delete go through the store, which updates the app state so a stale path cannot recreate a file.
- **Autosave.** Pending edits flush when the user switches experiment, changes tab or closes the window.
- **Hashes.** If a raw file's hash no longer matches, the app warns that the data changed since the analysis was saved.

**Provenance record** (attached to every `Dataset`, `FitResult` and exported file):

| Field | Example |
| --- | --- |
| `app_version` | 2.1.0 |
| `git_commit` | a1b2c3d |
| `inputs` | relative paths + sha256 |
| `steps` | ordered step names and options |
| `constants` | hc, 32980, PEM factor actually used |
| `user`, `timestamp`, `platform` | carterms, 2026-12-15T14:30, Windows 11 |

## GUI design

The GUI keeps today's four-tab workflow but only displays and edits state; it calls the core for every computation. Tabs talk through one `AppState` object and Qt signals, never by reading each other's private fields.

**Main window**

| Area | Contents |
| --- | --- |
| Left: Browser | Workspace tree (local or lab server), search and filter by technique, sample, date |
| Tab 1: Data | Discovery: assign files to technique inputs, preview raw columns, instrument settings |
| Tab 2: Plot | Plot canvas + settings panel generated from the technique's steps and options; style and template pickers |
| Tab 3: Fit | Model picker from the technique, parameter table (value, ±error, bounds, fixed), residuals, results panel |
| Tab 4: Compare | Basket grid built from a `FigureSpec`, drag experiments in, per-panel controls |
| Bottom bar | Background job progress, warnings from readers and steps, update notice |

**Behaviour rules**

- **State.** `gui/state.py` owns the current workspace, experiment, open figure and undo stack. Renames and deletes update it first, so no widget holds a stale path.
- **Threads.** Loading, processing, fitting and export run in `QThreadPool` workers with progress and Cancel. Spin boxes and sliders replot after a short debounce, not on every tick.
- **Undo and redo.** Every settings change, file assignment and accepted fit is a `QUndoCommand`.
- **Errors.** A global exception hook shows a dialog with “Copy details” and “Report bug” instead of closing the app. Reader and step warnings show inline next to the dataset.
- **Theme.** One token set in `gui/theme/tokens.py` drives the QSS, the QPalette and plot backgrounds on screen. Exported figures always use the publication style, never the dark theme.
- **Settings.** Preferences (default style, workspace roots, update channel) live in `QSettings`, not files in the app folder.
- **Bug reports.** The report dialog shows exactly what will be sent and lets the user remove paths. It sends in a background thread, to a GitHub issue template or the current form.
- **Input validation.** Every name entered for a folder or experiment goes through the validator before touching the disk.

**Modeling plugins** keep the current lifecycle (mount, `shutdown()`, `deleteLater()`). They receive a `Dataset` and a `FitSpec` from the framework instead of reaching into processors' private methods.

## Packaging, installers and one-click updates

The recommended path: a git tag triggers GitHub Actions, which builds a Windows installer and a macOS disk image and attaches them to a GitHub Release on coltonlab/Spectra-Link. The app checks that Release feed and updates itself from it.

**Build**

- PyInstaller in one-folder mode (faster start-up and easier updating than one-file), from `packaging/spectralink.spec`.
- Windows: Inno Setup wraps the folder into `SpectraLink-Setup-X.Y.Z.exe`, installed per user so no admin rights are needed.
- macOS: a `.app` in a `.dmg`. Build on both Apple Silicon and Intel runners, or one universal build if the dependencies allow it.
- Version comes from `_version.py` and is stamped into the app, the installer, the provenance records and the Release name.

**Release (automated, `.github/workflows/release.yml`)**

1. A maintainer merges to `main`, updates `CHANGELOG.md` and pushes a tag such as `v2.1.0`.
2. CI runs the full test suite, including golden-data tests. A failure stops the release.
3. CI builds the Windows and macOS packages, signs them if certificates are configured, and computes SHA-256 checksums.
4. CI creates the GitHub Release with the installers, `checksums.txt` and the changelog section as release notes.

**Update flow inside the app (version 1: simple and robust)**

1. On start (at most once a day) and from Help, then “Check for updates”, the app asks the GitHub Releases API for the latest release in a background thread.
2. It compares semantic versions. Pre-releases are offered only to users who opt into a “beta” channel in Preferences.
3. If newer, a bar says “Spectra-Link 2.1.0 is available” with the release notes and an **Update** button.
4. Update downloads the installer for the user's platform, verifies its SHA-256 against `checksums.txt`, and asks to restart.
5. The app closes, after flushing autosave, and launches the installer, which replaces the old version and restarts Spectra-Link.
6. If anything fails, the app keeps running the current version and offers the Release page link.

**Version 2 option: delta and signed updates.** [tufup](https://pypi.org/project/tufup/) is the maintained successor to PyUpdater, which was archived in 2022. tufup is built on the TUF security framework and can ship small binary patches between versions. It needs key management and its own metadata files, so adopt it only if download size or update security becomes a real issue.

**Decisions and requirements to confirm**

- **Repo visibility.** The unauthenticated Releases API works only for a public repository. If coltonlab/Spectra-Link stays private, host releases in a separate public repo or on a lab web page, and never embed a GitHub token in the app.
- **Code signing.** Unsigned Windows installers trigger SmartScreen warnings. Unsigned macOS apps are blocked by Gatekeeper unless signed with an Apple Developer ID and notarized. Ask BYU IT whether a university signing certificate or Apple developer account is available.
- **Lab data in the repo.** Done 2026-12-17: `Data/`, the thesis PDF and other data files were removed from the whole git history; lab data stays private.
- **License.** Choose a license (for example MIT or BSD-3) before distributing builds outside the lab.

## Testing, quality and documentation

A lab tool earns trust by producing the same numbers every release. Golden-data tests on real lab files are therefore the centre of the test plan, alongside fast unit tests.

| Test layer | What it checks | Runs |
| --- | --- | --- |
| Unit | Each convention formula against a hand calculation; each step, model and reader on tiny arrays | Every push, under 30 s |
| Golden data | Real files in `tests/golden/` through each technique and saved fit; outputs compared to approved arrays within tolerance | Every push |
| Integration | Open project, then process, plot, fit and export; metadata migration of real v1 JSON files | Every push |
| GUI smoke | pytest-qt: app starts, each tab loads a sample experiment, no exceptions | Every push, under xvfb on Linux |
| Packaged app | The built installer launches and opens an example project | On release tags |

**Changing a golden output** requires a written reason in the pull request, for example “EA now uses log10; values divide by 2.303”. A physics change can therefore never slip in silently.

**Tooling (configured in `pyproject.toml`)**

- `uv` for environments and the lock file (`py -m pip install uv`, then `uv sync`).
- `ruff` for lint and formatting, `mypy` on `core`, `io`, `processing` and `models`.
- `import-linter` for the layer rule; `pre-commit` runs ruff and tests before each commit.
- `pytest`, `pytest-qt`, `pytest-cov`; coverage target 80% on the core packages, none enforced on the GUI.
- GitHub branch protection: `main` accepts only pull requests with passing CI and one review.

**Documentation (`docs/`, built with MkDocs Material and published to GitHub Pages)**

- **User guide:** install and update, workspace setup, plotting walkthrough, comparison figures, fitting, exporting, FAQ.
- **Physics notes:** the derivation behind every formula in `core/conventions.py`, with the instrument settings it assumes.
- **Developer guide:** architecture overview, “add a file reader”, “add a technique”, “add a fit model”, each a worked example under 30 minutes.
- **API reference:** generated from docstrings (mkdocstrings).
- **Changelog:** every user-visible change and every change to a physics result.

## From the current code to 2.0

Build 2.0 alongside 1.x rather than as a big-bang rewrite. The headless core is proven against golden outputs first, then the GUI is moved onto it tab by tab, and lab members keep a working app at every step.

**Where today's code goes**

| Current file or folder | Becomes | Note |
| --- | --- | --- |
| `processors/public/colton_math_functions.py` | `core/conventions.py`, `processing/steps/phase.py` | Formulas only after the CD and EA decisions |
| `processors/public/read_colton_files.py` | `io/readers/colton_xls.py`, `oscope_series.py` + profiles | Hard-coded columns move to TOML |
| `processors/*_processor.py` | `techniques/*.py` + shared `processing/steps` | Duplicated `_process_trace` code disappears |
| `processors/factory.py` | `core/registry.py` | Lookup by id; no silent fallback |
| `config/techniques.py` | technique classes + step option metadata | Generated UI stays |
| `utils/project_manager.py` | `project/store.py`, `project/schema.py` | Atomic write kept, queue and lock added |
| `utils/network_service.py`, base-dir logic in `main.py` | `project/workspace.py`, `project/remote.py` | One implementation |
| `utils/multi_scan_import.py` | `io/readers/multi_scan.py` | Splits in memory |
| `utils/colton_math.py` | `core/conventions.py` (impedance) | NaN stays NaN |
| `modeling_engines/k_analysis/*` | `analyses/k_analysis.py` + `gui/fitting` | Already well separated; template for the rest |
| `modeling_engines/ea_absorption_fitter`, `absorption_fitter`, `abs_temp_fitter_dashboard.py` | `models/library` + `gui/fitting` fit specs | Model functions merge into one library |
| `fk_modeling_dashboard.py`, `ea_bandgap_gui.py` | `models/library/aspnes_tdff.py`, `airy_fk.py` | Fix derivative input and field prefactors |
| `Fit_gand_gap_features.py`, `Exciton_binding_energy_temperature.py`, `tauc fit/` | `analyses/feature_spacing.py`, `exciton_binding.py`, `tauc.py` | Prototypes become tested analyses |
| `impedance_calibration_*` | `techniques/impedance_calibration.py`, `analyses/impedance_calibration.py` | Confirm Z″ sign |
| `ui/*` | `gui/*` | Thin views over `AppState` |
| `processors/public/plot_colton_graphs.py`, `export_colton_data.py` | retired | Replaced by `plotting/` and `io/export.py` |
| `gauss_fit.py`, `carter_test_stuff.py`, `gauss_fit Ubach Tail.py`, `* - Copy.py`, `sidebar copy.py`, `test.py` | deleted | Duplicates and scratch files |
| `Data/`, thesis PDF, scratch CSVs, `last_config.json` | removed from git | Small public samples go to `examples/` |

**Phases and exit criteria**

1. **Settle the physics (1.x).** Decide the CD, EA, gCD and impedance conventions with the lab. Fix them in the current code, update the tests and save golden outputs from real files. *Exit:* all current tests pass; golden outputs approved by the PI.
2. **Repository foundation.** Add `pyproject.toml`, `src/` layout, CI, ruff and the layer check. Move data out of git and delete dead files. *Exit:* CI green on every push.
3. **Headless core.** Build `core`, `project` (with v1-to-v2 migration), `io`, `processing` and `techniques`. *Exit:* every technique reproduces its golden outputs from a script; all lab JSON files migrate cleanly in a dry run.
4. **Plotting and export.** Add `FigureSpec`, styles, export and provenance sidecars. *Exit:* each current plot type can be made from a script at journal size.
5. **GUI on the new core.** Port Browser and Data, then Plot, then Compare onto `AppState`, workers and undo. *Exit:* lab members use 2.0 for a week of normal plotting with no blocking bugs.
6. **Fitting framework.** Add the lmfit engine, model library and analyses, then port the modeling dashboards starting with K-analysis. *Exit:* every current fit reproduces its result and now reports uncertainties.
7. **Distribution.** Add the release workflow, installers, signing (if available) and the in-app updater. *Exit:* a lab member installs 2.0 and updates to 2.0.1 with one click.
8. **Documentation and 2.0 release.** Write the user and developer guides; tag `v2.0.0`. *Exit:* a new lab member installs it and makes a publication figure from the guide alone.
