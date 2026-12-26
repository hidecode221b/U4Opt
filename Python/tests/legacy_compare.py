"""
Numerical comparison of the U4Opt v2 formulas (Igor rev. 2026.07.11, Python v0.006)
with the v3 implementation, at representative SPS-II settings.
Run:  python tests/legacy_compare.py
"""
import sys, pathlib
import numpy as np
from scipy.special import jv, kv
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from u4opt import physics as ph, model, Params

E, I, Lmm, lu = 3.0, 0.3, 2000.0, 20.0
sxr, syr, sxd, syd = 97.44, 3.9, 9.754, 2.437          # um, urad (SPS-II panel values)
bx, by, esp = 9.99, 1.6, 7.7e-4
hc, gg = 1.2398e-6, E / 0.000511


def legacy(K, n):
    N = np.floor(Lmm / lu)
    la = lu * 1e-3 / (2 * gg ** 2) * (1 + K ** 2 / 2) / n
    en = 1e-3 * hc / la
    B = K / (0.0934 * lu)
    x = n * K ** 2 / (4 * (1 + K ** 2 / 2))
    fk = (n * K) ** 2 / (1 + K ** 2 / 2) ** 2 * (jv((n - 1) / 2, x) - jv((n + 1) / 2, x)) ** 2
    fl = 1.431e14 * N * (1 + K ** 2 / 2) * fk / n * I
    af = 1.7441e14 * N ** 2 * E ** 2 * I * fk
    br = fl / (4 * np.pi ** 2 * sxr * syr * sxd * syd) * 1e12
    ap = 10.84 * B * E ** 4 * I * N / 1000
    er = la / (4 * np.pi); ex = sxr * sxd * 1e-12; ey = syr * syd * 1e-12
    ex_ = 2 * np.pi * bx / (Lmm / 1000); ey_ = 2 * np.pi * by / (Lmm / 1000)
    ebr2 = fl / (4 * np.pi ** 2 * np.sqrt(er ** 2 + ex ** 2 + er * ex * (ex_ + 1 / ex_))
                 * np.sqrt(er ** 2 + ey ** 2 + er * ey * (ey_ + 1 / ey_))) * 1e-12
    ebr2 /= np.sqrt(1 + (5 * n * N * esp) ** 2)
    en_py = 1e-3 * 1.23498e-6 / la
    return dict(en=en, en_py006=en_py, fl=fl, af=af, br=br, ebr2=ebr2, ap=ap)


def v3(K, n):
    p = Params(E=E, I=I, L=Lmm / 1000, emit_x=sxr * sxd * 1e-12, coupling=(syr * syd) / (sxr * sxd),
               beta_x=bx, beta_y=by, sigE=esp)
    q = model.undulator_quantities(p, lu, K, n)
    return dict(en=q["eph"], fl=q["flux"], af=q["afd"], br=q["brill"], ap=q["pd"])


if __name__ == "__main__":
    print("Undulator, SPS-II, lu = 20 mm, L = 2 m")
    print(f"{'K':>4} {'n':>2} {'E v2':>8} {'E v3':>8} {'E py006 err':>11} {'Br v2':>9} {'Br2 v2':>9} {'Br v3':>9} {'PD v2':>7} {'PD v3':>7}")
    for K in (0.5, 1.0, 2.03):
        for n in (1, 3, 5, 7):
            a, b = legacy(K, n), v3(K, n)
            print(f"{K:4.2f} {n:2d} {a['en']:8.4f} {float(b['en']):8.4f} {a['en_py006']/float(b['en'])-1:+11.2%} "
                  f"{a['br']:9.2e} {a['ebr2']:9.2e} {float(b['br']):9.2e} {a['ap']:7.2f} {float(b['ap']):7.2f}")
    print("\nWiggler flux per mrad, E = 3 GeV, I = 0.3 A, B = 2 T, N = 50")
    B, N = 2.0, 50
    ec = 0.665 * E ** 2 * B
    for y in (0.1, 0.3, 1, 2, 5):
        e = y * ec
        old = 2.458e13 * 2 * N * E * I * (e / ec) * 0.6522
        new = float(ph.wiggler_flux(E, I, B, N, e))
        print(f"  eps/eps_c = {y:4.1f}: v2 {old:9.3e}  v3 {new:9.3e}  ratio {old/new:7.2f}")
    print("\nField-axis scaling error of v2 maps: 101/99 - 1 = %.2f %%" % ((101 / 99 - 1) * 100))
