"""Golden outputs: what the 1.x processors compute from real lab files, for PI review.

A golden set stores, for one experiment, the physics quantity each trace is
computed to (before display options such as smoothing, cropping, offsets or
normalisation), plus a manifest: the SHA-256 of every input file, the
technique, the formula, the code commit and a status ("candidate" until the PI
approves it). Phase 1 asks for approved golden outputs; Phase 3's exit is that
the new core reproduces them.

Sets are written to golden_candidates/ (ignored by git): they are derived from
lab data, which stays out of the repository until the PI decides what is public.
Raw data is only read.

Each set also stores the 1-sigma uncertainty of every point when the
processor gives one, and the MeasurementSetup values the formula used (interim
until the experiment table records each setup). CD experiments with a blank
give two sets: CD (mdeg) and gCD (dimensionless).

Usage (from the repo root):
    py tools/golden.py make  <experiment.json> [...]   # write candidate sets
    py tools/golden.py verify [<set folder> ...]       # recompute and compare
    py tools/golden.py verify --engine 2.0 [...]       # the same with the 2.0 techniques
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import hashlib
import inspect
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

REPO = Path(__file__).resolve().parents[1]
GOLDEN_DIR = REPO / "golden_candidates"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

_ABSORBANCE = {
    "y_key": "absorbance",
    "y_unit": "OD",
    "formula": "A = -log10(I_sample / I_blank), blank interpolated onto the sample wavelengths",
}
_EA = {
    "y_key": "ea",
    "y_unit": "mOD",
    "formula": "dA = -1000 s_EA log10(1 + c_ac X / (c_dc T)); X = phased lock-in X of the AC scan "
               "(phased per file), T = lock-in R of the Trans scan interpolated onto X",
}
_CD = {
    "y_key": "cd",
    "y_unit": "mdeg",
    "formula": "theta = s_CD K c_ac X / (ln10 J1(2 pi r) c_dc V), K = 32982.1 mdeg/OD; X = phased "
               "lock-in X of the CD scan, V = lock-in R of the Trans scan",
}
_GCD = {
    "y_key": "cd",
    "y_unit": "1",
    "formula": "g = theta / (K A), A = -log10(V_trans / V_blank); NaN where A <= A_min",
    "settings": {"show_gcd": True},
    "requires": "blank_file",
}

# Techniques whose formula is settled (docs/PHYSICS_DECISIONS_2026-12-15.md;
# EA, CD and gCD with interim setup values since 2026-12-17). Each technique
# lists its variants: name -> spec. Impedance waits for the lab's answer.
SETTLED = {
    "Absorption": {"": _ABSORBANCE},
    "ABS Temp Series": {"": _ABSORBANCE},
    "EA Voltage Series": {"": _EA},
    "EA Temp Series": {"": _EA},
    "Circular Dichroism (CD)": {"": _CD, "gCD": _GCD},
    "CD Series": {"": _CD, "gCD": _GCD},
}
RTOL = 1e-12


class GoldenError(Exception):
    """A golden set cannot be made or does not verify."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def input_files(data_files) -> list[Path]:
    """Every file path referenced in an experiment's data_files block."""
    found: list[Path] = []

    def is_path_key(key: str) -> bool:
        return key in ("path", "file") or key.endswith(("_file", "_files"))

    def walk(node, key: str = ""):
        if isinstance(node, str):
            if node and is_path_key(key):
                found.append(Path(node.split("|")[0]))   # multi-scan refs: <file>|scan<N>
        elif isinstance(node, dict):
            for child_key, value in node.items():
                walk(value, child_key)
        elif isinstance(node, list):
            for item in node:
                walk(item, key)

    walk(data_files)
    return sorted(set(found))


def technique_of(metadata: dict) -> str:
    core = metadata.get("core") or {}
    technique = core.get("technique") if isinstance(core, dict) else None
    if not technique:
        raise GoldenError("The experiment JSON has no core.technique.")
    return technique


def variants_of(technique: str) -> dict:
    """The golden variants of a settled technique; raises GoldenError otherwise."""
    if technique not in SETTLED:
        raise GoldenError(f"{technique}: formula not settled yet, no golden output (see the decision brief).")
    return SETTLED[technique]


def compute(metadata: dict, json_path: Path, base_dir: Path, variant: str = "") -> list[dict]:
    """Run the 1.x processor; returns [{label, x (nm), y, sigma or None}] per trace."""
    from processors.factory import get_processor

    technique = technique_of(metadata)
    spec = variants_of(technique).get(variant)
    if spec is None:
        raise GoldenError(f"{technique} has no golden variant {variant!r}.")
    processor = get_processor(technique, SimpleNamespace(base_dir=str(base_dir)))
    settings = dict(spec.get("settings", {}))
    if "json_path" in inspect.signature(processor._load_traces).parameters:
        traces = processor._load_traces(metadata, json_path=str(json_path), settings=settings)
    else:
        traces = processor._load_traces(metadata, settings=settings)
    if not traces:
        raise GoldenError(f"{json_path.name}: the processor returned no traces.")
    y_key = spec["y_key"]
    out = []
    for i, t in enumerate(traces):
        sigma = t.get(f"{y_key}_sigma")
        out.append({
            "label": str(t.get("label", f"trace {i}")),
            "x": np.asarray(t["wavelengths"], dtype=float),
            "y": np.asarray(t[y_key], dtype=float),
            "sigma": None if sigma is None else np.asarray(sigma, dtype=float),
        })
    return out


def compute_v2(metadata: dict, json_path: Path, base_dir: Path, variant: str = "") -> list[dict]:
    """Run the 2.0 technique; the same output as compute()."""
    import utils.v2_bridge  # noqa: F401  (src/ on the path)
    from spectralink.techniques import ExperimentInput, get_technique

    technique = technique_of(metadata)
    spec = variants_of(technique).get(variant)
    if spec is None:
        raise GoldenError(f"{technique} has no golden variant {variant!r}.")
    experiment = ExperimentInput(metadata, Path(base_dir), Path(json_path))
    result = get_technique(technique)(experiment, settings=dict(spec.get("settings", {}))).traces()
    return [
        {
            "label": str(t.meta.get("label", f"trace {i}")),
            "x": np.asarray(t.x.values, dtype=float),
            "y": np.asarray(t.y, dtype=float),
            "sigma": None if t.y_err is None else np.asarray(t.y_err, dtype=float),
        }
        for i, t in enumerate(result.traces)
    ]


#: Code that can recompute a golden set: engine -> name of its compute function.
ENGINES = {"1.x": "compute", "2.0": "compute_v2"}


def setup_values() -> dict:
    """The MeasurementSetup the formulas use now (interim values)."""
    from processors.public.colton_math_functions import DEFAULT_SETUP

    return dataclasses.asdict(DEFAULT_SETUP)


def code_version() -> dict:
    def git(*args):
        out = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
        return out.stdout.strip()

    dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    return {"commit": git("rev-parse", "HEAD"), "dirty": dirty}


def make(json_path: Path, out_root: Path = GOLDEN_DIR, base_dir: Path | None = None) -> list[Path]:
    """Write the candidate golden sets of one experiment (one per variant); returns their folders.

    A variant that needs a file the experiment does not have (gCD without a
    blank) is skipped.
    """
    metadata = json.loads(json_path.read_text(encoding="utf-8"))
    technique = technique_of(metadata)
    data_files = metadata.get("data_files", {})
    files = input_files(data_files)
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        raise GoldenError(f"{json_path.name}: input files not found: {missing}")
    base_dir = base_dir or json_path.parent
    folders = []
    for variant, spec in variants_of(technique).items():
        if spec.get("requires") and not data_files.get(spec["requires"]):
            continue
        folders.append(
            _make_variant(json_path, metadata, technique, variant, spec, files, out_root, base_dir)
        )
    return folders


def _make_variant(json_path, metadata, technique, variant, spec, files, out_root, base_dir) -> Path:
    traces = compute(metadata, json_path, base_dir, variant)
    y_header = f"{spec['y_key']}_{spec['y_unit']}"
    name = f"{technique} {variant}".strip()

    folder = out_root / f"{name} - {json_path.stem}"
    folder.mkdir(parents=True, exist_ok=True)
    for i, trace in enumerate(traces):
        with (folder / f"trace_{i}.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            sigma = trace.get("sigma")
            if sigma is None:
                writer.writerow(["wavelength_nm", y_header])
                rows = zip(trace["x"], trace["y"], strict=True)
            else:
                writer.writerow(["wavelength_nm", y_header, f"sigma_{y_header}"])
                rows = zip(trace["x"], trace["y"], sigma, strict=True)
            writer.writerows([repr(float(v)) for v in row] for row in rows)

    manifest = {
        "status": "candidate",            # the PI changes this to "approved"
        "approved_by": None,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "experiment_json": str(json_path),
        "base_dir": str(base_dir),
        "technique": technique,
        "variant": variant,
        "formula": spec["formula"],
        "y_unit": spec["y_unit"],
        "settings": dict(spec.get("settings", {})),   # raw quantity, before display options
        "setup": setup_values(),
        "code": code_version(),
        "inputs": [{"path": str(p), "sha256": sha256(p), "bytes": p.stat().st_size} for p in files],
        "traces": [
            {
                "file": f"trace_{i}.csv",
                "label": t["label"],
                "points": int(t["x"].size),
                "nan_points": int(np.isnan(t["y"]).sum()),
                "x_range_nm": [float(np.nanmin(t["x"])), float(np.nanmax(t["x"]))],
                "y_range": [float(np.nanmin(t["y"])), float(np.nanmax(t["y"]))],
            }
            for i, t in enumerate(traces)
        ],
        "tolerance": {"rtol": RTOL, "nan": "must match exactly"},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return folder


def read_columns(path: Path) -> np.ndarray:
    """All columns of a trace CSV as a (rows, columns) array."""
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    width = len(rows[0])
    return np.array([[float(v) for v in row] for row in rows[1:]], dtype=float).reshape(-1, width)


def read_trace(path: Path) -> tuple[np.ndarray, np.ndarray]:
    data = read_columns(path)
    return data[:, 0], data[:, 1]


def _compare(name: str, what: str, new: np.ndarray, ref: np.ndarray) -> list[str]:
    if not np.array_equal(np.isnan(new), np.isnan(ref)):
        return [f"{name}: NaN positions differ ({what})"]
    ok = ~np.isnan(ref)
    if np.allclose(new[ok], ref[ok], rtol=RTOL, atol=0):
        return []
    worst = np.nanmax(np.abs(new[ok] - ref[ok]) / np.maximum(np.abs(ref[ok]), 1e-300))
    return [f"{name}: {what} differ (max relative difference {worst:.3g})"]


def verify(folder: Path, engine: str = "1.x") -> list[str]:
    """Recompute a golden set with the 1.x or 2.0 code; returns the differences (empty = reproduces)."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for item in manifest["inputs"]:
        path = Path(item["path"])
        if not path.is_file():
            raise FileNotFoundError(path)
        if sha256(path) != item["sha256"]:
            problems.append(f"input changed: {path}")
    json_path = Path(manifest["experiment_json"])
    metadata = json.loads(json_path.read_text(encoding="utf-8"))
    compute_with = globals()[ENGINES[engine]]
    traces = compute_with(metadata, json_path, Path(manifest.get("base_dir") or json_path.parent),
                          manifest.get("variant", ""))
    if len(traces) != len(manifest["traces"]):
        return [*problems, f"{len(traces)} traces, golden set has {len(manifest['traces'])}"]
    for trace, info in zip(traces, manifest["traces"], strict=True):
        ref = read_columns(folder / info["file"])
        name = info["file"]
        if trace["x"].shape != ref[:, 0].shape:
            problems.append(f"{name}: {trace['x'].size} points, golden has {ref.shape[0]}")
            continue
        problems += _compare(name, "wavelengths", trace["x"], ref[:, 0])
        problems += _compare(name, "values", trace["y"], ref[:, 1])
        has_sigma = ref.shape[1] > 2
        if has_sigma != (trace.get("sigma") is not None):
            problems.append(f"{name}: uncertainty {'missing' if has_sigma else 'not in the golden set'}")
        elif has_sigma:
            problems += _compare(name, "uncertainties", trace["sigma"], ref[:, 2])
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_make = sub.add_parser("make", help="write candidate golden sets")
    p_make.add_argument("experiments", nargs="+", type=Path)
    p_make.add_argument("--base-dir", type=Path, default=None, help="root for relative data paths")
    p_verify = sub.add_parser("verify", help="recompute golden sets and compare")
    p_verify.add_argument("folders", nargs="*", type=Path)
    p_verify.add_argument("--engine", choices=sorted(ENGINES), default="1.x", help="code to recompute with")
    args = parser.parse_args(argv)

    if args.command == "make":
        for path in args.experiments:
            for folder in make(path, base_dir=args.base_dir):
                print(f"wrote {folder}")
        return 0
    folders = args.folders or sorted(p.parent for p in GOLDEN_DIR.glob("*/manifest.json"))
    failed = 0
    for folder in folders:
        problems = verify(folder, args.engine)
        print(f"{'OK  ' if not problems else 'FAIL'} {folder.name}")
        for line in problems:
            print(f"     {line}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
