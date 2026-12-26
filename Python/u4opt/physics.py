"""
u4opt.physics -- analytic undulator / wiggler / bending-magnet radiation formulas.

All functions are pure and NumPy-vectorised.  The SAME formulas, constants and
units are implemented in the Igor Pro procedure U4Opt.ipf (v3) so that both
front-ends give identical numbers (see tests/test_cross_check.py).

Units (used everywhere unless stated otherwise)
-----------------------------------------------
E      electron energy            GeV
I      beam current               A
L      device length              m
lu     period length              mm
B      peak magnetic field        T
eph    photon energy              keV
lam    wavelength                 m
emit   emittance                  m rad
beta   beta function              m
sigE   relative energy spread     (dimensionless, rms)
size / divergence returned in     m / rad  (GUI converts to um / urad)

References
----------
[Kim89]  K.-J. Kim, AIP Conf. Proc. 184, 565 (1989).
[XDB]    X-ray Data Booklet, sec. 2.1-2.2 (LBNL, 2009).
[TK09]   T. Tanaka & H. Kitamura, J. Synchrotron Rad. 16, 380 (2009).
[Wal19]  R. P. Walker, PRAB 22, 050704 (2019).
[Huang17] J.-C. Huang et al., PRAB 20, 064801 (2017).
"""
from __future__ import annotations

import numpy as np
from scipy.special import jv, kv, erf

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
ME_C2_GEV = 0.51099895e-3      # electron rest energy (GeV)
HC_EVM = 1.239841984e-6        # h c (eV m)
E_CHARGE = 1.602176634e-19     # C
K_COEF = 0.09337               # K = K_COEF * B[T] * lu[mm]   (e/(2 pi m c) = 93.37 /T/m)
C_FLUX = 1.431e14              # central-cone flux, ph/s/0.1%bw      [XDB eq. 17]
C_AFD = 1.744e14               # on-axis angular flux density       [XDB eq. 13]
C_BM_FLUX = 2.457e13           # BM flux per mrad horizontal         [XDB eq. 5]
C_BM_AFD = 1.327e13            # BM on-axis angular flux density     [XDB eq. 6]
C_EC = 0.665                   # critical energy eps_c = 0.665 E^2 B (keV)
C_PTOT = 0.633                 # total power  P = 0.633 E^2 B^2 L I  (kW)     [Kim89]
C_PD = 10.84                   # on-axis power density 10.84 B E^4 I N G(K) (W/mrad^2) [Kim89]

PLANAR, HELICAL = "planar", "helical"


def _arr(x):
    return np.asarray(x, dtype=float)


# --------------------------------------------------------------------------
# Kinematics / resonance
# --------------------------------------------------------------------------
def gamma(E):
    """Lorentz factor for electron energy E (GeV)."""
    return _arr(E) / ME_C2_GEV


def K_from_B(B, lu):
    """Deflection parameter K from peak field B (T) and period lu (mm)."""
    return K_COEF * _arr(B) * _arr(lu)


def B_from_K(K, lu):
    """Peak field (T) from K and period lu (mm)."""
    return _arr(K) / (K_COEF * _arr(lu))


def _kfac(K, mode):
    """1 + K^2/2 (planar) or 1 + K^2 (helical, K = Kx = Ky)."""
    K = _arr(K)
    return 1.0 + K ** 2 if mode == HELICAL else 1.0 + K ** 2 / 2.0


def wavelength(lu, K, n, E, mode=PLANAR, theta=0.0):
    """Resonant wavelength (m) of harmonic n at polar angle theta (rad)."""
    g = gamma(E)
    return _arr(lu) * 1e-3 / (2.0 * _arr(n) * g ** 2) * (_kfac(K, mode) + (g * _arr(theta)) ** 2)


def photon_energy(lu, K, n, E, mode=PLANAR):
    """On-axis photon energy (keV) of harmonic n."""
    return HC_EVM / wavelength(lu, K, n, E, mode) * 1e-3


def K_for_energy(eph, lu, n, E, mode=PLANAR):
    """K needed to put harmonic n at photon energy eph (keV); NaN if unreachable."""
    e0 = photon_energy(lu, 0.0, n, E, mode)            # energy at K = 0
    r = e0 / _arr(eph) - 1.0
    with np.errstate(invalid="ignore"):
        K2 = 2.0 * r if mode == PLANAR else r
        return np.where(K2 >= 0, np.sqrt(np.abs(K2)), np.nan)


# --------------------------------------------------------------------------
# Undulator spectral functions
# --------------------------------------------------------------------------
def Fn(K, n, mode=PLANAR):
    """On-axis brightness function F_n(K) [Kim89].

    planar : n^2 K^2/(1+K^2/2)^2 [J_(n-1)/2(x) - J_(n+1)/2(x)]^2,  x = n K^2/(4(1+K^2/2))
    helical: 2 K^2/(1+K^2)^2 for n = 1, zero on axis for n > 1
    """
    K = _arr(K)
    n = _arr(n)
    if mode == HELICAL:
        return np.where(n == 1, 2.0 * K ** 2 / (1.0 + K ** 2) ** 2, 0.0)
    a = 1.0 + K ** 2 / 2.0
    x = n * K ** 2 / (4.0 * a)
    return (n * K / a) ** 2 * (jv((n - 1) / 2.0, x) - jv((n + 1) / 2.0, x)) ** 2


def Qn(K, n, mode=PLANAR):
    """Central-cone flux function Q_n(K) = (1+K^2/2) F_n / n  (helical: (1+K^2) F_1)."""
    return _kfac(K, mode) * Fn(K, n, mode) / _arr(n)


def GK(K):
    """Angular power-density function G(K) [Kim89]; G -> 1 for K >> 1."""
    K = _arr(K)
    return K * (K ** 6 + 24.0 / 7.0 * K ** 4 + 4.0 * K ** 2 + 16.0 / 7.0) / (1.0 + K ** 2) ** 3.5


def n_periods(L, lu, integer=True):
    """Number of periods N = L / lu (floor if integer)."""
    N = _arr(L) * 1e3 / _arr(lu)
    return np.floor(N + 1e-9) if integer else N


def flux_cc(N, K, n, I, mode=PLANAR):
    """Photon flux in the central cone (ph/s/0.1%bw), single electron, no spread."""
    return C_FLUX * _arr(N) * Qn(K, n, mode) * _arr(I)


def afd_onaxis(N, E, I, K, n, mode=PLANAR):
    """On-axis angular flux density (ph/s/mrad^2/0.1%bw), filament beam."""
    return C_AFD * _arr(N) ** 2 * _arr(E) ** 2 * _arr(I) * Fn(K, n, mode)


def power_total(E, B, L, I, mode=PLANAR):
    """Total radiated power (kW).  B = peak field per plane."""
    f = 2.0 if mode == HELICAL else 1.0
    return f * C_PTOT * _arr(E) ** 2 * _arr(B) ** 2 * _arr(L) * _arr(I)


def power_density(E, B, N, I, K, lu=None, mode=PLANAR):
    """On-axis angular power density (kW/mrad^2).

    planar : 10.84 B E^4 I N G(K)  [Kim89]  (W/mrad^2)
    helical: only the fundamental reaches the axis; integrating its sinc^2
             line (width 1/N) gives  dP/dOmega = AFD_1 * (1/N)/1e-3 * eps_1.
    """
    if mode == HELICAL:
        if lu is None:
            lu = _arr(K) / (K_COEF * _arr(B))
        e1 = photon_energy(lu, K, 1, E, HELICAL) * 1e3 * E_CHARGE        # J
        return afd_onaxis(N, E, I, K, 1, HELICAL) * 1e3 / _arr(N) * e1 * 1e-3
    return C_PD * _arr(B) * _arr(E) ** 4 * _arr(I) * _arr(N) * GK(K) * 1e-3


# --------------------------------------------------------------------------
# Photon beam, electron beam, brilliance, coherence
# --------------------------------------------------------------------------
def Qa(x):
    """Tanaka-Kitamura energy-spread function for divergence [TK09]; Qa(0) = 1."""
    x = np.abs(_arr(x))
    out = np.ones_like(x)
    m = x > 1e-3
    xm = x[m]
    out[m] = np.sqrt(2 * xm ** 2 / (-1 + np.exp(-2 * xm ** 2) + np.sqrt(2 * np.pi) * xm * erf(np.sqrt(2) * xm)))
    # series for small x: Qa = 1 + x^2/6 + O(x^4)
    xs = x[~m]
    out[~m] = 1.0 + xs ** 2 / 6.0
    return out if out.ndim else float(out)


def Qs(x):
    """Tanaka-Kitamura energy-spread function for size [TK09]; Qs(0) = 2."""
    return 2.0 * np.power(Qa(_arr(x) / 4.0), 2.0 / 3.0)


def photon_size_div(lam, L, n=1, N=None, sigE=0.0, model="kim"):
    """Natural photon source size (m) and divergence (rad).

    model 'kim'    : sigma_r = sqrt(2 lam L)/(4 pi),  sigma_r' = sqrt(lam/(2L))   [Kim89]
                     energy spread: sigma_r' *= Qa(eps), sigma_r *= Qs(eps)/2
                     (reduces exactly to Kim when sigE = 0)
    model 'tanaka' : as published in [TK09]: sigma_r' *= Qa(eps), sigma_r *= Qs(eps)
                     (source size twice Kim's at sigE = 0)
    eps = 2 pi n N sigE  (normalised energy spread)
    """
    lam = _arr(lam)
    sr = np.sqrt(2.0 * lam * L) / (4.0 * np.pi)
    srp = np.sqrt(lam / (2.0 * L))
    eps = 2.0 * np.pi * _arr(n) * (_arr(N) if N is not None else 0.0) * sigE
    qa = Qa(eps)
    qs = Qs(eps)
    if model == "tanaka":
        return sr * qs, srp * qa
    return sr * qs / 2.0, srp * qa


def electron_size_div(emit, beta, eta=0.0, sigE=0.0):
    """Electron rms size (m) and divergence (rad) from emittance, beta, dispersion."""
    emit = _arr(emit)
    beta = _arr(beta)
    return np.sqrt(emit * beta + (eta * sigE) ** 2), np.sqrt(emit / beta)


def total_size_div(sr, srp, se, sep):
    """Gaussian convolution of photon and electron beams."""
    return np.sqrt(sr ** 2 + se ** 2), np.sqrt(srp ** 2 + sep ** 2)


def brilliance(F, Sx, Sxp, Sy, Syp):
    """Average brilliance (ph/s/mm^2/mrad^2/0.1%bw) from flux F and total
    sizes (m) / divergences (rad).  Equivalent to [Huang17] / [Wal19] eq. for
    eps_r = lam/4pi and beta_r = L/2pi."""
    return _arr(F) / (4.0 * np.pi ** 2 * Sx * Sxp * Sy * Syp * 1e12)


def coherent_fraction(lam, Sx, Sxp):
    """Coherent fraction in one plane: (lam/4pi)/(Sigma Sigma'), Sigma = total size (m),
    Sigma' = total divergence (rad).  Equals sigma_r sigma_r'/(Sigma Sigma') for Kim's photon beam."""
    return _arr(lam) / (4.0 * np.pi) / (Sx * Sxp)


def phase_error_factor(n, sig_phi_deg):
    """Intensity reduction exp(-(n sigma_phi)^2) of harmonic n [Wal19, SPECTRA]."""
    return np.exp(-(_arr(n) * np.deg2rad(sig_phi_deg)) ** 2)


# --------------------------------------------------------------------------
# Bending magnet / wiggler
# --------------------------------------------------------------------------
def critical_energy(E, B):
    """Critical photon energy (keV): 0.665 E^2 B."""
    return C_EC * _arr(E) ** 2 * _arr(B)


def bending_radius(E, B):
    """Bending radius (m): rho = 3.3356 E / B."""
    return 3.33564 * _arr(E) / _arr(B)


def estimate_bm_field(E):
    """Empirical BM field (T) from ring energy (fit to Lightsources2018.csv,
    kept from U4Opt v1/v2): circumference C(E) fit, rho = C/(2 pi 4.5)."""
    E = _arr(E)
    C = 205.687 * np.exp(-0.0056 * (E - 0.204) ** 2 + 0.31 * (E - 0.204)) - 196.846
    rho = C / (2 * np.pi * 4.5)
    return 3.33564 * E / rho


# Tabulated integral of K_5/3 for G1(y) = y * int_y^inf K_5/3(t) dt
def _build_k53_table():
    from scipy.integrate import quad
    ys = np.logspace(-7, np.log10(80.0), 1200)
    # integrate segment by segment from the top down
    vals = np.zeros_like(ys)
    acc = quad(lambda t: kv(5.0 / 3.0, t), ys[-1], np.inf)[0]
    vals[-1] = acc
    for i in range(len(ys) - 2, -1, -1):
        acc += quad(lambda t: kv(5.0 / 3.0, t), ys[i], ys[i + 1], limit=200)[0]
        vals[i] = acc
    from scipy.interpolate import CubicSpline
    return CubicSpline(np.log(ys), np.log(vals))


_K53 = None


def int_K53(y):
    """int_y^inf K_5/3(t) dt  (cubic spline in log-log, rel. error < 1e-6)."""
    global _K53
    if _K53 is None:
        _K53 = _build_k53_table()
    y = _arr(y)
    yc = np.clip(y, 1e-7, 80.0)
    out = np.exp(_K53(np.log(yc)))
    # asymptotic beyond table: int ~ sqrt(pi/2y) e^-y (1 + 55/(72 y))
    big = y > 80.0
    if np.any(big):
        yb = y[big] if out.ndim else y
        asym = np.sqrt(np.pi / (2 * yb)) * np.exp(-yb) * (1 + 55.0 / (72.0 * yb))
        if out.ndim:
            out[big] = asym
        else:
            out = asym
    return out


def G1(y):
    """G1(y) = y * int_y^inf K_5/3  (BM spectral flux function)."""
    return _arr(y) * int_K53(y)


def H2(y):
    """H2(y) = y^2 K_2/3(y/2)^2  (BM on-axis angular flux function)."""
    y = _arr(y)
    return y ** 2 * kv(2.0 / 3.0, y / 2.0) ** 2


def bm_flux(E, I, B, eph):
    """BM flux per mrad horizontal (ph/s/mrad/0.1%bw)."""
    return C_BM_FLUX * _arr(E) * _arr(I) * G1(_arr(eph) / critical_energy(E, B))


def bm_afd(E, I, B, eph):
    """BM on-axis angular flux density (ph/s/mrad^2/0.1%bw)."""
    return C_BM_AFD * _arr(E) ** 2 * _arr(I) * H2(_arr(eph) / critical_energy(E, B))


def wiggler_flux(E, I, B, N, eph):
    """Multipole wiggler flux per mrad horizontal = 2N x BM (ph/s/mrad/0.1%bw)."""
    return 2.0 * _arr(N) * bm_flux(E, I, B, eph)


def wiggler_afd(E, I, B, N, eph):
    """Multipole wiggler on-axis angular flux density = 2N x BM."""
    return 2.0 * _arr(N) * bm_afd(E, I, B, eph)


def wiggler_fan_angle(K, E):
    """Full horizontal fan angle (mrad): 2 sqrt(1+K^2)/gamma  (Tatchyn 1993)."""
    return 2.0 * np.sqrt(1.0 + _arr(K) ** 2) / gamma(E) * 1e3


def power_per_length(E, B, I, mode=PLANAR):
    """Radiated power per metre of device (kW/m)."""
    return power_total(E, B, 1.0, I, mode)


def bm_brilliance_approx(afd, Sx_um, Sy_um):
    """Rough BM/MPW brilliance: AFD / (2 pi Sx Sy) with electron sizes in um.
    Ignores the photon source size and depth-of-field (order-of-magnitude only)."""
    return _arr(afd) / (2.0 * np.pi * _arr(Sx_um) * _arr(Sy_um) * 1e-6)
