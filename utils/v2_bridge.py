"""Make the 2.0 package (src/spectralink) importable from the 1.x app.

The 1.x app takes its constants and physics equations from spectralink.core,
so both versions share one implementation. When the package is installed
(``uv sync``) or frozen into the built app, the import just works; when the
app runs from a checkout (``py main.py``), this puts ``<repo>/src`` on the
path first. Retired with 1.x in Phase 5.
"""

import sys
from pathlib import Path

try:
    import spectralink  # noqa: F401
except ModuleNotFoundError:
    _SRC = Path(__file__).resolve().parents[1] / "src"
    if not (_SRC / "spectralink" / "__init__.py").is_file():
        raise ModuleNotFoundError(
            f"The spectralink package is neither installed nor at {_SRC}; run 'uv sync' in the repo."
        ) from None
    sys.path.insert(0, str(_SRC))
    import spectralink  # noqa: F401
