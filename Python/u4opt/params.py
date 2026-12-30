"""
u4opt.params -- one parameter set shared by the GUI, scripts and presets.

Parameter names and defaults are the same as the Igor globals in
root:Packages:U4Opt (see U4Opt.ipf, U4_InitGlobals).
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from dataclasses import dataclass, asdict, field, fields

# --------------------------------------------------------------------------
# Magnet field models.  'exp' models: B = a exp[(g/lu)(b + c g/lu)]
# --------------------------------------------------------------------------
EXP_MODELS = {
    # key: (label, a, b, c, reference)
    "PPM": ("Pure permanent magnet", 2.076, -3.24, 0.0, "Elleaume et al., NIM A 455, 503 (2000)"),
    "HYB": ("Hybrid, vanadium-permendur poles", 3.694, -5.068, 1.52, "Elleaume et al., NIM A 455, 503 (2000)"),
    "HFe": ("Hybrid, iron poles", 3.381, -4.73, 1.198, "Elleaume et al., NIM A 455, 503 (2000)"),
    "HCo": ("Hybrid, Co-Fe poles", 3.33, -5.47, 1.8, "Kim, NIM A 546, 604 (2005)"),
    "CPM": ("Cryogenic permanent magnet (PPM)", 3.502, -3.604, 0.359, "ANL report 137001 (2017)"),
    "CPH": ("Cryogenic hybrid", 4.625, -5.251, 2.079, "Huang et al., PRAB 20, 064801 (2017)"),
    "SCM": ("Superconducting (Nb-Ti)", 12.42, -4.79, 0.385, "Elleaume et al., NIM A 455, 503 (2000)"),
    "Custom": ("User coefficients (a, b, c)", 2.076, -3.24, 0.0, ""),
}
OTHER_MODELS = {
    "Halbach": "PPM, Halbach (Br, M, h/lu, fill)",
    "SCU-Kim": "Superconducting, Kim (2005) fit",
}
MAGNET_MODELS = list(EXP_MODELS) + list(OTHER_MODELS)


@dataclass
class Params:
    # ---- machine / electron beam -----------------------------------------
    ring: str = "SPS-II"
    id_name: str = ""            # name of the insertion device (settings files)
    E: float = 3.0               # GeV
    I: float = 0.3               # A
    emit_x: float = 9.5e-10      # m rad
    coupling: float = 0.01       # emit_y / emit_x
    beta_x: float = 9.99         # m
    beta_y: float = 1.6          # m
    eta_x: float = 0.0           # m, dispersion at the source
    sigE: float = 7.7e-4         # relative rms energy spread
    bm_field: float = 0.0        # T, 0 = estimate from E
    # ---- insertion device --------------------------------------------------
    L: float = 3.0               # m, device length
    mode: str = "planar"         # 'planar' | 'helical'
    n_har: int = 7               # harmonic for maps / highest harmonic for tuning curves
    phase_err: float = 0.0       # deg rms
    photon_model: str = "kim"    # 'kim' | 'tanaka'
    # ---- magnet ------------------------------------------------------------
    magnet: str = "PPM"
    a: float = 2.076
    b: float = -3.24
    c: float = 0.0
    Br: float = 1.38             # T
    M: int = 4                   # blocks per period
    h_ratio: float = 0.5         # magnet height / period
    fill: float = 1.0            # Halbach filling factor epsilon (1 = no air gap)
    gl_min: float = 0.001        # validity window of gap/lu
    gl_max: float = 1.0
    # ---- ranges ------------------------------------------------------------
    lu_min: float = 15.0
    lu_max: float = 25.0
    lu_pts: int = 71
    K_min: float = 1.0
    K_max: float = 3.0
    K_pts: int = 21
    gap_min: float = 4.0
    gap_max: float = 10.0
    gap_pts: int = 4
    # ---- target device (tuning curves) -------------------------------------
    lu_t: float = 20.0
    K_t: float = 2.0
    K_auto: bool = True          # K_t from the field model at gap_min
    K_tune_min: float = 0.5
    tune_pts: int = 101
    # ---- spectra axes ------------------------------------------------------
    eph_min: float = 0.1         # keV
    eph_max: float = 100.0
    # ---- tuning-curve display selection (saved in presets) ------------------
    tune_und: bool = True        # undulator harmonics
    tune_bm: bool = False        # bending magnet
    tune_mpw: bool = False       # multipole wiggler (target device as wiggler)
    # ---- wiggler / field-period map ---------------------------------------
    B_min: float = 1.0           # T
    B_max: float = 8.0
    B_pts: int = 100
    eph_w: float = 50.0          # keV
    p_max: float = 25.0          # kW
    w_length_mode: str = "power"  # 'power' (L = Pmax / P') | 'fixed' (L above)

    # ------------------------------------------------------------------------
    @property
    def emit_y(self) -> float:
        return self.emit_x * self.coupling

    def set_exp_model(self, key: str) -> None:
        self.magnet = key
        if key in EXP_MODELS and key != "Custom":
            _, self.a, self.b, self.c, _ = EXP_MODELS[key]

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str) -> None:
        """Save the full parameter set as a JSON preset (kind 'full')."""
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"u4opt": 3, "kind": "full", "params": self.to_dict()}, fh, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "Params":
        names = {f.name for f in fields(cls)}
        p = cls()
        for k, v in d.items():
            if k in names:
                setattr(p, k, type(getattr(p, k))(v))
        return p

    @classmethod
    def load(cls, path: str, names_from_file: bool = True) -> "Params":
        """Load a full preset (.json, or a v0.006 .dat list). The ring and ID names are
        taken from the file name (see names_from_filename) unless names_from_file=False."""
        txt = open(path, encoding="utf-8").read().strip()
        if txt.startswith("{"):
            d = json.loads(txt)
            p = cls.from_dict(d.get("params", d))
        else:
            p = cls.from_legacy_list(ast.literal_eval(txt))
        if names_from_file:
            p.ring, p.id_name = names_from_filename(path)
        return p

    @classmethod
    def from_legacy_list(cls, v: list) -> "Params":
        """Read a U4Opt v0.006 Python preset (.dat, 26-element list)."""
        p = cls()
        p.E, p.I, p.L, p.n_har = float(v[0]), float(v[1]), float(v[2]), int(v[3])
        idx = int(v[4])
        legacy = ["PPM", "HYB", "CPH", "SCM", "Halbach", "Halbach"]
        p.magnet = legacy[idx] if idx < len(legacy) else "PPM"
        p.mode = "helical" if idx == 5 else "planar"
        p.a, p.b, p.c = map(float, v[5:8])
        if p.magnet in EXP_MODELS:
            p.magnet = "Custom"          # keep the saved coefficients
        p.Br, p.M, p.h_ratio = float(v[8]), int(v[9]), float(v[10])
        p.lu_min, p.lu_max, p.lu_pts = float(v[11]), float(v[12]), int(v[13])
        p.K_min, p.K_max, p.K_pts = float(v[14]), float(v[15]), int(v[16])
        p.gap_min, p.gap_max, p.gap_pts = float(v[17]), float(v[18]), int(v[19])
        p.eph_min, p.eph_max = float(v[22]), float(v[23])
        p.lu_t, p.K_t = float(v[24]), float(v[25])
        return p


# --------------------------------------------------------------------------
# Presets
# --------------------------------------------------------------------------
# Rings: E (GeV), I (A), emit_x (m rad), coupling, beta_x, beta_y (m), eta_x (m), sigE
RING_PRESETS = {
    "SPS-II": dict(E=3.0, I=0.30, emit_x=9.5e-10, coupling=0.01, beta_x=9.99, beta_y=1.6, eta_x=0.0, sigE=7.7e-4),
    "SPring-8": dict(E=8.0, I=0.10, emit_x=2.395e-9, coupling=0.002, beta_x=31.2, beta_y=5.0, eta_x=0.146, sigE=1.1e-3),
    "SPS-I": dict(E=1.2, I=0.15, emit_x=5.516e-8, coupling=0.0678, beta_x=31.2, beta_y=3.884, eta_x=0.0, sigE=1.0e-4),
}

# Insertion devices: magnet model, period and minimum gap (and optional extras)
ID_PRESETS = {
    "PPM32": dict(magnet="PPM", lu_t=32, gap_min=8.0, K_auto=True, mode="planar"),
    "PPM60": dict(magnet="PPM", lu_t=60, gap_min=25.6, K_auto=True, mode="planar"),
    "PPM62": dict(magnet="PPM", lu_t=62, gap_min=8.0, K_auto=True, mode="planar"),
    "HYB19": dict(magnet="HYB", lu_t=19, gap_min=5.2, K_auto=True, mode="planar"),
    "HYB20": dict(magnet="HYB", lu_t=20, gap_min=5.2, K_auto=True, mode="planar"),
    "HYB52": dict(magnet="HYB", lu_t=52, gap_min=7.0, K_auto=True, mode="planar"),
    "MMM10": dict(magnet="Halbach", lu_t=10, gap_min=4.2, M=2, Br=1.24, h_ratio=0.5, fill=2 / 3, K_auto=True, mode="planar"),
    "MMM8": dict(magnet="Halbach", lu_t=8, gap_min=3.2, M=2, Br=1.24, h_ratio=0.5, fill=2 / 3, K_auto=True, mode="planar"),
    "MMM6": dict(magnet="Halbach", lu_t=6, gap_min=2.2, M=2, Br=1.24, h_ratio=0.5, fill=2 / 3, K_auto=True, mode="planar"),
    "MMM4": dict(magnet="Halbach", lu_t=4, gap_min=1.6, M=2, Br=1.24, h_ratio=0.5, fill=2 / 3, K_auto=True, mode="planar"),
    # APPLE-II approximated as a Halbach PPM with Br = 0.62 T in helical mode (APS LS-313, 2009)
    "APPLE-II (helical)": dict(magnet="Halbach", mode="helical", n_har=1, M=4, Br=0.62, h_ratio=0.5, fill=1.0, K_auto=True),
}

# Combined presets carried over from the v0.006 Python front-end (E, I, ID).
# Electron-beam optics of these rings are not included: enter them by hand.
COMBINED_PRESETS = {
    "SPS-II U20 (HYB)": dict(ring="SPS-II", E=3.0, I=0.3, magnet="HYB", lu_min=15, lu_max=22, lu_t=20, gap_min=5.2, gap_max=10.0),
    "NanoTerasu U22 (PPM)": dict(E=3.0, I=0.3, magnet="PPM", lu_min=17, lu_max=24, lu_t=22, gap_min=4.0, gap_max=5.5),
    "KEK PF U16 (PPM)": dict(E=2.6, I=0.3, magnet="PPM", lu_min=12, lu_max=20, lu_pts=81, K_min=0.5, K_max=2.5, lu_t=16, gap_min=4.0, gap_max=5.5),
    "SPring-8 U32 (PPM)": dict(ring="SPring-8", E=8.0, I=0.1, magnet="PPM", lu_min=28, lu_max=35, K_min=0.5, K_max=3.0, lu_t=32, gap_min=8.0, gap_max=12.0),
    "MAX IV DanMAX U16 (HYB)": dict(E=3.0, I=0.3, magnet="HYB", lu_min=15, lu_max=22, lu_t=16, gap_min=4.0, gap_max=5.5),
}


def apply_preset(p: Params, preset: dict) -> Params:
    """Apply a preset dictionary in place (ring name expands to ring optics)."""
    d = dict(preset)
    ring = d.pop("ring", None)
    if ring in RING_PRESETS:
        p.ring = ring
        for k, v in RING_PRESETS[ring].items():
            setattr(p, k, v)
    for k, v in d.items():
        if k == "magnet":
            p.set_exp_model(v) if v in EXP_MODELS else setattr(p, "magnet", v)
        else:
            setattr(p, k, type(getattr(p, k))(v))
    return p


# --------------------------------------------------------------------------
# Settings files (shared with Igor U4_ImportSettings / U4_ExportSettings)
# Plain "key=value" lines, '#' comments, Igor global names as keys.
# --------------------------------------------------------------------------
# Igor key -> (Python field, to_file, from_file)
_MODE = (lambda v: 1 if v == "helical" else 0, lambda x: "helical" if int(round(float(x))) == 1 else "planar")
_PHM = (lambda v: 1 if v == "tanaka" else 0, lambda x: "tanaka" if int(round(float(x))) == 1 else "kim")
_MAG = (lambda v: MAGNET_MODELS.index(v) + 1, lambda x: MAGNET_MODELS[int(round(float(x))) - 1])
_BOOL = (lambda v: int(bool(v)), lambda x: bool(int(round(float(x)))))
_F = (float, float)
_I = (int, lambda x: int(round(float(x))))

RING_FILE_KEYS = {
    "E_e": ("E", _F), "I_e": ("I", _F), "emit_x": ("emit_x", _F), "coupling": ("coupling", _F),
    "beta_x": ("beta_x", _F), "beta_y": ("beta_y", _F), "eta_x": ("eta_x", _F), "sig_E": ("sigE", _F),
    "bm_B": ("bm_field", _F),
}
ID_FILE_KEYS = {
    "L_id": ("L", _F), "pol": ("mode", _MODE), "n_har": ("n_har", _I), "ph_err": ("phase_err", _F),
    "ph_model": ("photon_model", _PHM), "mag_type": ("magnet", _MAG), "mag_a": ("a", _F), "mag_b": ("b", _F),
    "mag_c": ("c", _F), "Br": ("Br", _F), "M_blk": ("M", _I), "h_ratio": ("h_ratio", _F), "fill_f": ("fill", _F),
    "gl_min": ("gl_min", _F), "gl_max": ("gl_max", _F), "gap_min": ("gap_min", _F), "gap_max": ("gap_max", _F),
    "gap_pnt": ("gap_pts", _I), "lu_t": ("lu_t", _F), "K_t": ("K_t", _F), "K_auto": ("K_auto", _BOOL),
}


def export_settings(p: Params, path: str, kind: str = "ring") -> None:
    """Write the ring ('ring') or insertion-device ('id') settings to a key=value text file."""
    import datetime
    keys = RING_FILE_KEYS if kind == "ring" else ID_FILE_KEYS
    name_key, name = ("ring", p.ring) if kind == "ring" else ("id_name", p.id_name)
    from . import __version__
    lines = [f"# U4Opt {kind} settings, v{__version__}, {datetime.datetime.now():%Y-%m-%d %H:%M:%S}",
             "# key=value; units: GeV, A, m rad, m, T, mm, deg; pol 0 planar 1 helical; ph_model 0 Kim 1 Tanaka",
             f"kind={kind}", f"{name_key}={name}"]
    for k, (attr, (to_file, _)) in keys.items():
        v = to_file(getattr(p, attr))
        lines.append(f"{k}={v:.10g}" if isinstance(v, float) else f"{k}={v}")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def import_settings(p: Params, path: str) -> list:
    """Read ring and/or ID keys from a settings file into p (in place). Returns the keys applied.
    Igor and Python files are interchangeable; unknown keys and comments are ignored."""
    allkeys = {k.lower(): (k, v) for k, v in {**RING_FILE_KEYS, **ID_FILE_KEYS}.items()}
    done = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = (s.strip() for s in line.split("=", 1))
            if key.lower() == "ring":
                p.ring = val
            elif key.lower() == "id_name":
                p.id_name = val
            elif key.lower() in allkeys:
                k, (attr, (_, from_file)) = allkeys[key.lower()]
                try:
                    setattr(p, attr, from_file(val))
                    done.append(k)
                except (ValueError, IndexError):
                    pass
    return done


# --------------------------------------------------------------------------
# Preset files and names from file names
# --------------------------------------------------------------------------
PRESET_DIR = Path(__file__).resolve().parents[1] / "presets"     # Python/presets


def names_from_filename(path: str) -> tuple:
    """Ring and ID names from a preset file name: the text up to the first '_' (or '.') is
    the ring, the text after it up to the next '_' or '.' is the ID; the rest is ignored.
    'MAX-IV_HYB16-5_DanMAX.json' -> ('MAX-IV', 'HYB16-5');  'SPS-II.json' -> ('SPS-II', '')."""
    base = os.path.basename(str(path))
    m = re.match(r"([^_.]*)(?:_([^_.]*))?", base)
    return (m.group(1) or "", m.group(2) or "") if m else ("", "")


def filename_from_names(ring: str, id_name: str, note: str = "") -> str:
    """Inverse of names_from_filename: 'ring_id[_note].json' ('_' and '.' inside names -> '-')."""
    clean = lambda t: re.sub(r"[_.\s/\\]+", "-", t.strip()).strip("-")
    parts = [clean(ring) or "ring"] + ([clean(id_name)] if id_name else []) + ([clean(note)] if note else [])
    return "_".join(parts) + ".json"


def preset_kind(path: str) -> str:
    """'ring', 'id' or 'full' (a full parameter set; also old files without a kind)."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d.get("kind", "full") if isinstance(d, dict) else "full"
    except (ValueError, OSError):
        return "full"


def read_partial(path: str) -> dict:
    """Parameters stored in a ring or ID preset file."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    return d.get("params", {})


def save_partial(path: str, kind: str, values: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"u4opt": 3, "kind": kind, "params": values}, fh, indent=2)


def list_presets(folder=PRESET_DIR) -> dict:
    """Preset files in the folder: rings/*.json, ids/*.json and full presets *.json (sorted)."""
    f = Path(folder)
    get = lambda d: sorted(d.glob("*.json"), key=lambda q: q.name.lower()) if d.is_dir() else []
    return {"ring": get(f / "rings"), "id": get(f / "ids"), "full": get(f)}


RING_FIELDS = ("E", "I", "emit_x", "coupling", "beta_x", "beta_y", "eta_x", "sigE", "bm_field")
ID_FIELDS = ("L", "mode", "n_har", "phase_err", "photon_model", "magnet", "a", "b", "c", "Br", "M", "h_ratio",
             "fill", "gl_min", "gl_max", "gap_min", "gap_max", "gap_pts", "lu_t", "K_t", "K_auto")


def partial_values(p: Params, kind: str) -> dict:
    """The ring (RING_FIELDS) or insertion-device (ID_FIELDS) part of the parameters."""
    fields = RING_FIELDS if kind == "ring" else ID_FIELDS
    return {k: getattr(p, k) for k in fields}


def save_partial_preset(p: Params, path: str, kind: str) -> None:
    """Save only the ring or only the ID part as a preset ({"kind": "ring"|"id"}).
    The name is taken from the file name when the preset is loaded."""
    save_partial(path, kind, partial_values(p, kind))


def write_default_presets(folder=PRESET_DIR, overwrite: bool = False) -> int:
    """Write the built-in presets as JSON files (rings/, ids/, and Ring_ID[_note].json).
    Existing files are kept unless overwrite=True. Returns the number of files written."""
    f = Path(folder)
    (f / "rings").mkdir(parents=True, exist_ok=True)
    (f / "ids").mkdir(parents=True, exist_ok=True)
    out = []
    for name, vals in RING_PRESETS.items():
        out.append((f / "rings" / filename_from_names(name, ""), "ring", dict(vals)))
    for name, vals in ID_PRESETS.items():
        p = apply_preset(Params(), vals)
        out.append((f / "ids" / filename_from_names(name.replace(" (helical)", ""), ""), "id",
                    {k: getattr(p, k) for k in ID_FIELDS if k in vals or k in ("magnet", "a", "b", "c")}))
    full = {"SPS-II U20 (HYB)": ("SPS-II", "HYB20", ""), "NanoTerasu U22 (PPM)": ("NanoTerasu", "PPM22", ""),
            "KEK PF U16 (PPM)": ("KEK-PF", "PPM16", ""), "SPring-8 U32 (PPM)": ("SPring-8", "PPM32", ""),
            "MAX IV DanMAX U16 (HYB)": ("MAX-IV", "HYB16", "DanMAX")}
    n = 0
    for path, kind, vals in out:
        if overwrite or not path.exists():
            save_partial(str(path), kind, vals)
            n += 1
    for key, (ring, idn, note) in full.items():
        path = f / filename_from_names(ring, idn, note)
        if overwrite or not path.exists():
            p = apply_preset(Params(), COMBINED_PRESETS[key])
            p.ring, p.id_name = ring, idn
            p.save(str(path))
            n += 1
    return n
