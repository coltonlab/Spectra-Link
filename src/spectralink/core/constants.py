"""Physical constants: the single home for every constant Spectra-Link uses.

The 1.x app reads these through ``utils/constants.py``.
"""

from __future__ import annotations

import numpy as np

#: Planck constant times speed of light, in eV·nm, so E [eV] = HC_EV_NM / λ [nm].
#: Value prescribed by CLAUDE.md (CODATA 2010). The exact 2019-SI value is
#: 1239.841984 eV·nm; the difference (4e-8 relative) is far below any
#: monochromator calibration error.
HC_EV_NM: float = 1239.84193

#: Ellipticity in millidegrees per unit of circular-dichroism absorbance ΔA (OD):
#: θ [rad] = (ln 10 / 4)·ΔA for small ΔA, so θ [mdeg] = 1000·(180/π)·(ln 10 / 4)·ΔA
#: = 32982.1·ΔA. Used by CD and gCD (docs/PHYSICS_CONVENTIONS_DRAFT.md, section 3).
ELLIPTICITY_MDEG_PER_OD: float = float(1000.0 * (180.0 / np.pi) * (np.log(10.0) / 4.0))

#: mOD per OD.
MILLI: float = 1000.0
