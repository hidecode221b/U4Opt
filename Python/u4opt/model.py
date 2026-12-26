"""
u4opt.model -- calculations on grids, driven by a Params object.

Every function returns plain dictionaries of NumPy arrays so that the GUI,
scripts and the CSV exporter use one code path.  The array layout follows the
Igor waves: 2-D maps are indexed [period, K] or [period, field] (rows = period).
"""
from __future__ import annotations

import numpy as np

from . import physics as ph
from .params import Params, EXP_MODELS

# --------------------------------------------------------------------------
# Quantity catalogue: key -> (label, unit, log-scale default)
# --------------------------------------------------------------------------
UND_QUANTITIES = {
    "eph": ("Photon energy", "keV", False),
    "Fn": ("F_n(K)", "", False),
    "Qn": ("Q_n(K)", "", False),
    "flux": ("Flux in central cone", "ph/s/0.1%bw", True),
    "flux_eff": ("Flux with phase error", "ph/s/0.1%bw", True),
    "afd": ("On-axis angular flux density (filament)", "ph/s/mrad^2/0.1%bw", True),
    "afd_eff": ("On-axis angular flux density (with beam)", "ph/s/mrad^2/0.1%bw", True),
    "brill": ("Brilliance", "ph/s/mm^2/mrad^2/0.1%bw", True),
    "coh_flux": ("Coherent flux", "ph/s/0.1%bw", True),
    "cf": ("Coherent fraction (x*y)", "", False),
    "cf_x": ("Coherent fraction x", "", False),
    "cf_y": ("Coherent fraction y", "", False),
    "sr": ("Photon natural size", "um", False),
    "srp": ("Photon natural divergence", "urad", False),
    "Sx": ("Total source size x", "um", False),
    "Sy": ("Total source size y", "um", False),
    "Sxp": ("Total divergence x", "urad", False),
    "Syp": ("Total divergence y", "urad", False),
    "ptot": ("Total power", "kW", False),
    "pd": ("On-axis power density", "kW/mrad^2", False),
    "B": ("Peak field", "T", False),
}

WIG_QUANTITIES = {
    "w_flux_pmax": ("Wiggler flux, length limited by Pmax", "ph/s/mrad/0.1%bw", True),
    "w_afd_pmax": ("Wiggler AFD, length limited by Pmax", "ph/s/mrad^2/0.1%bw", True),
    "w_afd": ("Wiggler AFD at fixed length", "ph/s/mrad^2/0.1%bw", True),
    "u_afd": ("Undulator AFD at fixed length (best harmonic, filament)", "ph/s/mrad^2/0.1%bw", True),
    "u_flux": ("Undulator flux at fixed length (best harmonic)", "ph/s/0.1%bw", True),
    "u_brill": ("Undulator brilliance at fixed length (best harmonic)", "ph/s/mm^2/mrad^2/0.1%bw", True),
}
WIG_EXTRA = {
    "fan": ("Fan angle", "mrad"),
    "u_n": ("Harmonic number", ""),
    "K": ("K", ""),
    "N": ("Number of periods", ""),
    "p_per_m": ("Power per metre", "kW/m"),
    "p_tot": ("Total power", "kW"),
    "length": ("Device length", "m"),
    "pd": ("On-axis power density", "kW/mrad^2"),
}


# --------------------------------------------------------------------------
# Magnet field models
# --------------------------------------------------------------------------
def field(p: Params, gap, lu, clip: bool = True):
    """Peak field (T) at gap (mm) and period lu (mm); NaN outside gl_min < g/lu < gl_max
    (clip=False: the model extrapolated outside that range)."""
    gap = np.asarray(gap, float)
    lu = np.asarray(lu, float)
    gl = gap / lu
    if p.magnet == "Halbach":
        B = (2 * p.Br * np.sin(p.fill * np.pi / p.M) / (np.pi / p.M)
             * (1 - np.exp(-2 * np.pi * p.h_ratio)) * np.exp(-np.pi * gl))
    elif p.magnet == "SCU-Kim":
        B = (0.28052 + 0.05798 * lu - 0.0009 * lu ** 2 + 5.1e-6 * lu ** 3) * np.exp(-np.pi * (gl - 0.5))
    else:
        B = p.a * np.exp(gl * (p.b + p.c * gl))
    if not clip:
        return B
    return np.where((gl > p.gl_min) & (gl < p.gl_max), B, np.nan)


def gap_valid(p: Params, gap, lu):
    """True where gl_min < gap/lu < gl_max (the field model's stated validity range)."""
    gl = np.asarray(gap, float) / np.asarray(lu, float)
    return (gl > p.gl_min) & (gl < p.gl_max)


def gap_from_field(p: Params, B, lu):
    """Inverse of field(): gap (mm) giving peak field B (T) at period lu (mm)."""
    B = np.asarray(B, float)
    lu = np.asarray(lu, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        if p.magnet == "Halbach":
            B0 = 2 * p.Br * np.sin(p.fill * np.pi / p.M) / (np.pi / p.M) * (1 - np.exp(-2 * np.pi * p.h_ratio))
            u = -np.log(B / B0) / np.pi
        elif p.magnet == "SCU-Kim":
            A = 0.28052 + 0.05798 * lu - 0.0009 * lu ** 2 + 5.1e-6 * lu ** 3
            u = 0.5 - np.log(B / A) / np.pi
        else:
            r = np.log(B / p.a)
            if abs(p.c) < 1e-12:
                u = r / p.b
            else:
                u = (-p.b - np.sqrt(p.b ** 2 + 4 * p.c * r)) / (2 * p.c)
    return u * lu


def target_K(p: Params) -> float:
    """K of the target device: from the field model at gap_min if K_auto.
    Outside the valid gap/period range the model is extrapolated (see target_extrapolated),
    so K always follows the minimum-gap line instead of keeping an old value."""
    if p.K_auto:
        K = float(ph.K_from_B(field(p, p.gap_min, p.lu_t, clip=False), p.lu_t))
        if np.isfinite(K):
            return K
    return float(p.K_t)


def target_gap(p: Params) -> float:
    """Gap (mm) of the target device: gap_min if K comes from the field at min gap, otherwise
    the gap at which the field model gives the fixed K at the target period (the model is
    extrapolated if needed; check gap_valid / gap < gap_min)."""
    if p.K_auto:
        return float(p.gap_min)
    B = float(ph.B_from_K(p.K_t, p.lu_t))
    return float(gap_from_field(p, B, p.lu_t))


def target_extrapolated(p: Params) -> bool:
    """True if the target K comes from the field model outside its valid gap/period range."""
    return bool(p.K_auto and not gap_valid(p, p.gap_min, p.lu_t))


# --------------------------------------------------------------------------
# Core: all undulator quantities on any broadcastable (lu, K) arrays
# --------------------------------------------------------------------------
def undulator_quantities(p: Params, lu, K, n):
    lu = np.asarray(lu, float)
    K = np.asarray(K, float)
    mode = p.mode
    N = ph.n_periods(p.L, lu)
    lam = ph.wavelength(lu, K, n, p.E, mode)
    out = {"eph": ph.HC_EVM / lam * 1e-3, "B": ph.B_from_K(K, lu), "N": N * np.ones_like(K)}
    out["Fn"] = ph.Fn(K, n, mode) * np.ones_like(lu)
    out["Qn"] = ph.Qn(K, n, mode) * np.ones_like(lu)
    out["flux"] = ph.flux_cc(N, K, n, p.I, mode)
    out["afd"] = ph.afd_onaxis(N, p.E, p.I, K, n, mode)
    R = ph.phase_error_factor(n, p.phase_err)
    out["flux_eff"] = out["flux"] * R
    sr, srp = ph.photon_size_div(lam, p.L, n, N, p.sigE, p.photon_model)
    _, srp0 = ph.photon_size_div(lam, p.L, n, N, 0.0, p.photon_model)
    sex, sexp = ph.electron_size_div(p.emit_x, p.beta_x, p.eta_x, p.sigE)
    sey, seyp = ph.electron_size_div(p.emit_y, p.beta_y, 0.0, p.sigE)
    Sx, Sxp = ph.total_size_div(sr, srp, sex, sexp)
    Sy, Syp = ph.total_size_div(sr, srp, sey, seyp)
    out["brill"] = ph.brilliance(out["flux_eff"], Sx, Sxp, Sy, Syp)
    out["afd_eff"] = out["afd"] * R * srp0 ** 2 / (Sxp * Syp)
    er = lam / (4.0 * np.pi)                     # diffraction-limited (coherent) emittance
    out["cf_x"] = er / (Sx * Sxp)
    out["cf_y"] = er / (Sy * Syp)
    out["cf"] = out["cf_x"] * out["cf_y"]
    out["coh_flux"] = out["flux_eff"] * out["cf"]
    out.update(sr=sr * 1e6, srp=srp * 1e6, Sx=Sx * 1e6, Sy=Sy * 1e6, Sxp=Sxp * 1e6, Syp=Syp * 1e6)
    Bk = out["B"]
    out["ptot"] = ph.power_total(p.E, Bk, p.L, p.I, mode) * np.ones_like(lu)
    out["pd"] = ph.power_density(p.E, Bk, N, p.I, K, lu, mode)
    return out


def harmonics(p: Params):
    """Odd harmonics used: 1..n_har (planar), only 1 (helical)."""
    return [1] if p.mode == "helical" else list(range(1, int(p.n_har) + 1, 2))


# --------------------------------------------------------------------------
# Maps and curves
# --------------------------------------------------------------------------
def und_map(p: Params):
    """All undulator quantities on the (period, K) grid at harmonic n_har."""
    lu = np.linspace(p.lu_min, p.lu_max, int(p.lu_pts))
    K = np.linspace(p.K_min, p.K_max, int(p.K_pts))
    LU, KK = np.meshgrid(lu, K, indexing="ij")
    n = 1 if p.mode == "helical" else int(p.n_har)
    d = undulator_quantities(p, LU, KK, n)
    d.update(lu=lu, K=K, n=n)
    return d


def gap_curves(p: Params):
    """K(lu) and B(lu) for each gap of the gap range."""
    lu = np.linspace(p.lu_min, p.lu_max, int(p.lu_pts))
    gaps = np.linspace(p.gap_min, p.gap_max, int(p.gap_pts))
    B = np.array([field(p, g, lu) for g in gaps])
    Bx = np.array([field(p, g, lu, clip=False) for g in gaps])          # extrapolated
    return {"lu": lu, "gaps": gaps, "B": B, "K": ph.K_from_B(B, lu), "K_extrap": ph.K_from_B(Bx, lu)}


def gap_map(p: Params):
    """gap/lu, B and K on the (period, gap) grid."""
    lu = np.linspace(p.lu_min, p.lu_max, int(p.lu_pts))
    gap = np.linspace(p.gap_min, p.gap_max, max(int(p.gap_pts), 21))
    LU, G = np.meshgrid(lu, gap, indexing="ij")
    B = field(p, G, LU)
    return {"lu": lu, "gap": gap, "gl": G / LU, "B": B, "K": ph.K_from_B(B, LU)}


def tuning(p: Params):
    """Tuning curves of the target device (lu_t, K from K_tune_min to K_t).
    A low-K device (K_t <= K_tune_min, e.g. a short-period MMM) tunes from 0.1*K_t instead,
    otherwise the curve collapses to one point."""
    Kt = target_K(p)
    K0 = p.K_tune_min if p.K_tune_min < Kt else 0.1 * Kt
    K = np.linspace(K0, Kt, int(p.tune_pts))
    curves = {n: undulator_quantities(p, p.lu_t, K, n) for n in harmonics(p)}
    return {"K": K, "K_t": Kt, "lu_t": p.lu_t, "curves": curves, "GK": ph.GK(K)}


def bm_spectra(p: Params, K_t=None):
    """Bending-magnet and multipole-wiggler spectra (wiggler = target device)."""
    eph = np.logspace(np.log10(p.eph_min), np.log10(p.eph_max), 400)
    Bbm = p.bm_field if p.bm_field > 0 else float(ph.estimate_bm_field(p.E))
    Kt = target_K(p) if K_t is None else K_t
    Bw = float(ph.B_from_K(Kt, p.lu_t))
    Nw = float(ph.n_periods(p.L, p.lu_t))
    sex, _ = ph.electron_size_div(p.emit_x, p.beta_x, p.eta_x, p.sigE)
    sey, _ = ph.electron_size_div(p.emit_y, p.beta_y)
    d = {"eph": eph, "B_bm": Bbm, "B_w": Bw, "N_w": Nw,
         "ec_bm": float(ph.critical_energy(p.E, Bbm)), "ec_w": float(ph.critical_energy(p.E, Bw))}
    d["bm_flux"] = ph.bm_flux(p.E, p.I, Bbm, eph)
    d["bm_afd"] = ph.bm_afd(p.E, p.I, Bbm, eph)
    d["w_flux"] = ph.wiggler_flux(p.E, p.I, Bw, Nw, eph)
    d["w_afd"] = ph.wiggler_afd(p.E, p.I, Bw, Nw, eph)
    d["bm_brill"] = ph.bm_brilliance_approx(d["bm_afd"], sex * 1e6, sey * 1e6)
    d["w_brill"] = ph.bm_brilliance_approx(d["w_afd"], sex * 1e6, sey * 1e6)
    return d


def wiggler_map(p: Params, n_limit=301):
    """Field-period map at photon energy eph_w (wiggler and best-harmonic undulator)."""
    lu = np.linspace(p.lu_min, p.lu_max, int(p.lu_pts))
    Bg = np.linspace(p.B_min, p.B_max, int(p.B_pts))
    LU, BB = np.meshgrid(lu, Bg, indexing="ij")
    E, I, e = p.E, p.I, p.eph_w
    K = ph.K_from_B(BB, LU)
    ppm = ph.power_per_length(E, BB, I)                      # kW/m (planar wiggler)
    L_p = p.p_max / ppm                                      # power-limited length (m)
    L_f = np.full_like(LU, p.L)
    d = {"lu": lu, "Bax": Bg, "K": K, "p_per_m": ppm, "eph1": ph.photon_energy(LU, K, 1, E)}
    d["fan"] = ph.wiggler_fan_angle(K, E)
    # power-limited wiggler
    N_p = L_p * 1e3 / LU
    d["w_flux_pmax"] = ph.wiggler_flux(E, I, BB, N_p, e)
    d["w_afd_pmax"] = ph.wiggler_afd(E, I, BB, N_p, e)
    # fixed length
    N_f = np.floor(L_f * 1e3 / LU + 1e-9)
    d["w_afd"] = ph.wiggler_afd(E, I, BB, N_f, e)
    # undulator at the same photon energy: best odd harmonic reachable with K <= K(B)
    mode = p.mode
    best_f = np.zeros_like(LU)
    best_n = np.full_like(LU, np.nan)
    best_K = np.full_like(LU, np.nan)
    nlist = [1] if mode == "helical" else range(1, n_limit + 1, 2)
    for n in nlist:
        Kn = ph.K_for_energy(e, LU, n, E, mode)
        ok = np.isfinite(Kn) & (Kn <= K) & (Kn > 1e-3)
        if not ok.any():
            if np.all(ph.photon_energy(LU, K, n, E, mode) > e):
                break            # even the lowest-energy point of harmonic n is above e
            continue
        f = np.zeros_like(LU)
        f[ok] = ph.flux_cc(N_f[ok], Kn[ok], n, I, mode) * ph.phase_error_factor(n, p.phase_err)
        better = f > best_f
        best_f = np.where(better, f, best_f)
        best_n = np.where(better, n, best_n)
        best_K = np.where(better, Kn, best_K)
    # angular flux density and brilliance of the selected harmonic
    sel = np.isfinite(best_n)
    best_a = np.zeros_like(LU)
    best_b = np.zeros_like(LU)
    if sel.any():
        nn, kk, ll, NN = best_n[sel], best_K[sel], LU[sel], N_f[sel]
        best_a[sel] = ph.afd_onaxis(NN, E, I, kk, nn, mode) * ph.phase_error_factor(nn, p.phase_err)
        lam = ph.wavelength(ll, kk, nn, E, mode)
        sex, sexp = ph.electron_size_div(p.emit_x, p.beta_x, p.eta_x, p.sigE)
        sey, seyp = ph.electron_size_div(p.emit_y, p.beta_y)
        sr, srp = ph.photon_size_div(lam, p.L, nn, NN, p.sigE, p.photon_model)
        Sx, Sxp = ph.total_size_div(sr, srp, sex, sexp)
        Sy, Syp = ph.total_size_div(sr, srp, sey, seyp)
        best_b[sel] = ph.brilliance(best_f[sel], Sx, Sxp, Sy, Syp)
    nan0 = lambda x: np.where(x > 0, x, np.nan)
    d.update(u_flux=nan0(best_f), u_afd=nan0(best_a), u_brill=nan0(best_b), u_n=best_n, u_K=best_K)
    # extra contours depend on the length mode
    if p.w_length_mode == "power":
        d.update(length=L_p, N=N_p, p_tot=ppm * L_p, pd=ph.power_density(E, BB, N_p, I, K))
    else:
        d.update(length=L_f, N=N_f, p_tot=ppm * L_f, pd=ph.power_density(E, BB, N_f, I, K))
    gc = gap_curves(p)
    d.update(gap_lu=gc["lu"], gaps=gc["gaps"], gap_B=gc["B"])
    return d


def phase_error_map(n_max=15, err_max=20.0, pts=201):
    n = np.arange(1, n_max + 1, 2)
    err = np.linspace(0, err_max, pts)
    NN, EE = np.meshgrid(n, err, indexing="ij")
    return {"n": n, "err": err, "I": ph.phase_error_factor(NN, EE)}


def summary(p: Params):
    """Scalar summary of the target device, one dict per harmonic."""
    Kt = target_K(p)
    B = float(ph.B_from_K(Kt, p.lu_t))
    gap = target_gap(p)
    rows = []
    for n in harmonics(p):
        q = undulator_quantities(p, p.lu_t, Kt, n)
        rows.append({k: float(np.asarray(v)) for k, v in q.items()} | {"n": n})
    head = {"lu_t": p.lu_t, "K_t": Kt, "B": B, "gap": gap,
            "N": float(ph.n_periods(p.L, p.lu_t)),
            "ptot": float(ph.power_total(p.E, B, p.L, p.I, p.mode)),
            "pd": float(ph.power_density(p.E, B, ph.n_periods(p.L, p.lu_t), p.I, Kt, p.lu_t, p.mode)),
            "ec": float(ph.critical_energy(p.E, B))}
    return head, rows


def export_csv(path: str, columns: dict):
    """Write 1-D arrays of equal length (or a 2-D map with its axes) to CSV."""
    keys = list(columns)
    arrs = [np.atleast_1d(np.asarray(columns[k], float)) for k in keys]
    if len(arrs) == 3 and arrs[2].ndim == 2:          # (x axis, y axis, map)
        x, y, z = arrs
        X, Y = np.meshgrid(x, y, indexing="ij")
        data = np.column_stack([X.ravel(), Y.ravel(), z.ravel()])
    else:
        n = max(a.size for a in arrs)
        data = np.column_stack([np.pad(a.ravel(), (0, n - a.size), constant_values=np.nan) for a in arrs])
    np.savetxt(path, data, delimiter=",", header=",".join(keys), comments="", fmt="%.6g")
