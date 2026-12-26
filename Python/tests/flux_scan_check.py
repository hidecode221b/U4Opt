"""Angle-integrated spectrum near harmonic n by the radiation integral, compared
with the central-cone flux 1.431e14 N Q_n I.  Slow (~1 min); run manually:
    python tests/flux_scan_check.py
"""
import sys, time
import numpy as np
sys.path.insert(0, __file__.rsplit("/", 1)[0])
sys.path.insert(0, __file__.rsplit("/", 2)[0])
from radiation_integral import E_CH, EPS0, C0, HBAR, MEC2_GEV
from u4opt import physics as p


def spectrum(E_GeV, I_A, lu_mm, K, N, n, ppp=50, nang=31, span=8.0, fr=np.linspace(-8, 1, 19)):
    g = E_GeV / MEC2_GEV; lu = lu_mm * 1e-3; ku = 2 * np.pi / lu
    z = np.linspace(0, N * lu, N * ppp + 1)
    bx = (K / g) * np.sin(ku * z); dbx = (K / g) * ku * np.cos(ku * z); x = -(K / g) / ku * np.cos(ku * z)
    bz = np.sqrt(1 - 1 / g ** 2 - bx ** 2); dbz = -(bx * dbx) / bz
    dtdz = 1 / (C0 * bz)
    t = np.concatenate([[0], np.cumsum(0.5 * (dtdz[1:] + dtdz[:-1]) * np.diff(z))])
    beta = np.vstack([bx, 0 * bx, bz]).T
    bdot = (np.vstack([dbx, 0 * bx, dbz]) * C0 * bz).T
    wz = np.full_like(z, z[1] - z[0]); wz[0] *= 0.5; wz[-1] *= 0.5
    lam = lu / (2 * g ** 2) * (1 + K ** 2 / 2) / n
    srp = np.sqrt(lam / (2 * N * lu)); wn = 2 * np.pi * C0 / lam
    th = np.linspace(-span * srp, span * srp, nang); d = th[1] - th[0]
    ws = wn * (1 + fr / (n * N)); tot = np.zeros(len(ws))
    for tx in th:
        for ty in th:
            nv = np.array([tx, ty, np.sqrt(1 - tx * tx - ty * ty)])
            V = np.cross(nv[None, :], np.cross(nv[None, :] - beta, bdot)) / (1 - beta @ nv)[:, None] ** 2
            ph = np.exp(1j * np.outer(ws, t - (nv[0] * x + nv[2] * z) / C0))
            A = ph @ (V * (dtdz * wz)[:, None])
            tot += np.sum(np.abs(A) ** 2, axis=1)
    F = (I_A / E_CH) * E_CH ** 2 / (16 * np.pi ** 3 * EPS0 * C0) * tot * d * d * 1e-3 / HBAR
    return fr, F


if __name__ == "__main__":
    for N in (20, 40):
        t0 = time.time()
        fr, F = spectrum(3, 0.3, 20, 1.0, N, 1)
        ana = p.flux_cc(N, 1.0, 1, 0.3)
        print(f"N={N}: (w/wn-1)*nN =", np.round(fr, 1))
        print("        F/F_Kim       =", np.round(F / ana, 3), f"({time.time()-t0:.0f}s)", flush=True)
