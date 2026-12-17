"""A pipeline: named steps with options, applied in order to a trace.

Steps are pure functions ``step(dataset, **options) -> Dataset`` registered by
name, so a pipeline is plain data (a list of names and options) that can be
saved with an experiment and replayed.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from spectralink.core.dataset import Dataset
from spectralink.core.errors import ProcessingError
from spectralink.core.registry import Registry

StepFunction = Callable[..., Dataset]

STEPS: Registry[StepFunction] = Registry("processing step")


def register_step(name: str, aliases: tuple[str, ...] = ()):
    """Decorator: register a step function under ``name``."""

    def deco(func: StepFunction) -> StepFunction:
        return STEPS.register(name, func, aliases=aliases)

    return deco


@dataclass(frozen=True)
class StepSpec:
    """One step of a pipeline: its registered name and options."""

    name: str
    options: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "options", MappingProxyType(dict(self.options)))

    def to_dict(self) -> dict:
        return {"name": self.name, "options": dict(self.options)}


@dataclass(frozen=True)
class Pipeline:
    """Steps applied in order. Unknown step names raise UnknownKeyError when run."""

    steps: tuple[StepSpec, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "steps", tuple(self.steps))

    @classmethod
    def of(cls, *steps: str | tuple[str, Mapping[str, Any]] | StepSpec) -> Pipeline:
        """Pipeline.of("flip", ("scale", {"factor": 2}), StepSpec(...))."""
        specs = []
        for s in steps:
            if isinstance(s, StepSpec):
                specs.append(s)
            elif isinstance(s, str):
                specs.append(StepSpec(s))
            else:
                specs.append(StepSpec(s[0], s[1]))
        return cls(tuple(specs))

    @classmethod
    def from_list(cls, items: Iterable[Mapping[str, Any]]) -> Pipeline:
        return cls(tuple(StepSpec(i["name"], i.get("options", {})) for i in items))

    def to_list(self) -> list[dict]:
        return [s.to_dict() for s in self.steps]

    def run(self, ds: Dataset) -> Dataset:
        for spec in self.steps:
            func = STEPS.get(spec.name)
            try:
                ds = func(ds, **spec.options)
            except TypeError as exc:
                if "argument" not in str(exc):
                    raise
                raise ProcessingError(f"Step {spec.name!r}: {exc}") from None
        return ds
