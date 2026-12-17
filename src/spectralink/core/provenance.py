"""Provenance: where a result came from (inputs, steps, constants, version).

A ``Provenance`` is immutable. Each processing step returns a new one with
its own record appended, so a ``Dataset`` always carries the full recipe that
produced it.
"""

from __future__ import annotations

import datetime as dt
import getpass
import platform
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from spectralink._version import __version__
from spectralink.core.constants import ELLIPTICITY_MDEG_PER_OD, HC_EV_NM


def _frozen(mapping: Mapping | None) -> Mapping:
    return MappingProxyType(dict(mapping or {}))


@dataclass(frozen=True)
class InputRef:
    """One input file: its path (as given) and, when known, its SHA-256."""

    path: str
    sha256: str | None = None


@dataclass(frozen=True)
class StepRecord:
    """One processing step and the options it ran with."""

    name: str
    options: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "options", _frozen(self.options))

    def to_dict(self) -> dict:
        return {"name": self.name, "options": dict(self.options)}


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - no login name (service account, container)
        return "unknown"


@dataclass(frozen=True)
class Provenance:
    """Inputs, ordered steps, constants and environment of a result."""

    app_version: str = __version__
    inputs: tuple[InputRef, ...] = ()
    steps: tuple[StepRecord, ...] = ()
    constants: Mapping[str, float] = field(
        default_factory=lambda: {"HC_EV_NM": HC_EV_NM, "ELLIPTICITY_MDEG_PER_OD": ELLIPTICITY_MDEG_PER_OD}
    )
    created: str = field(default_factory=_now)
    user: str = field(default_factory=_user)
    platform: str = field(default_factory=platform.platform)

    def __post_init__(self):
        object.__setattr__(self, "inputs", tuple(self.inputs))
        object.__setattr__(self, "steps", tuple(self.steps))
        object.__setattr__(self, "constants", _frozen(self.constants))

    @classmethod
    def empty(cls) -> Provenance:
        """A record with no inputs or steps yet."""
        return cls()

    def with_inputs(self, *refs: InputRef) -> Provenance:
        return replace(self, inputs=(*self.inputs, *refs))

    def with_step(self, name: str, options: Mapping[str, Any] | None = None) -> Provenance:
        return replace(self, steps=(*self.steps, StepRecord(name, options or {})))

    def merged(self, *others: Provenance) -> Provenance:
        """This record plus the inputs and steps of others (for results built from several)."""
        inputs = list(self.inputs)
        steps = list(self.steps)
        for other in others:
            inputs += [i for i in other.inputs if i not in inputs]
            steps += list(other.steps)
        return replace(self, inputs=tuple(inputs), steps=tuple(steps))

    def to_dict(self) -> dict:
        return {
            "app_version": self.app_version,
            "inputs": [{"path": i.path, "sha256": i.sha256} for i in self.inputs],
            "steps": [s.to_dict() for s in self.steps],
            "constants": dict(self.constants),
            "created": self.created,
            "user": self.user,
            "platform": self.platform,
        }
