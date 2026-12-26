"""Validation tests for u4opt.  Run:  python -m pytest -q tests"""
import sys
import pathlib

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.special import kv

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from u4opt import physics as ph, model, Params            # noqa: E402
from radiation_integral import onaxis_afd_numeric          # noqa: E402


# ---------------------------------------------------------------- constants
def test_constants():
    assert ph.HC_EVM == pytest.approx(1.23984198e-6, rel=1e-8)
    # K = e B lu / (2 pi m c)
    e, m, c = 1.602176634e-19, 9.1093837015e-31, 299792458.0
    assert ph.K_COEF == pytest.approx(e / (2 * np.pi * m * c) * 1e-3, rel=2e-4)
    # critical energy 3 hbar c gamma^3 / (2 rho) with rho = 3.3356 E / B
    E, B = 3.0, 1.0
    ec = 3 * ph.HC_EVM / (4 * np.pi) * ph.gamma(E) ** 3 / ph.bending_radius(E, B) * 1e-3
    assert ph.critical_energy(E, B) == pytest.approx(ec, rel=2e-3)


# ---------------------------------------------------------------- resonance
def test_resonance_textbook():
    # X-ray Data Booklet: E1 [keV] = 0.950 E^2 / (lu[cm] (1 + K^2/2))
    for K in (0.5, 1.0, 2.0):
        assert ph.photon_energy(20, K, 1, 3) == pytest.approx(0.9496 * 9 / (2.0 * (1 + K * K / 2)), rel=1e-3)
    # README statement: lambda_1(K=0) == lambda_3(K=2)
    assert ph.wavelength(20, 0, 1, 3) == pytest.approx(ph.wavelength(20, 2, 3, 3), rel=1e-12)


def test_K_for_energy_roundtrip():
    for mode in ("planar", "helical"):
        n, e = (1, 3.0) if mode == "helical" else (3, 10.0)
        K = ph.K_for_energy(e, 20, n, 3.0, mode)
        assert ph.photon_energy(20, K, n, 3.0, mode) == pytest.approx(e, rel=1e-12)
    assert np.isnan(ph.K_for_energy(10.0, 20, 1, 3.0, "helical"))   # above E1(K=0): unreachable


# ---------------------------------------------------------------- spectra vs radiation integral
@pytest.mark.parametrize("mode,K,n", [("planar", 1.0, 1), ("planar", 2.0, 3), ("planar", 2.0, 5), ("helical", 1.0, 1)])
def test_afd_against_radiation_integral(mode, K, n):
    num = onaxis_afd_numeric(3.0, 0.3, 20.0, K, 30, n, mode, scan=201)
    ana = ph.afd_onaxis(30, 3.0, 0.3, K, n, mode)
    assert num / ana == pytest.approx(1.0, abs=2e-3)


def test_power_density_harmonic_sum_rule():
    """Sum over harmonics of the on-axis spectrum equals 10.84 B E^4 I N G(K)."""
    E, I, lu, N = 3.0, 0.3, 20.0, 100
    for K in (0.3, 1.0, 3.0):
        B = ph.B_from_K(K, lu)
        e1 = ph.photon_energy(lu, K, 1, E) * 1e3 * ph.E_CHARGE
        s = sum(ph.afd_onaxis(N, E, I, K, n) * 1e3 / N * e1 for n in range(1, 2001, 2)) * 1e-3
        assert s == pytest.approx(ph.power_density(E, B, N, I, K), rel=5e-4)


def test_helical_power_density_closed_form():
    E, I, lu, N, K = 3.0, 0.3, 20.0, 100, 1.5
    B = ph.B_from_K(K, lu)
    closed = 4.6257e-3 * B ** 2 * E ** 4 * I * N * lu / (1 + K ** 2) ** 3
    assert ph.power_density(E, B, N, I, K, lu, "helical") == pytest.approx(closed, rel=1e-3)


# ---------------------------------------------------------------- BM / wiggler
def test_G1_against_quad():
    for y in (1e-3, 0.1, 0.29, 1.0, 3.0, 10.0, 30.0):
        ref = y * quad(lambda t: kv(5 / 3, t), y, np.inf, limit=200)[0]
        assert ph.G1(y) == pytest.approx(ref, rel=1e-5)


def test_bm_power_per_mrad():
    """Integrated BM spectrum gives P = 14.08 E^4 I / rho  W/mrad."""
    E, I, B = 3.0, 0.3, 1.3
    ec = ph.critical_energy(E, B)
    P = quad(lambda e: ph.bm_flux(E, I, B, e) / 1e-3 * ph.E_CHARGE * 1e3, 0, 40 * ec, limit=400, points=[ec])[0]
    assert P == pytest.approx(14.08 * E ** 4 * I / ph.bending_radius(E, B), rel=2e-3)


def test_legacy_G1_approximation_is_wrong_off_ec():
    # v2 used G1(y) ~ 0.6522 y : right only at y = 1
    assert ph.G1(1.0) == pytest.approx(0.6522, rel=2e-3)
    assert 0.6522 * 5 / ph.G1(5.0) > 100


# ---------------------------------------------------------------- beam / brilliance
def test_brilliance_equals_huang_formula():
    lam, L = 1e-10, 2.0
    ex, ey, bx, by = 9.5e-10, 9.5e-12, 9.99, 1.6
    sr, srp = ph.photon_size_div(lam, L)
    sx, sxp = ph.electron_size_div(ex, bx)
    sy, syp = ph.electron_size_div(ey, by)
    Sx, Sxp = ph.total_size_div(sr, srp, sx, sxp)
    Sy, Syp = ph.total_size_div(sr, srp, sy, syp)
    F = 1e15
    er = lam / (4 * np.pi)
    zx, zy = 2 * np.pi * bx / L, 2 * np.pi * by / L
    huang = F / (4 * np.pi ** 2 * np.sqrt(er ** 2 + ex ** 2 + er * ex * (zx + 1 / zx))
                 * np.sqrt(er ** 2 + ey ** 2 + er * ey * (zy + 1 / zy))) * 1e-12
    assert ph.brilliance(F, Sx, Sxp, Sy, Syp) == pytest.approx(huang, rel=1e-12)


def test_tanaka_kitamura_limits():
    assert ph.Qa(0.0) == pytest.approx(1.0)
    assert ph.Qs(0.0) == pytest.approx(2.0)
    # Kim model reduces to sqrt(2 lam L)/4pi at zero spread
    sr, srp = ph.photon_size_div(1e-10, 2.0, 1, 100, 0.0, "kim")
    assert sr == pytest.approx(np.sqrt(2e-10 * 2) / (4 * np.pi))
    assert sr * srp == pytest.approx(1e-10 / (4 * np.pi))


def test_halbach_and_inverse():
    p = Params(magnet="Halbach", Br=1.38, M=4, h_ratio=0.5, fill=1.0)
    B = model.field(p, 10.0, 20.0)
    ref = 2 * 1.38 * np.sin(np.pi / 4) / (np.pi / 4) * (1 - np.exp(-np.pi)) * np.exp(-np.pi / 2)
    assert B == pytest.approx(ref, rel=1e-12)
    for mag in ("PPM", "HYB", "CPH", "Halbach", "SCU-Kim"):
        q = Params()
        q.set_exp_model(mag) if mag not in ("Halbach", "SCU-Kim") else setattr(q, "magnet", mag)
        Bq = model.field(q, 6.0, 20.0)
        assert model.gap_from_field(q, Bq, 20.0) == pytest.approx(6.0, rel=1e-9)


def test_phase_error_factor():
    assert ph.phase_error_factor(1, 0) == 1
    assert ph.phase_error_factor(3, 180 / np.pi) == pytest.approx(np.exp(-9))


# ---------------------------------------------------------------- model layer
def test_maps_run_and_shapes():
    p = Params()
    m = model.und_map(p)
    assert m["eph"].shape == (p.lu_pts, p.K_pts)
    assert np.all(m["cf"] <= 1.0 + 1e-12)
    w = model.wiggler_map(p)
    assert w["w_flux_pmax"].shape == (p.lu_pts, p.B_pts)
    # power-limited length really dissipates p_max
    assert np.nanmax(np.abs(w["p_tot"] - p.p_max)) < 1e-9
    t = model.tuning(p)
    assert set(t["curves"]) == {1, 3, 5, 7}


def test_legacy_preset_reader(tmp_path):
    f = tmp_path / "old.dat"
    f.write_text(str([3, 0.3, 2, 7, 1, 3.69, -5.07, 1.52, 1.38, 4, 0.5, 15, 22, 71, 1, 3, 21, 4, 5.5, 4, 13, 16, 1, 20, 20, 2.66]))
    p = Params.load(str(f))
    assert (p.a, p.b, p.c, p.lu_t, p.magnet) == (3.69, -5.07, 1.52, 20.0, "Custom")
    g = tmp_path / "new.json"
    p.save(str(g))
    assert Params.load(str(g), names_from_file=False) == p
    assert Params.load(str(g)).ring == "new"            # ring name from the file name


def test_coherent_fraction_drops_with_energy_spread():
    p = Params()
    K = model.target_K(p)
    p.sigE = 0.0
    cf0 = model.undulator_quantities(p, 20.0, K, 7)["cf"]
    p.sigE = 7.7e-4
    cf1 = model.undulator_quantities(p, 20.0, K, 7)["cf"]
    assert cf1 < cf0


def test_settings_files_roundtrip_and_igor_format(tmp_path):
    from u4opt import export_settings, import_settings
    p = Params()
    p.set_exp_model("CPH")
    p.mode, p.id_name, p.lu_t, p.K_auto, p.E, p.ring = "helical", "U18", 18.0, False, 2.5, "MyRing"
    export_settings(p, str(tmp_path / "r.txt"), "ring")
    export_settings(p, str(tmp_path / "i.txt"), "id")
    q = Params()
    assert len(import_settings(q, str(tmp_path / "r.txt"))) == 9
    assert len(import_settings(q, str(tmp_path / "i.txt"))) == 21
    for k in ("E", "ring", "magnet", "a", "mode", "id_name", "lu_t", "K_auto"):
        assert getattr(q, k) == getattr(p, k)
    # a file as written by Igor (CRLF, comment, mixed keys, unknown key)
    f = tmp_path / "igor.txt"
    f.write_bytes(b"# U4Opt ring settings\r\nkind=ring\r\nring=SPring-8\r\nE_e=8\r\nmag_type=9\r\nfoo=1\r\n")
    r = Params()
    assert import_settings(r, str(f)) == ["E_e", "mag_type"]
    assert (r.E, r.magnet, r.ring) == (8.0, "Halbach", "SPring-8")


def test_names_from_filename_and_presets(tmp_path):
    from u4opt.params import (names_from_filename, filename_from_names, write_default_presets, list_presets,
                              preset_kind, read_partial)
    assert names_from_filename("MAX-IV_HYB16-5_DanMAX.json") == ("MAX-IV", "HYB16-5")
    assert names_from_filename("/a/b/SPS-II.json") == ("SPS-II", "")
    assert names_from_filename("SPS-II_HYB20.json") == ("SPS-II", "HYB20")
    assert filename_from_names("MAX IV", "HYB16.5", "DanMAX") == "MAX-IV_HYB16-5_DanMAX.json"
    # saved full preset -> names come back from the file name, not from stale contents
    p = Params(); p.ring, p.id_name = "Old", "OldID"
    f = tmp_path / "MAX-IV_HYB16-5_DanMAX.json"
    p.save(str(f))
    q = Params.load(str(f))
    assert (q.ring, q.id_name) == ("MAX-IV", "HYB16-5")
    assert write_default_presets(tmp_path / "pre") == 3 + 11 + 5
    lp = list_presets(tmp_path / "pre")
    assert [len(lp[k]) for k in ("ring", "id", "full")] == [3, 11, 5]
    assert preset_kind(str(lp["ring"][0])) == "ring" and preset_kind(str(lp["full"][0])) == "full"
    assert read_partial(str(tmp_path / "pre" / "ids" / "HYB20.json"))["lu_t"] == 20
    assert write_default_presets(tmp_path / "pre") == 0          # existing files are kept


def test_preset_stores_tuning_display_selection(tmp_path):
    p = Params()
    p.tune_und, p.tune_bm, p.tune_mpw = False, True, True
    f = tmp_path / "SPS-II_MPW.json"
    p.save(str(f))
    q = Params.load(str(f))
    assert (q.tune_und, q.tune_bm, q.tune_mpw) == (False, True, True)
    # presets written before v3.09 (no tune_* keys) keep the default: undulator only
    import json
    d = json.loads(f.read_text())
    for k in ("tune_und", "tune_bm", "tune_mpw"):
        d["params"].pop(k)
    f.write_text(json.dumps(d))
    r = Params.load(str(f))
    assert (r.tune_und, r.tune_bm, r.tune_mpw) == (True, False, False)


def test_save_id_preset_only(tmp_path):
    from u4opt.params import Params, save_partial_preset, preset_kind, read_partial, ID_FIELDS
    p = Params(); p.lu_t = 24.0; p.L = 1.0; p.E = 3.0
    f = tmp_path / "HYB24.json"
    save_partial_preset(p, str(f), "id")
    assert preset_kind(str(f)) == "id"
    vals = read_partial(str(f))
    assert set(vals) == set(ID_FIELDS) and vals["lu_t"] == 24.0 and "E" not in vals


def test_low_K_device_has_tuning_range():
    from u4opt.params import Params
    from u4opt import model
    p = Params(); p.lu_t = 7.0; p.K_auto = False; p.K_t = 0.09; p.K_tune_min = 0.5
    t = model.tuning(p)
    assert abs(t["K"][0] - 0.009) < 1e-9 and abs(t["K"][-1] - 0.09) < 1e-9
    y = t["curves"][1]["flux"]
    assert y[-1] / y[0] > 10            # a visible (near-vertical) curve, not a point


def test_target_K_follows_min_gap_outside_valid_range():
    from u4opt.params import Params
    from u4opt import model
    p = Params(); p.magnet = "Halbach"; p.Br = 1.24; p.M = 2; p.h_ratio = 0.5; p.fill = 2 / 3
    p.gl_min, p.gl_max = 0.001, 1.0; p.gap_min = 5.0; p.K_auto = True; p.K_t = 2.0
    Ks = []
    for lu in (4.0, 5.0, 6.0, 8.0):        # g/lu = 1.25, 1.0 (edge), 0.83, 0.63
        p.lu_t = lu
        Ks.append(model.target_K(p))
    assert all(k < 0.5 for k in Ks) and Ks == sorted(Ks)     # small and rising with period, never the stale 2.0
    p.lu_t = 4.0
    assert model.target_extrapolated(p)
    p.lu_t = 8.0
    assert not model.target_extrapolated(p)


def test_overlay_lock_undo_clear():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from u4opt import gui
    w = gui.MainWindow()
    w.tabs.setCurrentIndex(1)
    tp = w.pages[1]
    n0 = len(tp._hover_lines)
    w.p.L = 2.0; w.recalc()                       # parameter change: nothing is kept
    assert len(tp._hover_lines) == n0 and not tp.locks
    tp.lock()                                     # snapshot of L = 2 m
    w.p.L = 4.0; w.recalc()
    assert len(tp.locks) == 1 and len(tp._hover_lines) == 2 * n0
    assert any("#1" in nm and "L=2" in nm for _, nm in tp._hover_lines)
    w.p.L = 5.0; w.recalc()                       # still only one locked set
    assert len(tp._hover_lines) == 2 * n0
    tp.q.setCurrentIndex(1)                        # other quantity: locked set recomputed
    assert len(tp._hover_lines) >= 2
    tp.lock(); tp.undo_lock(); assert len(tp.locks) == 1
    tp.clear_locks(); assert not tp.locks
    w.close()


def test_target_gap_fixed_K_roundtrip():
    from u4opt.params import Params
    from u4opt import model
    p = Params(); p.lu_t = 20.0; p.K_auto = True
    K0 = model.target_K(p)
    assert model.target_gap(p) == p.gap_min
    p.K_auto = False; p.K_t = K0                       # same K fixed -> same gap
    assert abs(model.target_gap(p) - p.gap_min) < 1e-6
    p.K_t = 0.5 * K0                                   # lower K -> larger gap
    assert model.target_gap(p) > p.gap_min
