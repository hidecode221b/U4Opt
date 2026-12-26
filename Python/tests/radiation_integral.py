"""
Independent check of the analytic undulator formulas by direct numerical
evaluation of the Lienard-Wiechert radiation integral (Jackson eq. 14.67, SI):

    d^2W/(dw dOmega) = e^2/(16 pi^3 eps0 c) |  int  n x ((n-b) x db/dt) / (1-n.b)^2  exp(i w (t - n.r/c)) dt |^2

for an ideal sinusoidal (planar or helical) trajectory with N full periods and no
end-field.  No undulator formula from u4opt.physics is used here.
"""
import numpy as np

E_CH = 1.602176634e-19
EPS0 = 8.8541878128e-12
C0 = 299792458.0
HBAR = 1.054571817e-34
MEC2_GEV = 0.51099895e-3


def onaxis_afd_numeric(E_GeV, I_A, lu_mm, K, N, n, mode="planar", pts_per_period=600, scan=401):
    """Peak on-axis angular flux density of harmonic n (ph/s/mrad^2/0.1%bw)."""
    g = E_GeV / MEC2_GEV
    lu = lu_mm * 1e-3
    ku = 2 * np.pi / lu
    z = np.linspace(0.0, N * lu, N * pts_per_period + 1)
    if mode == "planar":
        bx = (K / g) * np.sin(ku * z)
        by = np.zeros_like(z)
        dbx = (K / g) * ku * np.cos(ku * z)      # d/dz
        dby = np.zeros_like(z)
        kf = 1 + K ** 2 / 2
    else:
        bx = (K / g) * np.cos(ku * z)
        by = (K / g) * np.sin(ku * z)
        dbx = -(K / g) * ku * np.sin(ku * z)
        dby = (K / g) * ku * np.cos(ku * z)
        kf = 1 + K ** 2
    bz = np.sqrt(1 - 1 / g ** 2 - bx ** 2 - by ** 2)
    dbz = -(bx * dbx + by * dby) / bz
    # time along the path
    dtdz = 1.0 / (C0 * bz)
    t = np.concatenate([[0.0], np.cumsum(0.5 * (dtdz[1:] + dtdz[:-1]) * np.diff(z))])
    # d beta / dt = (d beta / dz) * c * bz
    bdx, bdy, bdz = dbx * C0 * bz, dby * C0 * bz, dbz * C0 * bz
    nvec = np.array([0.0, 0.0, 1.0])
    beta = np.vstack([bx, by, bz])
    bdot = np.vstack([bdx, bdy, bdz])
    nm = nvec[:, None] - beta
    cr = np.cross(nm.T, bdot.T).T
    V = np.cross(np.tile(nvec, (len(z), 1)), cr.T).T / (1 - bz) ** 2   # (3, npts)
    lam1 = lu / (2 * g ** 2) * kf
    w_n = n * 2 * np.pi * C0 / lam1
    ws = w_n * (1 + np.linspace(-3.0, 1.0, scan) / (n * N))
    best = 0.0
    for w in ws:
        ph = np.exp(1j * w * (t - z / C0))
        integrand = V * ph * dtdz            # integrate over z
        A = np.trapezoid(integrand, z, axis=1)
        d2W = E_CH ** 2 / (16 * np.pi ** 3 * EPS0 * C0) * np.sum(np.abs(A) ** 2)
        best = max(best, d2W)
    # photons / s / sr / (dw/w = 1e-3)  -> per mrad^2
    return (I_A / E_CH) * best * 1e-3 / HBAR * 1e-6


def flux_numeric(E_GeV, I_A, lu_mm, K, N, n, mode="planar", pts_per_period=300, nang=41, span=4.0, scan=31):
    """Angle-integrated flux at the best frequency near harmonic n (ph/s/0.1%bw).
    Integrates d2W/dwdOmega over a square angular grid of +-span*sigma_r'."""
    g = E_GeV / MEC2_GEV
    lu = lu_mm * 1e-3
    ku = 2 * np.pi / lu
    z = np.linspace(0.0, N * lu, N * pts_per_period + 1)
    if mode == "planar":
        bx = (K / g) * np.sin(ku * z); by = np.zeros_like(z)
        dbx = (K / g) * ku * np.cos(ku * z); dby = np.zeros_like(z)
        x = -(K / g) / ku * np.cos(ku * z); y = np.zeros_like(z)
        kf = 1 + K ** 2 / 2
    else:
        bx = (K / g) * np.cos(ku * z); by = (K / g) * np.sin(ku * z)
        dbx = -(K / g) * ku * np.sin(ku * z); dby = (K / g) * ku * np.cos(ku * z)
        x = (K / g) / ku * np.sin(ku * z); y = -(K / g) / ku * np.cos(ku * z)
        kf = 1 + K ** 2
    bz = np.sqrt(1 - 1 / g ** 2 - bx ** 2 - by ** 2)
    dbz = -(bx * dbx + by * dby) / bz
    dtdz = 1.0 / (C0 * bz)
    t = np.concatenate([[0.0], np.cumsum(0.5 * (dtdz[1:] + dtdz[:-1]) * np.diff(z))])
    beta = np.vstack([bx, by, bz]).T
    bdot = (np.vstack([dbx, dby, dbz]) * C0 * bz).T
    lam1 = lu / (2 * g ** 2) * kf
    lam_n = lam1 / n
    L = N * lu
    srp = np.sqrt(lam_n / (2 * L))
    th = np.linspace(-span * srp, span * srp, nang)
    dth = th[1] - th[0]
    w_n = 2 * np.pi * C0 / lam_n
    best = 0.0
    for fw in 1 + np.linspace(-4.0, 0.0, scan) / (n * N):
        w = w_n * fw
        tot = 0.0
        for tx in th:
            for ty in th:
                nv = np.array([tx, ty, np.sqrt(1 - tx * tx - ty * ty)])
                nm = nv[None, :] - beta
                V = np.cross(nv[None, :], np.cross(nm, bdot)) / (1 - beta @ nv)[:, None] ** 2
                ph = np.exp(1j * w * (t - (nv[0] * x + nv[1] * y + nv[2] * z) / C0))
                A = np.trapezoid(V * (ph * dtdz)[:, None], z, axis=0)
                tot += np.sum(np.abs(A) ** 2)
        d2W = E_CH ** 2 / (16 * np.pi ** 3 * EPS0 * C0) * tot * dth * dth
        best = max(best, d2W)
    return (I_A / E_CH) * best * 1e-3 / HBAR
