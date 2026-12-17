"""A small cache of file reads, keyed by path, modification time and size.

The values are tuples of immutable ``RawScan`` objects, so a cached read can
be shared freely: no caller can change what another one sees. A file that
changes on disk gets a new key (its mtime or size changes) and is read again.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Hashable
from typing import Any


class ReadCache:
    """Least-recently-used cache of reads; ``max_entries`` reads are kept."""

    def __init__(self, max_entries: int = 256):
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")
        self.max_entries = max_entries
        self._entries: OrderedDict[Hashable, Any] = OrderedDict()

    def get(self, key: Hashable):
        """The cached value, or None."""
        if key not in self._entries:
            return None
        self._entries.move_to_end(key)
        return self._entries[key]

    def put(self, key: Hashable, value: Any) -> None:
        self._entries[key] = value
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


#: The cache io.read uses unless told otherwise.
DEFAULT_CACHE = ReadCache()
