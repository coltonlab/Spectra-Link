"""Reading files: readers, column profiles, a read cache and validation.

``read(path)`` returns the scans in a file as immutable ``RawScan`` objects
(raw columns by role, units, the instrument's header settings, warnings).
Imports only spectralink.core; no Qt, no plotting.
"""

from spectralink.io import readers as _readers  # noqa: F401  (registers the built-in readers)
from spectralink.io.base import (
    READERS,
    RawScan,
    Reader,
    SourceFile,
    choose_reader,
    read,
    read_one,
    register_reader,
)
from spectralink.io.cache import DEFAULT_CACHE, ReadCache
from spectralink.io.profiles import Profile, builtin_profiles, get_profile, load_profile, profiles_for
from spectralink.io.scan_refs import make_scan_ref, parse_scan_ref

__all__ = [
    "DEFAULT_CACHE",
    "READERS",
    "Profile",
    "RawScan",
    "ReadCache",
    "Reader",
    "SourceFile",
    "builtin_profiles",
    "choose_reader",
    "get_profile",
    "load_profile",
    "make_scan_ref",
    "parse_scan_ref",
    "profiles_for",
    "read",
    "read_one",
    "register_reader",
]
