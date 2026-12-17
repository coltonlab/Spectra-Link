"""Files with several scans side by side (one column group per scan).

Replaces utils/multi_scan_import.py for 2.0. The column row is a profile's
header repeated two or more times; each group with data is one RawScan whose
source is ``'<file>|scan<N>'`` (N counts groups from 1). Nothing is written to
disk. A group whose wavelengths take fewer than two distinct values is empty
and is skipped, as in 1.x. Rows at the end of a group with no values (a
shorter scan) are dropped, with a warning.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from spectralink.core.errors import ReaderError
from spectralink.io.base import RawScan, SourceFile, register_reader
from spectralink.io.profiles import Profile
from spectralink.io.scan_refs import make_scan_ref
from spectralink.io.table import HeaderMatch, ProfileReader, parse_rows


@register_reader
class MultiScanReader(ProfileReader):
    id = "multi_scan"
    name = "Several scans side by side"

    @classmethod
    def matcher(cls, profiles: Sequence[Profile]):
        def match(cells: list[str]):
            for profile in profiles:
                width = len(profile.header)
                blocks, rest = divmod(len(cells), width)
                if (
                    blocks >= 2
                    and rest == 0
                    and all(profile.header_matches(cells[b * width : (b + 1) * width]) for b in range(blocks))
                ):
                    return profile, blocks
            return None

        return match

    def read_table(
        self, source: SourceFile, header: HeaderMatch, options: Mapping[str, Any], settings: Mapping[str, Any]
    ) -> list[RawScan]:
        profile, blocks = header.match
        width = len(profile.header)
        opts = profile.resolve_options(options, settings)
        idx = profile.column_indices(header.cells[:width], opts)
        x_columns = [b * width + idx["x"] for b in range(blocks)]
        values, end, warnings = parse_rows(source.lines, header, x_columns, where=str(source.path))

        scans = []
        for b in range(blocks):
            block = values[:, b * width : (b + 1) * width]
            x = block[:, idx["x"]]
            if np.unique(x[np.isfinite(x)]).size < 2:
                continue  # an empty group
            has_value = np.isfinite(block).any(axis=1)
            last = int(np.flatnonzero(has_value)[-1]) + 1
            notes = list(warnings)
            if last < len(block):
                notes.append(
                    f"Scan {b + 1} has {last} rows; the {len(block) - last} empty rows after it are dropped."
                )
            columns = {role: block[:last, j] for role, j in idx.items()}
            names = {role: header.cells[j] for role, j in idx.items()}
            scans.append(
                self.make_scan(
                    source,
                    make_scan_ref(source.path, b + 1),
                    profile,
                    opts,
                    header,
                    end,
                    columns,
                    names,
                    notes,
                )
            )
        if not scans:
            raise ReaderError(f"{source.path}: none of its {blocks} scan groups has data.")
        return scans
