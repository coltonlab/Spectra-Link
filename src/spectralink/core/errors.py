"""Errors Spectra-Link raises. Every failure the user should see is one of these.

No silent fallbacks (CLAUDE.md): an unknown technique, a missing column or a
failed read raises one of these with a message that says what to fix.
"""

from __future__ import annotations


class SpectraLinkError(Exception):
    """Base class of every Spectra-Link error."""


class UnknownKeyError(SpectraLinkError, KeyError):
    """A registry lookup (technique, reader, step) for a key that is not registered."""

    def __str__(self) -> str:  # KeyError would quote the whole message
        return str(self.args[0]) if self.args else ""


class UnitError(SpectraLinkError, ValueError):
    """A unit that is not known, or a conversion between incompatible units."""


class ReaderError(SpectraLinkError):
    """A data file cannot be read, or no reader understands it."""


class SchemaError(SpectraLinkError):
    """Experiment metadata does not match the schema (or cannot be migrated)."""


class ProcessingError(SpectraLinkError, ValueError):
    """A processing step cannot run on its input (missing input, no overlap, ...).

    Also a ValueError, which 1.x callers of the shared functions catch.
    """


class FitError(SpectraLinkError):
    """A fit cannot be set up or does not converge."""
