"""Techniques by id, with their 1.x names as aliases (case and spaces ignored)."""

from __future__ import annotations

import importlib

from spectralink.core.errors import UnknownKeyError
from spectralink.core.registry import Registry

TECHNIQUES: Registry = Registry("technique")


def register_technique(cls):
    """Class decorator: register under ``cls.id``, with ``cls.name`` and ``cls.aliases``."""
    aliases = tuple(dict.fromkeys(a for a in (cls.name, *cls.aliases) if a != cls.id))
    return TECHNIQUES.register(cls.id, cls, aliases=aliases)


def _builtin() -> None:
    importlib.import_module("spectralink.techniques.builtin")


def get_technique(name: str):
    """The technique class for an id or 1.x name ("EA Voltage Series", "ea_voltage_series").

    Case and surrounding spaces are ignored. Raises UnknownKeyError listing
    the techniques; never falls back to another technique.
    """
    _builtin()
    text = str(name or "").strip()
    if not text:
        raise UnknownKeyError("The experiment has no technique set, so it cannot be processed.")
    if text in TECHNIQUES:
        return TECHNIQUES.get(text)
    folded = text.casefold()
    for key, cls in TECHNIQUES.items():
        if folded in {n.casefold() for n in (key, cls.name, *cls.aliases)}:
            return cls
    return TECHNIQUES.get(text)  # raises UnknownKeyError with the registered ids


def v1_names() -> dict[str, str]:
    """1.x technique name -> 2.0 id."""
    _builtin()
    return {cls.name: key for key, cls in TECHNIQUES.items()}
