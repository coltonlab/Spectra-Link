"""Spectra-Link 2.0 (under construction; the 1.x app is main.py at the repo root).

Layer rule (docs/ARCHITECTURE.md, checked by lint-imports):
core < project | io | processing < techniques : models < analyses < plotting < gui.
Only spectralink.gui imports Qt.
"""

from spectralink._version import __version__

__all__ = ["__version__"]
