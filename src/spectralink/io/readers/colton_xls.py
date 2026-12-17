"""Lab .xls scans: the scan program's text export with one or two lock-ins.

Replaces processors/public/read_colton_files.read_data_simple. The columns
come from the profiles colton_one_lock_in and colton_two_lock_ins; with two
lock-ins, the ``lock_in`` option ("830" or "810") chooses which is read.
The header's instrument settings are in RawScan.acquisition.
"""

from __future__ import annotations

from spectralink.io.base import register_reader
from spectralink.io.table import ProfileReader


@register_reader
class ColtonXlsReader(ProfileReader):
    id = "colton_xls"
    name = "Colton lab scan (.xls text export)"
