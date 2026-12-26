"""U4Opt v3 -- analytic undulator / wiggler / bending-magnet radiation toolkit.

Copyright (C) 2024-2026 Hideki NAKAJIMA, Synchrotron Light Research Institute, Thailand.
Licensed under GPL-3.0 (see LICENSE in the repository).
"""
__version__ = "3.16"

from . import physics, model
from .params import (Params, RING_PRESETS, ID_PRESETS, COMBINED_PRESETS, apply_preset,
                     export_settings, import_settings)

__all__ = ["physics", "model", "Params", "RING_PRESETS", "ID_PRESETS", "COMBINED_PRESETS", "apply_preset", "export_settings",
           "import_settings", "__version__"]
