"""Dataset metadata helpers shared by the steps (warnings travel in meta)."""

from __future__ import annotations

from dataclasses import replace

from spectralink.core.dataset import Dataset


def warnings_of(*datasets: Dataset) -> tuple[str, ...]:
    """The warnings of the datasets, in order, without repeats."""
    out: list[str] = []
    for ds in datasets:
        for w in ds.meta.get("warnings", ()):
            if w not in out:
                out.append(w)
    return tuple(out)


def add_warnings(ds: Dataset, *messages: str | None) -> Dataset:
    """``ds`` with messages appended to meta['warnings'] (None entries are skipped)."""
    new = [m for m in messages if m]
    if not new:
        return ds
    old = list(ds.meta.get("warnings", ()))
    return replace(ds, meta={**ds.meta, "warnings": tuple(old + [m for m in new if m not in old])})
