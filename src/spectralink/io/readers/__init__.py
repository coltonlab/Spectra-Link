"""Built-in readers; importing this package registers them."""

from spectralink.io.readers.colton_xls import ColtonXlsReader
from spectralink.io.readers.multi_scan import MultiScanReader
from spectralink.io.readers.oscope_series import OscopeSeriesReader

__all__ = ["ColtonXlsReader", "MultiScanReader", "OscopeSeriesReader"]
