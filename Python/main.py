#!/usr/bin/env python3
"""
U4Opt v3 -- undulator & wiggler optimisation (Python front-end).

    python main.py                      start the GUI
    python main.py --preset my.json     start the GUI with a saved preset (.json or v0.006 .dat)
    python main.py --summary [preset]   print the target-device summary and exit (no GUI)
    python main.py --size 1440x900      start with this window size (saved size is used otherwise)
    python main.py --font 11            interface font size in points (0 = system default)

Copyright (C) 2024-2026 Hideki NAKAJIMA, Synchrotron Light Research Institute, Thailand. GPL-3.0.
"""
import argparse
import sys

from u4opt import Params, model


def print_summary(p: Params) -> None:
    head, rows = model.summary(p)
    print(f"E = {p.E} GeV, I = {p.I} A, L = {p.L} m, {p.mode}, magnet {p.magnet}")
    print("Target: " + ", ".join(f"{k} = {v:.4g}" for k, v in head.items()))
    print(f"{'n':>3} {'E (keV)':>9} {'Flux':>10} {'AFD':>10} {'Brilliance':>11} {'CF':>7}")
    for r in rows:
        print(f"{r['n']:3d} {r['eph']:9.4f} {r['flux']:10.3e} {r['afd']:10.3e} {r['brill']:11.3e} {r['cf']:7.4f}")


def main() -> int:
    ap = argparse.ArgumentParser(description="U4Opt v3")
    ap.add_argument("--preset", help="preset file (.json or legacy .dat)")
    ap.add_argument("--summary", nargs="?", const="", help="print summary and exit")
    ap.add_argument("--size", help="window size WxH in pixels, e.g. 1440x900")
    ap.add_argument("--font", type=float, help="interface font size in points (0 = system default)")
    a = ap.parse_args()
    p = Params.load(a.preset) if a.preset else Params()
    if a.summary is not None:
        if a.summary:
            p = Params.load(a.summary)
        print_summary(p)
        return 0
    from u4opt.gui import run
    size = tuple(int(v) for v in a.size.lower().split("x")) if a.size else None
    return run(sys.argv, p, size=size, font_pt=a.font)


if __name__ == "__main__":
    sys.exit(main())
