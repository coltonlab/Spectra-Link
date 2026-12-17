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

Usage (from the repo root):
    py tools/golden.py make  <experiment.json> [...]   # write candidate sets
    py tools/golden.py verify [<set folder> ...]       # recompute and compare
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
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

# Techniques whose formula is settled (docs/PHYSICS_DECISIONS_2026-12-15.md).
# EA, CD/gCD and impedance capacitance join once the lab has decided them.
SETTLED = {
    "Absorption": {
        "y_key": "absorbance",
        "y_unit": "OD",
        "formula": "A = -log10(I_sample / I_blank), blank interpolated onto the sample wavelengths",
    },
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


def compute(metadata: dict, json_path: Path, base_dir: Path) -> list[dict]:
    """Run the 1.x processor; returns [{label, x (nm), y}] per trace."""
    from processors.factory import get_processor

    technique = technique_of(metadata)
    if technique not in SETTLED:
        raise GoldenError(f"{technique}: formula not settled yet, no golden output (see the decision brief).")
    processor = get_processor(technique, SimpleNamespace(base_dir=str(base_dir)))
    traces = processor._load_traces(metadata, str(json_path), settings={})
    if not traces:
        raise GoldenError(f"{json_path.name}: the processor returned no traces.")
    y_key = SETTLED[technique]["y_key"]
    return [
        {
            "label": str(t.get("label", f"trace {i}")),
            "x": np.asarray(t["wavelengths"], dtype=float),
            "y": np.asarray(t[y_key], dtype=float),
        }
        for i, t in enumerate(traces)
    ]


def code_version() -> dict:
    def git(*args):
        out = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
        return out.stdout.strip()

    dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    return {"commit": git("rev-parse", "HEAD"), "dirty": dirty}


def make(json_path: Path, out_root: Path = GOLDEN_DIR, base_dir: Path | None = None) -> Path:
    """Write one candidate golden set; returns its folder."""
    metadata = json.loads(json_path.read_text(encoding="utf-8"))
    technique = technique_of(metadata)
    files = input_files(metadata.get("data_files", {}))
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        raise GoldenError(f"{json_path.name}: input files not found: {missing}")
    base_dir = base_dir or json_path.parent
    traces = compute(metadata, json_path, base_dir)
    y_header = f"{SETTLED[technique]['y_key']}_{SETTLED[technique]['y_unit']}"

    folder = out_root / f"{technique} - {json_path.stem}"
    folder.mkdir(parents=True, exist_ok=True)
    for i, trace in enumerate(traces):
        with (folder / f"trace_{i}.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["wavelength_nm", y_header])
            pairs = zip(trace["x"], trace["y"], strict=True)
            writer.writerows((repr(float(x)), repr(float(y))) for x, y in pairs)

    manifest = {
        "status": "candidate",            # the PI changes this to "approved"
        "approved_by": None,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "experiment_json": str(json_path),
        "base_dir": str(base_dir),
        "technique": technique,
        "formula": SETTLED[technique]["formula"],
        "y_unit": SETTLED[technique]["y_unit"],
        "settings": "none (raw computed quantity, before display options)",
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


def read_trace(path: Path) -> tuple[np.ndarray, np.ndarray]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))[1:]
    data = np.array([[float(a), float(b)] for a, b in rows], dtype=float).reshape(-1, 2)
    return data[:, 0], data[:, 1]


def verify(folder: Path) -> list[str]:
    """Recompute a golden set; returns a list of differences (empty = reproduces)."""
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
    traces = compute(metadata, json_path, Path(manifest.get("base_dir") or json_path.parent))
    if len(traces) != len(manifest["traces"]):
        return [*problems, f"{len(traces)} traces, golden set has {len(manifest['traces'])}"]
    for trace, info in zip(traces, manifest["traces"], strict=True):
        x_ref, y_ref = read_trace(folder / info["file"])
        if trace["x"].shape != x_ref.shape:
            problems.append(f"{info['file']}: {trace['x'].size} points, golden has {x_ref.size}")
            continue
        if not np.array_equal(np.isnan(trace["y"]), np.isnan(y_ref)):
            problems.append(f"{info['file']}: NaN positions differ")
        ok = ~np.isnan(y_ref)
        if not np.allclose(trace["x"], x_ref, rtol=RTOL, atol=0):
            problems.append(f"{info['file']}: wavelengths differ")
        if not np.allclose(trace["y"][ok], y_ref[ok], rtol=RTOL, atol=0):
            worst = np.nanmax(np.abs(trace["y"][ok] - y_ref[ok]) / np.maximum(np.abs(y_ref[ok]), 1e-300))
            problems.append(f"{info['file']}: values differ (max relative difference {worst:.3g})")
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
    args = parser.parse_args(argv)

    if args.command == "make":
        for path in args.experiments:
            folder = make(path, base_dir=args.base_dir)
            print(f"wrote {folder}")
        return 0
    folders = args.folders or sorted(p.parent for p in GOLDEN_DIR.glob("*/manifest.json"))
    failed = 0
    for folder in folders:
        problems = verify(folder)
        print(f"{'OK  ' if not problems else 'FAIL'} {folder.name}")
        for line in problems:
            print(f"     {line}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
