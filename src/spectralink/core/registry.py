"""A registry of plugins (readers, techniques, steps), looked up by exact key.

Lookups never guess: an unknown key raises UnknownKeyError listing what is
registered. Old names (e.g. 1.x technique names) are registered as aliases.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Generic, TypeVar

from spectralink.core.errors import SpectraLinkError, UnknownKeyError

T = TypeVar("T")


class Registry(Generic[T]):
    """Key -> object, with aliases. ``kind`` names the plugins in messages."""

    def __init__(self, kind: str):
        self.kind = kind
        self._items: dict[str, T] = {}
        self._aliases: dict[str, str] = {}

    def register(self, key: str, obj: T | None = None, *, aliases: tuple[str, ...] = ()):
        """Register ``obj`` under ``key`` (and aliases); usable as a decorator.

        Raises SpectraLinkError if the key or an alias is already taken.
        """

        def add(item: T) -> T:
            for name in (key, *aliases):
                if name in self._items or name in self._aliases:
                    raise SpectraLinkError(f"{self.kind} {name!r} is already registered.")
            self._items[key] = item
            for alias in aliases:
                self._aliases[alias] = key
            return item

        if obj is None:
            return add
        return add(obj)

    def resolve(self, key: str) -> str:
        """The registered key for a key or alias; raises UnknownKeyError."""
        if key in self._items:
            return key
        if key in self._aliases:
            return self._aliases[key]
        known = ", ".join(sorted(self._items)) or "none"
        raise UnknownKeyError(f"Unknown {self.kind} {key!r}; registered: {known}.")

    def get(self, key: str) -> T:
        return self._items[self.resolve(key)]

    def __contains__(self, key: object) -> bool:
        return key in self._items or key in self._aliases

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._items))

    def items(self) -> list[tuple[str, T]]:
        return sorted(self._items.items())

    def decorator(self, key_of: Callable[[T], str]):
        """A decorator that registers a class under ``key_of(cls)`` and its ``aliases``."""

        def deco(item: T) -> T:
            return self.register(key_of(item), item, aliases=tuple(getattr(item, "aliases", ())))

        return deco
