# U4Opt v3 — undulator & wiggler optimisation (Igor Pro + Python)

Copyright (C) 2024-2026 Hideki NAKAJIMA, Synchrotron Light Research Institute, Thailand. GPL-3.0.

v3 refactors U4Opt rev. 2026.07.11 (Igor) and v0.006 (Python): one physics library implemented
identically in both front-ends, bug fixes, and full feature parity in Python.

* `IgorPro/U4Opt.ipf` — load in Igor Pro 8/9, run *Macros > U4Opt self test*, then
  *Macros > U4Opt panel* (or `Undulator()`). Replace the old procedure file; do not load both.
* `Python/` — `pip install -r requirements.txt`, then `python main.py` (GUI) or
  `python main.py --summary`. Tests: `pip install pytest && python -m pytest -q tests`.

Formulation, usage and examples: see the U4Opt Manual (Claude Doc); the review of v2 and the
validation results are in the U4Opt Code Review & Validation Report.
