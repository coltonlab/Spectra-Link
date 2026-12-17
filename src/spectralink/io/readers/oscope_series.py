"""EA voltage series recorded with the oscilloscope: every voltage in one file.

Replaces processors/public/read_colton_files.read_voltage_series_data. The
whole file is one RawScan with a ``series`` column (the applied voltage, V),
so a phase angle can be found from all voltages at once; ``split_by()`` gives
one RawScan per voltage.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from spectralink.io.base import RawScan, SourceFile, register_reader
from spectralink.io.table import HeaderMatch, ProfileReader, parse_rows


@register_reader
class OscopeSeriesReader(ProfileReader):
    id = "oscope_series"
    name = "Colton lab Oscope voltage series"

    def read_table(
        self, source: SourceFile, header: HeaderMatch, options: Mapping[str, Any], settings: Mapping[str, Any]
    ) -> list[RawScan]:
        profile = header.match
        opts = profile.resolve_options(options, settings)
        idx = profile.column_indices(header.cells, opts)
        values, end, warnings = parse_rows(source.lines, header, (idx["x"],), where=str(source.path))
        columns = {role: values[:, j] for role, j in idx.items()}
        names = {role: header.cells[j] for role, j in idx.items()}
        return [
            self.make_scan(
                source,
                str(source.path),
                profile,
                opts,
                header,
                end,
                columns,
                names,
                warnings,
                series_role="series",
            )
        ]
