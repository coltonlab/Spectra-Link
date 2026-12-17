"""Column profiles: which file columns hold which raw quantity, in which unit.

A profile is a small TOML file (built-in ones in ``io/profiles/``). It names
the exact column row a file must have, maps the file's columns to *roles*
(``x``, ``series``, ``lock_in_x``, ``lock_in_y``, ``lock_in_r``), gives each
role's unit, and may define options (e.g. which of two lock-ins to read).
Instrument column names live here, not in code: a new column layout is a new
profile.

Header cells and column names are exact strings; one starting with ``re:`` is
a regular expression the whole cell must match. Column names may contain
``{option}`` placeholders, filled with the option's value.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from spectralink.core.errors import ReaderError
from spectralink.core.units import check_unit

#: Folder of the built-in profiles.
BUILTIN_PROFILE_DIR = Path(__file__).with_name("profiles")

#: Roles a profile may map. ``x`` is required.
ROLES = ("x", "series", "lock_in_x", "lock_in_y", "lock_in_r")

_REGEX_PREFIX = "re:"


@dataclass(frozen=True)
class ProfileOption:
    """A choice a profile offers (e.g. lock_in: "830" or "810")."""

    name: str
    choices: tuple[str, ...]
    default: str

    def check(self, value: Any) -> str:
        """The value as one of the choices; accepts "SR830" for "830" and numbers."""
        text = str(value).strip()
        if text.upper().startswith("SR"):
            text = text[2:]
        if text not in self.choices:
            raise ReaderError(f"Unknown {self.name} {value!r}; choose one of {list(self.choices)}.")
        return text


def _cell_matches(pattern: str, cell: str) -> bool:
    if pattern.startswith(_REGEX_PREFIX):
        return re.fullmatch(pattern[len(_REGEX_PREFIX) :], cell) is not None
    return pattern == cell


@dataclass(frozen=True)
class Profile:
    """One column layout. See the module docstring for the fields."""

    id: str
    name: str
    readers: tuple[str, ...]
    header: tuple[str, ...]
    columns: Mapping[str, str]
    units: Mapping[str, str]
    end_marker: str | None = None
    options: Mapping[str, ProfileOption] = field(default_factory=dict)
    source: str = ""

    def __post_init__(self):
        where = f"profile {self.id!r} ({self.source or 'in code'})"
        if not self.header:
            raise ReaderError(f"{where}: empty header.")
        if "x" not in self.columns:
            raise ReaderError(f"{where}: no column for the role 'x'.")
        for role in self.columns:
            if role not in ROLES:
                raise ReaderError(f"{where}: unknown role {role!r}; roles are {list(ROLES)}.")
            if role not in self.units:
                raise ReaderError(f"{where}: no unit for the role {role!r}.")
        for role, unit in self.units.items():
            if role not in self.columns:
                raise ReaderError(f"{where}: unit given for {role!r}, which has no column.")
            try:
                check_unit(unit)
            except Exception as exc:
                raise ReaderError(f"{where}: {exc}") from None
        object.__setattr__(self, "columns", MappingProxyType(dict(self.columns)))
        object.__setattr__(self, "units", MappingProxyType(dict(self.units)))
        object.__setattr__(self, "options", MappingProxyType(dict(self.options)))

    # ----------------------------------------------------------------- matching
    def header_matches(self, cells: Sequence[str]) -> bool:
        """True if a column row is exactly this profile's header."""
        return len(cells) == len(self.header) and all(
            _cell_matches(p, c) for p, c in zip(self.header, cells, strict=True)
        )

    def resolve_options(
        self, given: Mapping[str, Any] | None, settings: Mapping[str, Any] | None = None
    ) -> dict[str, str]:
        """Every option's value (checked): given, else from settings, else the default.

        given: options meant for this profile; one it does not have raises
        ReaderError. settings: experiment-wide reader settings (e.g. lock_in);
        a profile takes those it has and ignores the rest, as a one-lock-in
        file ignores the lock-in choice.
        """
        given = dict(given or {})
        settings = settings or {}
        out = {}
        for name, option in self.options.items():
            if name in given:
                out[name] = option.check(given.pop(name))
            elif name in settings:
                out[name] = option.check(settings[name])
            else:
                out[name] = option.default
        if given:
            raise ReaderError(
                f"Profile {self.id!r} has no option(s) {sorted(given)}; "
                f"it has {sorted(self.options) or 'none'}."
            )
        return out

    def column_indices(self, cells: Sequence[str], options: Mapping[str, str]) -> dict[str, int]:
        """Index of each role's column in a matching header row.

        Raises ReaderError if a role's column is missing or not unique.
        """
        out = {}
        for role, name in self.columns.items():
            name = name.format(**options)
            hits = [i for i, cell in enumerate(cells) if _cell_matches(name, cell)]
            if len(hits) != 1:
                raise ReaderError(
                    f"Profile {self.id!r}: column {name!r} ({role}) found {len(hits)} times in {list(cells)}."
                )
            out[role] = hits[0]
        return out


def profile_from_dict(data: Mapping[str, Any], source: str = "") -> Profile:
    """Build a Profile from parsed TOML; raises ReaderError naming the problem."""
    try:
        options = {
            name: ProfileOption(name, tuple(str(c) for c in spec["choices"]), str(spec["default"]))
            for name, spec in dict(data.get("options", {})).items()
        }
        for option in options.values():
            if option.default not in option.choices:
                raise ReaderError(f"option {option.name!r}: default {option.default!r} is not a choice.")
        return Profile(
            id=str(data["id"]),
            name=str(data.get("name", data["id"])),
            readers=tuple(data["readers"]),
            header=tuple(str(c) for c in data["header"]),
            columns=dict(data["columns"]),
            units=dict(data["units"]),
            end_marker=data.get("end_marker"),
            options=options,
            source=source,
        )
    except KeyError as exc:
        raise ReaderError(f"Profile {source or data.get('id', '?')}: missing key {exc.args[0]!r}.") from None


def load_profile(path: str | Path) -> Profile:
    """Read one profile TOML file."""
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ReaderError(f"Cannot read profile {path}: {exc}") from exc
    return profile_from_dict(data, source=str(path))


@cache
def builtin_profiles() -> tuple[Profile, ...]:
    """The profiles shipped in io/profiles/, sorted by id. Raises on duplicate ids."""
    profiles = [load_profile(p) for p in sorted(BUILTIN_PROFILE_DIR.glob("*.toml"))]
    ids = [p.id for p in profiles]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ReaderError(f"Duplicate built-in profile ids: {duplicates}.")
    return tuple(sorted(profiles, key=lambda p: p.id))


def get_profile(profile_id: str) -> Profile:
    """A built-in profile by id; raises ReaderError listing the ids."""
    for profile in builtin_profiles():
        if profile.id == profile_id:
            return profile
    raise ReaderError(f"Unknown profile {profile_id!r}; built-in: {[p.id for p in builtin_profiles()]}.")


def profiles_for(reader_id: str) -> tuple[Profile, ...]:
    """The built-in profiles a reader uses."""
    return tuple(p for p in builtin_profiles() if reader_id in p.readers)
