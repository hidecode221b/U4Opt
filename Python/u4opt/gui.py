"""
u4opt.gui -- PyQt5 front-end for U4Opt v3.

Layout
------
left : parameter tabs (Machine | Device & magnet | Ranges | Wiggler)
right: plot tabs (K-period map | Tuning curves | Gap map | Field-period (wiggler) |
       Phase error | Summary)
bottom: target device bar (period slider/box, K auto/manual, readouts)

Every change of a parameter recalculates the visible plot (debounced 250 ms).
"""
from __future__ import annotations

import os
import sys
import html

import numpy as np
from PyQt5.QtCore import Qt, QTimer, QDir, QUrl, QSettings, QRect, QSize, QPoint
from PyQt5.QtGui import QValidator, QDesktopServices, QFont, QGuiApplication, QPalette, QColor
from PyQt5.QtWidgets import (
    QAction, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QPushButton, QMainWindow, QMessageBox, QSlider, QSpinBox, QSplitter, QTabWidget,
    QTextBrowser, QVBoxLayout, QWidget, QGroupBox, QScrollArea, QSizePolicy, QInputDialog, QLayout,
)
import matplotlib
matplotlib.use("Qt5Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.colors import LogNorm

from . import __version__, model, physics as ph
from .params import (export_settings, import_settings, Params, EXP_MODELS, OTHER_MODELS, MAGNET_MODELS, RING_PRESETS, ID_PRESETS,
                     COMBINED_PRESETS, apply_preset, PRESET_DIR, names_from_filename, filename_from_names,
                     preset_kind, read_partial, save_partial_preset, list_presets, write_default_presets)

CMAPS = ["viridis", "turbo", "plasma", "inferno", "cividis", "jet", "RdYlBu_r", "Greys"]
COPYRIGHT = ("U4Opt v%s  (C) 2024-2026 Hideki NAKAJIMA, Synchrotron Light Research Institute, "
             "Nakhon Ratchasima, Thailand" % __version__)


# =============================================================================
# Small widgets
# =============================================================================
class SciSpinBox(QDoubleSpinBox):
    """Double spin box shown in scientific notation; arrows scale by 10 %."""

    def __init__(self, lo=1e-15, hi=1.0, parent=None):
        super().__init__(parent)
        self.setDecimals(20)
        self.setRange(lo, hi)
        self.setKeyboardTracking(False)

    def textFromValue(self, v):
        return f"{v:.3e}"

    def valueFromText(self, text):
        try:
            return float(text)
        except ValueError:
            return self.value()

    def validate(self, text, pos):
        try:
            float(text)
            return QValidator.Acceptable, text, pos
        except ValueError:
            return QValidator.Intermediate, text, pos

    def stepBy(self, steps):
        self.setValue(self.value() * (1.1 ** steps))


def dspin(lo, hi, step, dec=3):
    w = QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setDecimals(dec)
    w.setKeyboardTracking(False)
    return w


def ispin(lo, hi, step=1):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setKeyboardTracking(False)
    return w


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to a new line when the window is narrow,
    so control rows never force a minimum window width (small laptop screens, large fonts)."""

    def __init__(self, parent=None, hspace=8, vspace=4):
        super().__init__(parent)
        self._items, self._h, self._v = [], hspace, vspace
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def addStretch(self, *_):          # compatibility with QHBoxLayout code
        pass

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._layout(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _layout(self, rect, test):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line = r.x(), r.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x + hint.width() > r.right() + 1 and line > 0:
                x, y, line = r.x(), y + line + self._v, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._h
            line = max(line, hint.height())
        return y + line - rect.y() + m.bottom()


def labelled(label, widget):
    """Label and widget kept together on one line inside a FlowLayout."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(4)
    h.addWidget(QLabel(label))
    h.addWidget(widget)
    return w


def unit_label(label, unit):
    u = unit.replace("^2", "²")
    return f"{label} ({u})" if u else label


# =============================================================================
# Plot pages
# =============================================================================
class PlotPage(QWidget):
    """Base class: a figure + toolbar + a row of page controls."""

    title = ""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.fig = Figure(figsize=(7, 5), layout="constrained")
        self.canvas = FigureCanvas(self.fig)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.controls = FlowLayout()          # wraps on narrow windows
        lay = QVBoxLayout(self)
        lay.addLayout(self.controls)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas, 1)
        self.ax = self.fig.add_subplot(111)
        self.cbar = None
        self.last_data = {}
        self.dirty = True

    def add_combo(self, label, items, data=None):
        cb = QComboBox()
        for i, it in enumerate(items):
            cb.addItem(it, data[i] if data else it)
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(min(28, max(len(str(i)) for i in items)))
        self.controls.addWidget(labelled(label, cb) if label else cb)
        cb.currentIndexChanged.connect(self.win.redraw_current)
        return cb

    def add_check(self, label, checked=False):
        c = QCheckBox(label)
        c.setChecked(checked)
        c.stateChanged.connect(self.win.redraw_current)
        self.controls.addWidget(c)
        return c

    def add_spin(self, label, lo, hi, val):
        s = ispin(lo, hi)
        s.setValue(val)
        self.controls.addWidget(labelled(label, s))
        s.valueChanged.connect(self.win.redraw_current)
        return s

    def reset_axes(self):
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)
        self.cbar = None

    def map_plot(self, x, y, z, style, cmap, log, levels, rev, label):
        """Contour / filled contour / image of z[x_i, y_j]."""
        cm = cmap + ("_r" if rev and not cmap.endswith("_r") else "")
        Z = np.ma.masked_invalid(np.asarray(z, float).T)
        norm = None
        if log:
            pos = Z.compressed()
            pos = pos[pos > 0]
            if pos.size:
                norm = LogNorm(vmin=pos.min(), vmax=pos.max())
                Z = np.ma.masked_less_equal(Z, 0)
        if style == "Image":
            art = self.ax.pcolormesh(x, y, Z, cmap=cm, norm=norm, shading="nearest")
        elif style == "Filled":
            lev = (np.logspace(np.log10(norm.vmin), np.log10(norm.vmax), levels) if norm else levels)
            art = self.ax.contourf(x, y, Z, lev, cmap=cm, norm=norm)
        else:
            lev = (np.logspace(np.log10(norm.vmin), np.log10(norm.vmax), levels) if norm else levels)
            art = self.ax.contour(x, y, Z, lev, cmap=cm, norm=norm)
            fmt = (lambda v: f"{v:.1e}") if log or np.nanmax(np.abs(Z)) > 1e4 else (lambda v: f"{v:.3g}")
            self.ax.clabel(art, fmt=fmt, fontsize=8)
        self.cbar = self.fig.colorbar(art, ax=self.ax, label=label)
        # value read-out at cursor
        xs, ys, zz = np.asarray(x), np.asarray(y), np.asarray(z, float)

        def fmt_coord(px, py):
            i = int(np.abs(xs - px).argmin())
            j = int(np.abs(ys - py).argmin())
            return f"x={px:.3f}  y={py:.3f}  value={zz[i, j]:.4g}"
        self.ax.format_coord = fmt_coord
        return art

    def info_text(self, extra=""):
        p = self.win.p
        txt = (f"{p.E:g} GeV, {p.I*1e3:g} mA, L = {p.L:g} m, {p.mode}"
               f"{', ' + extra if extra else ''}")
        self.ax.set_title(txt, fontsize=9, loc="left")

    def update_page(self):
        raise NotImplementedError

    def export_columns(self):
        return self.last_data


# -----------------------------------------------------------------------------
class UndMapPage(PlotPage):
    title = "K–period map"

    def __init__(self, win):
        super().__init__(win)
        keys = list(model.UND_QUANTITIES)
        self.q = self.add_combo("Quantity:", [model.UND_QUANTITIES[k][0] for k in keys], keys)
        self.style = self.add_combo("Plot:", ["Contour", "Filled", "Image"])
        self.cmap = self.add_combo("Colours:", CMAPS)
        self.rev = self.add_check("Reverse")
        self.log = self.add_check("Log", False)
        self.lev = self.add_spin("Levels:", 3, 60, 15)
        self.gaps = self.add_check("Gap curves", True)
        self.econ = self.add_check("Energy lines", False)
        self.controls.addStretch(1)
        self.q.currentIndexChanged.connect(self._auto_log)

    def _auto_log(self):
        self.log.blockSignals(True)
        self.log.setChecked(model.UND_QUANTITIES[self.q.currentData()][2])
        self.log.blockSignals(False)

    def update_page(self):
        p = self.win.p
        d = model.und_map(p)
        key = self.q.currentData()
        lab, unit, _ = model.UND_QUANTITIES[key]
        self.reset_axes()
        self.map_plot(d["lu"], d["K"], d[key], self.style.currentText(), self.cmap.currentText(),
                      self.log.isChecked(), self.lev.value(), self.rev.isChecked(), unit_label(lab, unit))
        if self.econ.isChecked() and key != "eph":
            cs = self.ax.contour(d["lu"], d["K"], d["eph"].T, 10, colors="k", linewidths=0.6, alpha=0.6)
            self.ax.clabel(cs, fmt="%.3g keV", fontsize=7)
        if self.gaps.isChecked():
            g = model.gap_curves(p)
            for gap, Kc, Kx in zip(g["gaps"], g["K"], g["K_extrap"]):
                # outside the valid gap/period range: the model extrapolated, thin dashed
                self.ax.plot(g["lu"], np.where(np.isfinite(Kc), np.nan, Kx), "--", lw=0.8, color="tab:blue", alpha=0.6)
                self.ax.plot(g["lu"], Kc, lw=1.5, color="tab:blue")
                ok = np.isfinite(Kc) & (Kc >= p.K_min) & (Kc <= p.K_max)
                if ok.any():
                    i = np.where(ok)[0][-1]
                    self.ax.annotate(f"{gap:.3g} mm", (g["lu"][i], Kc[i]), fontsize=8, color="tab:blue",
                                     xytext=(2, 2), textcoords="offset points")
        Kt = model.target_K(p)
        ext = model.target_extrapolated(p)                 # hollow marker: extrapolated field model
        self.ax.plot([p.lu_t], [Kt], "o", ms=9, mfc="none" if ext else "hotpink", mec="hotpink" if ext else "k",
                     mew=2 if ext else 1, label="target")
        self.ax.set_xlim(p.lu_min, p.lu_max)
        self.ax.set_ylim(p.K_min, p.K_max)
        self.ax.set_xlabel("Period (mm)")
        self.ax.set_ylabel("K")
        self.ax.grid(alpha=0.3)
        self.info_text(f"harmonic {d['n']}")
        self.canvas.draw_idle()
        self.last_data = {"period_mm": d["lu"], "K": d["K"], key: d[key]}


# -----------------------------------------------------------------------------
TUNE_ITEMS = [
    ("flux", "Flux (central cone)", "eph"), ("flux_eff", "Flux with phase error", "eph"),
    ("afd", "On-axis AFD (filament)", "eph"), ("afd_eff", "On-axis AFD (with beam)", "eph"),
    ("brill", "Brilliance", "eph"), ("coh_flux", "Coherent flux", "eph"),
    ("cf", "Coherent fraction", "eph"), ("cf_x", "Coherent fraction x", "eph"),
    ("cf_y", "Coherent fraction y", "eph"),
    ("sr", "Photon natural size", "eph"), ("srp", "Photon natural divergence", "eph"),
    ("Sx", "Total size x", "eph"), ("Sy", "Total size y", "eph"),
    ("Fn", "F_n(K)", "K"), ("Qn", "Q_n(K)", "K"), ("GK", "G(K)", "K"), ("eph", "Photon energy vs K", "K"),
]
BM_MATCH = {"flux": "flux", "flux_eff": "flux", "afd": "afd", "afd_eff": "afd", "brill": "brill"}


class TuningPage(PlotPage):
    title = "Tuning curves"

    def __init__(self, win):
        super().__init__(win)
        self.q = self.add_combo("Quantity:", [t[1] for t in TUNE_ITEMS], [t[0] for t in TUNE_ITEMS])
        self.und = self.add_check("Undulator", True)
        self.bm = self.add_check("BM", False)
        self.mpw = self.add_check("MPW", False)
        self.logx = self.add_check("Log x", True)
        self.logy = self.add_check("Log y", True)
        # overlay: Lock takes a snapshot of the curves shown now; it stays on the plot until
        # Undo / Clear, while parameters, presets and the quantity change freely
        for text, tip, fn in (("Lock", "Keep the curves shown now as a reference set (#1, #2, …)", self.lock),
                              ("Undo lock", "Remove the last locked set", self.undo_lock),
                              ("Clear", "Remove all locked sets", self.clear_locks)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.controls.addWidget(b)
            setattr(self, "btn_" + text.split()[0].lower(), b)
        self.lock_info = QLabel("")
        self.controls.addWidget(self.lock_info)
        self.controls.addStretch(1)
        # the Undulator / BM / MPW selection is part of the parameters (saved in presets)
        for box, attr in ((self.und, "tune_und"), (self.bm, "tune_bm"), (self.mpw, "tune_mpw")):
            box.stateChanged.connect(lambda st, a=attr: setattr(self.win.p, a, bool(st)))
        self.edges = []      # (name, keV) loaded from an edges file
        self.locks = []      # locked sets: dict(p=Params snapshot, und, bm, mpw, name)
        self.btn_undo.setEnabled(False)
        self.btn_clear.setEnabled(False)
        self._hover_lines, self._hot, self._annot = [], None, None
        self.canvas.mpl_connect("motion_notify_event", self._hover)

    def sync_from_params(self, p):
        """Show the display selection stored in the parameters (e.g. after loading a preset)."""
        for box, attr in ((self.und, "tune_und"), (self.bm, "tune_bm"), (self.mpw, "tune_mpw")):
            box.blockSignals(True)
            box.setChecked(bool(getattr(p, attr)))
            box.blockSignals(False)

    # ---------------------------------------------------------------- locked sets
    LOCK_FIELDS = [("lu_t", "λu", "mm"), ("L", "L", "m"), ("gap_min", "gap", "mm"), ("K_t", "K", ""),
                   ("E", "E", "GeV"), ("I", "I", "A"), ("emit_x", "εx", "m·rad"), ("coupling", "κ", ""),
                   ("magnet", "", ""), ("mode", "", ""), ("phase_err", "σφ", "°"), ("n_har", "n≤", ""),
                   ("photon_model", "", "")]

    def lock(self):
        p = Params.from_dict(self.win.p.to_dict())
        p.K_t, p.K_auto = model.target_K(self.win.p), False      # freeze the K actually used
        p.ring, p.id_name = self.win.p.ring, self.win.p.id_name
        self.locks.append(dict(p=p, und=self.und.isChecked(), bm=self.bm.isChecked(), mpw=self.mpw.isChecked(),
                               name=" ".join(x for x in (p.ring, p.id_name) if x) or "set"))
        self._lock_changed()

    def undo_lock(self):
        if self.locks:
            self.locks.pop()
            self._lock_changed()

    def clear_locks(self):
        self.locks = []
        self._lock_changed()

    def _lock_changed(self):
        n = len(self.locks)
        self.lock_info.setText(f"{n} locked" if n else "")
        self.btn_undo.setEnabled(n > 0)
        self.btn_clear.setEnabled(n > 0)
        self.dirty = True
        self.win.redraw_current()

    def _diff_text(self, p, others):
        """Short text of the parameters in which p differs from the other sets (≤ 2 items)."""
        out = []
        for f, lab, unit in self.LOCK_FIELDS:
            v = getattr(p, f, None)
            if any(getattr(o, f, None) != v for o in others):
                if isinstance(v, float):
                    v = f"{v:.3g}" if f != "K_t" else f"{v:.3f}"
                out.append(f"{lab}={v}{(' ' + unit) if unit else ''}" if lab else str(v))
            if len(out) == 2:
                break
        return ", ".join(out)

    @staticmethod
    def _curves(p, und, bm, mpw, key, xkind):
        """Curves of one parameter set: list of dict(kind, x, y, detail, n)."""
        t = model.tuning(p)
        out = []
        if und:
            for n, q in t["curves"].items():
                x = q["eph"] if xkind == "eph" else t["K"]
                y = t["GK"] if key == "GK" else q[key]
                out.append(dict(kind="und", n=n, x=x, y=y, detail=f"undulator n = {n}" if key != "GK" else "G(K)"))
                if key == "GK":
                    break
        if (bm or mpw) and key in BM_MATCH:
            b = model.bm_spectra(p, t["K_t"])
            k = BM_MATCH[key]
            per = " (per mrad)" if k == "flux" else ""
            if bm:
                out.append(dict(kind="bm", n=0, x=b["eph"], y=b["bm_" + k], detail=f"BM {b['B_bm']:.2f} T" + per))
            if mpw:
                out.append(dict(kind="mpw", n=0, x=b["eph"], y=b["w_" + k],
                                detail=f"MPW {b['B_w']:.2f} T, N={b['N_w']:.0f}" + per))
        return t, out

    def update_page(self):
        p = self.win.p
        key = self.q.currentData()
        xkind = dict((t[0], t[2]) for t in TUNE_ITEMS)[key]
        p.tune_und, p.tune_bm, p.tune_mpw = self.und.isChecked(), self.bm.isChecked(), self.mpw.isChecked()
        name = " ".join(x for x in (p.ring, p.id_name) if x) or "current"
        t, cur = self._curves(p, self.und.isChecked(), self.bm.isChecked(), self.mpw.isChecked(), key, xkind)
        self.reset_axes()
        ax = self.ax
        cols, shown = {}, []
        self._hover_lines = []                       # (Line2D, name) for the cursor read-out
        # locked sets (recomputed for the quantity shown): own colour AND marker per set;
        # undulator solid, BM dashed, MPW dotted. The label says what differs between the sets.
        style = {"und": "-", "bm": "--", "mpw": ":"}
        set_cols = ["#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf"]
        set_mrk = ["o", "s", "^", "D", "v", "P", "X", "*"]
        allp = [L["p"] for L in self.locks] + [p]
        for i, L in enumerate(self.locks):
            diff = self._diff_text(L["p"], [q for q in allp if q is not L["p"]])
            tag = f"#{i + 1} {L['name']}" + (f" [{diff}]" if diff else "")
            _, cs = self._curves(L["p"], L["und"], L["bm"], L["mpw"], key, xkind)
            seen = set()
            for c in cs:
                lab = None
                if c["kind"] not in seen:
                    seen.add(c["kind"])
                    lab = f"{tag}: " + ("undulator" if c["kind"] == "und" else c["detail"])
                ln, = ax.plot(c["x"], c["y"], style[c["kind"]], lw=1.4, alpha=0.9, color=set_cols[i % len(set_cols)],
                              marker=set_mrk[i % len(set_mrk)], markevery=0.08, ms=5, mfc="none", label=lab)
                self._hover_lines.append((ln, f"{tag}: {c['detail']}"))
                cols[f"lock{i + 1}_{c['kind']}{c['n'] or ''}_x"] = c["x"]
                cols[f"lock{i + 1}_{c['kind']}{c['n'] or ''}_{key}"] = c["y"]
                shown.append((c["x"], c["y"]))
        ctag = "current " + name
        if self.locks:
            diff = self._diff_text(p, [L["p"] for L in self.locks])
            ctag += f" [{diff}]" if diff else ""
        for c in cur:
            if c["kind"] == "und":
                ln, = ax.plot(c["x"], c["y"], lw=2, label=f"n = {c['n']}" if key != "GK" else "G(K)")
                if key != "GK":                      # dot at the target K (end of the curve)
                    ax.plot(c["x"][-1:], c["y"][-1:], "o", ms=5, color=ln.get_color())
                    ax.annotate(str(c["n"]), (c["x"][-1], c["y"][-1]), fontsize=8, color=ln.get_color())
                cols[f"x_n{c['n']}"] = c["x"]
                cols[f"{key}_n{c['n']}"] = c["y"]
            else:
                ln, = ax.plot(c["x"], c["y"], "k--" if c["kind"] == "bm" else "k:", lw=1.8 if c["kind"] == "bm" else 2.2,
                              label=f"{ctag}: {c['detail']}")
                cols["eph_bm"] = c["x"]
                cols[("bm_" if c["kind"] == "bm" else "mpw_") + BM_MATCH[key]] = c["y"]
            self._hover_lines.append((ln, f"{ctag}: {c['detail']}"))
            shown.append((c["x"], c["y"]))
        if not shown:
            ax.text(0.5, 0.5, "No curves selected: tick Undulator, BM or MPW"
                    + ("" if key in BM_MATCH else "\n(BM / MPW only for flux, AFD and brilliance)"),
                    transform=ax.transAxes, ha="center", va="center", color="0.4")
        lab, unit = (model.UND_QUANTITIES[key][:2] if key in model.UND_QUANTITIES else ("G(K)", ""))
        ax.set_ylabel(unit_label(lab, unit))
        ax.set_xlabel("Photon energy (keV)" if xkind == "eph" else "K")
        if self.logx.isChecked() and xkind == "eph":
            ax.set_xscale("log")
        if self.logy.isChecked() and key in ("flux", "flux_eff", "afd", "afd_eff", "brill", "coh_flux") and shown:
            ax.set_yscale("log")
            tops = []
            for x, y in shown:                      # y range from all curves shown, in the energy window
                y = np.asarray(y, float)
                m = np.isfinite(y) & (y > 0)
                if xkind == "eph":
                    m &= (np.asarray(x) >= p.eph_min) & (np.asarray(x) <= p.eph_max)
                if m.any():
                    tops.append(y[m].max())
            if tops:
                ytop = max(tops)
                ax.set_ylim(ytop * 1e-4, ytop * 3)
        if xkind == "eph":
            ax.set_xlim(p.eph_min, p.eph_max)
            for ename, e in self.edges:
                if p.eph_min <= e <= p.eph_max:
                    ax.axvline(e, color="0.75", lw=0.6)
                    ax.annotate(ename, (e, 1.0), xycoords=("data", "axes fraction"), rotation=90,
                                fontsize=7, color="0.4", va="top", ha="right")
        ax.grid(which="both", alpha=0.25)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(fontsize=8, loc="best")
        low = "  (K_t below K start: tuned from 0.1·K_t)" if p.K_tune_min >= t["K_t"] else ""
        self.info_text(f"{name}, period {p.lu_t:g} mm, K {t['K'][0]:.3g}–{t['K_t']:.3g}{low}")
        self.canvas.draw_idle()
        self.last_data = cols

    def _nearest_line(self, event, tol_px=10.0):
        """(Line2D, name, x, y) of the curve nearest the cursor within tol_px pixels, else None.
        Distances are measured on screen, so they work with log axes."""
        best = None
        for ln, nm in self._hover_lines:
            xy = np.column_stack([np.asarray(ln.get_xdata(), float), np.asarray(ln.get_ydata(), float)])
            ok = np.all(np.isfinite(xy), axis=1)
            if self.ax.get_yscale() == "log":
                ok &= xy[:, 1] > 0
            if self.ax.get_xscale() == "log":
                ok &= xy[:, 0] > 0
            if ok.sum() < 2:
                continue
            xy = xy[ok]
            P = self.ax.transData.transform(xy)
            a, b = P[:-1], P[1:]
            d = b - a
            L2 = np.maximum((d ** 2).sum(1), 1e-12)
            q = np.array([event.x, event.y])
            tt = np.clip(((q - a) * d).sum(1) / L2, 0, 1)
            proj = a + tt[:, None] * d
            dist = np.hypot(*(proj - q).T)
            j = int(np.argmin(dist))
            if dist[j] <= tol_px and (best is None or dist[j] < best[0]):
                X, Y = self.ax.transData.inverted().transform(proj[j])
                best = (dist[j], ln, nm, X, Y)
        return None if best is None else best[1:]

    def _hover(self, event):
        """Highlight the curve under the cursor and label it with its name and value."""
        if self.toolbar.mode or not self._hover_lines:
            return
        hit = self._nearest_line(event) if event.inaxes is self.ax else None
        changed = False
        if self._hot is not None and (hit is None or hit[0] is not self._hot[0]):
            self._hot[0].set_linewidth(self._hot[1])                 # restore the previous curve
            self._hot, changed = None, True
        if self._annot is None or self._annot.axes is not self.ax:   # axes are rebuilt on redraw
            self._annot = self.ax.annotate("", (0, 0), xytext=(12, 12), textcoords="offset points", fontsize=8,
                                           bbox=dict(boxstyle="round", fc="#ffffe8", ec="0.4", alpha=0.95),
                                           arrowprops=dict(arrowstyle="->", color="0.3"), zorder=10)
            self._annot.set_visible(False)
        if hit is None:
            if self._annot.get_visible():
                self._annot.set_visible(False)
                changed = True
            self.win.statusBar().clearMessage() if changed else None
        else:
            ln, nm, X, Y = hit
            if self._hot is None:
                self._hot = (ln, ln.get_linewidth())
                ln.set_linewidth(self._hot[1] * 2.2)
            self._annot.xy = (X, Y)
            self._annot.set_text(f"{nm}\nx = {X:.5g}, y = {Y:.4g}")
            # keep the box inside the plot: flip it to the left/below near the right/top edges
            fx, fy = self.ax.transAxes.inverted().transform((event.x, event.y))
            self._annot.set_position((-12 if fx > 0.6 else 12, -12 if fy > 0.7 else 12))
            self._annot.set_ha("right" if fx > 0.6 else "left")
            self._annot.set_va("top" if fy > 0.7 else "bottom")
            self._annot.set_visible(True)
            self.win.statusBar().showMessage(f"{nm}:  x = {X:.5g},  y = {Y:.4g}")
            changed = True
        if changed:
            self.canvas.draw_idle()

    def load_edges(self, path):
        """Text/CSV with lines 'name, energy_keV' (extra columns ignored)."""
        edges = []
        for line in open(path, encoding="utf-8", errors="ignore"):
            parts = [s for s in line.replace("\t", ",").replace(";", ",").split(",") if s.strip()]
            if len(parts) < 2:
                continue
            try:
                edges.append((parts[0].strip(), float(parts[1])))
            except ValueError:
                continue
        self.edges = edges
        return len(edges)


# -----------------------------------------------------------------------------
class GapPage(PlotPage):
    title = "Gap map"

    def __init__(self, win):
        super().__init__(win)
        self.q = self.add_combo("Quantity:", ["K", "Peak field (T)", "Gap / period"], ["K", "B", "gl"])
        self.style = self.add_combo("Plot:", ["Contour", "Filled", "Image"])
        self.cmap = self.add_combo("Colours:", CMAPS)
        self.lev = self.add_spin("Levels:", 3, 60, 21)
        self.controls.addStretch(1)

    def update_page(self):
        p = self.win.p
        d = model.gap_map(p)
        key = self.q.currentData()
        self.reset_axes()
        self.map_plot(d["lu"], d["gap"], d[key], self.style.currentText(), self.cmap.currentText(),
                      False, self.lev.value(), False, self.q.currentText())
        self.ax.plot([p.lu_t], [p.gap_min], "o", ms=9, mfc="hotpink", mec="k")
        self.ax.set_xlabel("Period (mm)")
        self.ax.set_ylabel("Gap (mm)")
        self.ax.grid(alpha=0.3)
        self.ax.set_title(f"{EXP_MODELS.get(p.magnet, (OTHER_MODELS.get(p.magnet, p.magnet),))[0]}",
                          fontsize=9, loc="left")
        self.canvas.draw_idle()
        self.last_data = {"period_mm": d["lu"], "gap_mm": d["gap"], key: d[key]}


# -----------------------------------------------------------------------------
class WigglerPage(PlotPage):
    title = "Field–period (wiggler)"

    def __init__(self, win):
        super().__init__(win)
        keys = list(model.WIG_QUANTITIES)
        self.q = self.add_combo("Quantity:", [model.WIG_QUANTITIES[k][0] for k in keys], keys)
        xk = ["none"] + list(model.WIG_EXTRA)
        self.extra = self.add_combo("Extra contours:", ["none"] + [model.WIG_EXTRA[k][0] for k in model.WIG_EXTRA], xk)
        self.img = self.add_check("Image", False)
        self.gaps = self.add_check("Gap curves", True)
        self.cmap = self.add_combo("Colours:", CMAPS)
        self.rev = self.add_check("Reverse")
        self.lev = self.add_spin("Levels:", 3, 60, 12)
        self.controls.addStretch(1)
        self._cache = (None, None)

    def _data(self, p):
        """wiggler_map is slow (~2 s): reuse it when only the style or the target changed."""
        key = repr({k: v for k, v in p.to_dict().items() if k not in ("lu_t", "K_t", "K_auto")})
        if self._cache[0] != key:
            self._cache = (key, model.wiggler_map(p))
        return self._cache[1]

    def update_page(self):
        p = self.win.p
        d = self._data(p)
        key = self.q.currentData()
        lab, unit, lg = model.WIG_QUANTITIES[key]
        self.reset_axes()
        self.map_plot(d["lu"], d["Bax"], d[key], "Image" if self.img.isChecked() else "Contour",
                      self.cmap.currentText(), lg, self.lev.value(), self.rev.isChecked(), unit_label(lab, unit))
        z = d[key]
        pos = z[np.isfinite(z) & (z > 0)]
        if self.img.isChecked() and pos.size and pos.max() > pos.min():
            cs = self.ax.contour(d["lu"], d["Bax"], np.ma.masked_invalid(z.T),
                                 np.logspace(np.log10(pos.min()), np.log10(pos.max()), 8),
                                 colors="w", linewidths=0.7)
            self.ax.clabel(cs, fmt=lambda v: f"{v:.1e}", fontsize=7)
        ex = self.extra.currentData()
        if ex != "none":
            cs = self.ax.contour(d["lu"], d["Bax"], d[ex].T, 8, colors="0.85" if self.img.isChecked() else "0.4",
                                 linewidths=0.9, linestyles="--")
            self.ax.clabel(cs, fmt="%.3g", fontsize=7)
        if self.gaps.isChecked():
            for gap, Bc in zip(d["gaps"], d["gap_B"]):
                self.ax.plot(d["gap_lu"], Bc, color="k", lw=1.3)
                ok = np.isfinite(Bc) & (Bc >= p.B_min) & (Bc <= p.B_max)
                if ok.any():
                    i = np.where(ok)[0][-1]
                    self.ax.annotate(f"{gap:.3g} mm", (d["gap_lu"][i], Bc[i]), fontsize=8,
                                     xytext=(2, 2), textcoords="offset points")
        Bt = float(ph.B_from_K(model.target_K(p), p.lu_t))          # target device marker
        self.ax.plot([p.lu_t], [Bt], "o", ms=9, mfc="hotpink", mec="k")
        self.ax.set_xlim(p.lu_min, p.lu_max)
        self.ax.set_ylim(p.B_min, p.B_max)
        self.ax.set_xlabel("Period (mm)")
        self.ax.set_ylabel("Peak field (T)")
        lim = (f"P ≤ {p.p_max:g} kW" if key.endswith("pmax") else f"L = {p.L:g} m")
        self.info_text(f"{p.eph_w:g} keV, {lim}")
        self.canvas.draw_idle()
        self.last_data = {"period_mm": d["lu"], "field_T": d["Bax"], key: d[key]}


# -----------------------------------------------------------------------------
class PhasePage(PlotPage):
    title = "Phase error"

    def update_page(self):
        d = model.phase_error_map()
        self.reset_axes()
        self.map_plot(d["n"], d["err"], d["I"], "Contour", "viridis", False, 11, False, "I / I0")
        self.ax.axhline(self.win.p.phase_err, color="hotpink", lw=1.5)
        self.ax.set_xlabel("Harmonic number")
        self.ax.set_ylabel("RMS phase error (deg)")
        self.ax.set_xticks(d["n"])
        self.ax.set_title("I/I0 = exp(-(n σφ)²)", fontsize=9, loc="left")
        self.canvas.draw_idle()
        self.last_data = {"n": d["n"], "err_deg": d["err"], "I_I0": d["I"]}


# -----------------------------------------------------------------------------
class SummaryPage(QWidget):
    title = "Summary"

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.view = QTextBrowser()
        lay = QVBoxLayout(self)
        lay.addWidget(self.view)
        self.dirty = True
        self.last_data = {}

    def update_page(self):
        p = self.win.p
        head, rows = model.summary(p)
        sex, sexp = ph.electron_size_div(p.emit_x, p.beta_x, p.eta_x, p.sigE)
        sey, seyp = ph.electron_size_div(p.emit_y, p.beta_y)
        h = [f"<h3>Target device: period {head['lu_t']:g} mm, K = {head['K_t']:.4f}</h3>",
             "<table cellpadding=3>",
             f"<tr><td>Peak field</td><td>{head['B']:.4f} T</td><td>Gap</td><td>{head['gap']:.3f} mm</td></tr>",
             f"<tr><td>Periods N</td><td>{head['N']:.0f}</td><td>Critical energy</td><td>{head['ec']:.3f} keV</td></tr>",
             f"<tr><td>Total power</td><td>{head['ptot']:.3f} kW</td><td>On-axis power density</td>"
             f"<td>{head['pd']:.3f} kW/mrad²</td></tr>",
             f"<tr><td>Electron σx, σx'</td><td>{sex*1e6:.2f} µm, {sexp*1e6:.3f} µrad</td>"
             f"<td>σy, σy'</td><td>{sey*1e6:.3f} µm, {seyp*1e6:.3f} µrad</td></tr></table>",
             "<h3>Per harmonic</h3><table border=1 cellspacing=0 cellpadding=3><tr>"]
        cols = [("n", "n", "{:.0f}"), ("eph", "E (keV)", "{:.4f}"), ("Fn", "F_n", "{:.4f}"),
                ("flux", "Flux", "{:.3e}"), ("flux_eff", "Flux φ-err", "{:.3e}"), ("afd", "AFD", "{:.3e}"),
                ("brill", "Brilliance", "{:.3e}"), ("cf", "CF", "{:.4f}"), ("coh_flux", "Coh. flux", "{:.3e}"),
                ("sr", "σr (µm)", "{:.3f}"), ("srp", "σr' (µrad)", "{:.3f}"), ("Sx", "Σx (µm)", "{:.2f}"),
                ("Sy", "Σy (µm)", "{:.3f}")]
        h += [f"<th>{html.escape(c[1])}</th>" for c in cols] + ["</tr>"]
        for r in rows:
            h.append("<tr>" + "".join(f"<td align=right>{c[2].format(r[c[0]])}</td>" for c in cols) + "</tr>")
        h.append("</table><p>Units: flux ph/s/0.1%bw; AFD ph/s/mrad²/0.1%bw; "
                 "brilliance ph/s/mm²/mrad²/0.1%bw.</p>")
        self.view.setHtml("\n".join(h))
        self.last_data = {k: np.array([r[k] for r in rows]) for k, _, _ in cols}


# =============================================================================
# Main window
# =============================================================================
class MainWindow(QMainWindow):
    def __init__(self, params: Params | None = None, size=None):
        super().__init__()
        self._size_arg = size                            # (w, h) from the command line, or None
        self.p = params or Params()
        self.widgets = {}
        self.file_dir = QDir.homePath()
        self.setWindowTitle(f"U4Opt v{__version__} — undulator & wiggler optimisation")
        self.settings = QSettings("SLRI", "U4Opt")   # registry / plist / ini, per user and OS
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.recalc)
        self._building = True

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_params())
        self.tabs = QTabWidget()
        self.pages = [UndMapPage(self), TuningPage(self), GapPage(self), WigglerPage(self),
                      PhasePage(self), SummaryPage(self)]
        for pg in self.pages:
            self.tabs.addTab(pg, pg.title)
        self.tabs.currentChanged.connect(self.redraw_current)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.tabs, 1)
        rl.addWidget(self._build_target_bar())
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        self.split = split
        self.setCentralWidget(split)
        self._build_menu()
        self._restore_window()
        self.statusBar().showMessage(COPYRIGHT)
        self._building = False
        self.load_params_into_widgets()
        self.recalc()

    # ------------------------------------------------------------------ params
    SPEC = {
        "Machine": [
            ("E", "Beam energy (GeV)", lambda: dspin(0.1, 20, 0.1, 3)),
            ("I", "Beam current (A)", lambda: dspin(0.001, 10, 0.05, 3)),
            ("emit_x", "Emittance εx (m·rad)", "sci"),
            ("coupling", "Coupling εy/εx", lambda: dspin(1e-5, 1, 0.001, 5)),
            ("beta_x", "βx at source (m)", lambda: dspin(0.01, 1000, 0.1, 3)),
            ("beta_y", "βy at source (m)", lambda: dspin(0.01, 1000, 0.1, 3)),
            ("eta_x", "Dispersion ηx (m)", lambda: dspin(-10, 10, 0.01, 4)),
            ("sigE", "Energy spread σE", lambda: dspin(0, 0.1, 1e-4, 6)),
            ("bm_field", "BM field (T), 0 = auto", lambda: dspin(0, 20, 0.05, 3)),
        ],
        "Device": [
            ("L", "Device length (m)", lambda: dspin(0.01, 100, 0.1, 3)),
            ("mode", "Polarisation", ["planar", "helical"]),
            ("n_har", "Harmonic (odd)", lambda: ispin(1, 1001, 2)),
            ("phase_err", "RMS phase error (deg)", lambda: dspin(0, 30, 0.5, 2)),
            ("photon_model", "Photon beam model", ["kim", "tanaka"]),
            ("magnet", "Magnet model", MAGNET_MODELS),
            ("a", "a (T)", lambda: dspin(-50, 50, 0.01, 4)),
            ("b", "b", lambda: dspin(-50, 50, 0.01, 4)),
            ("c", "c", lambda: dspin(-50, 50, 0.01, 4)),
            ("Br", "Br (T)", lambda: dspin(0, 5, 0.01, 3)),
            ("M", "Blocks per period M", lambda: ispin(1, 16)),
            ("h_ratio", "Height / period", lambda: dspin(0.01, 10, 0.05, 3)),
            ("fill", "Filling factor ε", lambda: dspin(0.01, 1, 0.01, 4)),
            ("gl_min", "Valid gap/λu from", lambda: dspin(0, 10, 0.01, 3)),
            ("gl_max", "Valid gap/λu to", lambda: dspin(0, 10, 0.05, 3)),
        ],
        "Ranges": [
            ("lu_min", "Period from (mm)", lambda: dspin(0.1, 1000, 1, 2)),
            ("lu_max", "Period to (mm)", lambda: dspin(0.1, 1000, 1, 2)),
            ("lu_pts", "Period points", lambda: ispin(2, 2001, 10)),
            ("K_min", "K from", lambda: dspin(0.001, 100, 0.1, 3)),
            ("K_max", "K to", lambda: dspin(0.001, 100, 0.1, 3)),
            ("K_pts", "K points", lambda: ispin(2, 2001, 10)),
            ("gap_min", "Gap from (mm) = min gap", lambda: dspin(0.01, 500, 0.1, 3)),
            ("gap_max", "Gap to (mm)", lambda: dspin(0.01, 500, 0.1, 3)),
            ("gap_pts", "Gap curves", lambda: ispin(1, 50)),
            ("K_tune_min", "Tuning K from", lambda: dspin(0.001, 10, 0.05, 3)),
            ("tune_pts", "Tuning points", lambda: ispin(5, 5001, 50)),
            ("eph_min", "Photon energy from (keV)", lambda: dspin(0.001, 1000, 0.1, 3)),
            ("eph_max", "Photon energy to (keV)", lambda: dspin(0.001, 1000, 1, 3)),
        ],
        "Wiggler": [
            ("eph_w", "Photon energy (keV)", lambda: dspin(0.001, 1000, 1, 3)),
            ("p_max", "Max power (kW)", lambda: dspin(0.01, 1000, 1, 3)),
            ("w_length_mode", "Extra contours use", ["power", "fixed"]),
            ("B_min", "Field from (T)", lambda: dspin(0.01, 20, 0.1, 3)),
            ("B_max", "Field to (T)", lambda: dspin(0.01, 20, 0.1, 3)),
            ("B_pts", "Field points", lambda: ispin(2, 1001, 10)),
        ],
    }

    def _build_params(self):
        tabs = QTabWidget()
        for name, spec in self.SPEC.items():
            w = QWidget()
            form = QFormLayout(w)
            if name == "Machine":
                self.ring_combo = QComboBox()
                self.ring_combo.activated.connect(self._ring_preset)
                form.addRow("Ring preset", self.ring_combo)
            if name == "Device":
                self.id_combo = QComboBox()
                self.id_combo.activated.connect(self._id_preset)
                form.addRow("ID preset", self.id_combo)
            for attr, label, kind in spec:
                if kind == "sci":
                    wd = SciSpinBox()
                    wd.valueChanged.connect(lambda v, a=attr: self._changed(a, v))
                elif isinstance(kind, list):
                    wd = QComboBox()
                    wd.addItems(kind)
                    wd.currentTextChanged.connect(lambda v, a=attr: self._changed(a, v))
                else:
                    wd = kind()
                    wd.valueChanged.connect(lambda v, a=attr: self._changed(a, v))
                self.widgets[attr] = wd
                form.addRow(label, wd)
            if name == "Machine":
                self.beam_info = QLabel()
                self.beam_info.setWordWrap(True)
                form.addRow(self.beam_info)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(w)
            tabs.addTab(sc, name)
        tabs.setMinimumWidth(330)
        return tabs

    def _build_target_bar(self):
        box = QGroupBox("Target device")
        lay = FlowLayout(box)
        self.lu_t = dspin(0.1, 1000, 0.1, 2)
        self.lu_slider = QSlider(Qt.Horizontal)
        self.lu_slider.setMinimumWidth(180)
        self.lu_slider.setFixedWidth(240)
        self.K_auto = QCheckBox("K from field at min gap")
        self.K_t = dspin(0.001, 100, 0.05, 4)
        self.readout = QLabel()
        lay.addWidget(labelled("Period (mm):", self.lu_t))
        lay.addWidget(self.lu_slider)
        lay.addWidget(self.K_auto)
        lay.addWidget(labelled("K:", self.K_t))
        lay.addWidget(self.readout)
        self.lu_t.valueChanged.connect(self._lu_t_changed)
        self.lu_slider.valueChanged.connect(self._slider_changed)
        self.K_auto.stateChanged.connect(lambda s: self._changed("K_auto", bool(s)))
        self.K_t.valueChanged.connect(lambda v: self._changed("K_t", v))
        return box

    def _build_menu(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        for text, fn, key in [("Open preset…", self.open_preset, "Ctrl+O"),
                              ("Save preset…", self.save_preset, "Ctrl+S"),
                              ("Save ring preset only…", lambda: self.save_partial_preset("ring"), None),
                              ("Save ID preset only…", lambda: self.save_partial_preset("id"), None),
                              ("Import ring / ID settings (Igor .txt)…", self.import_settings, None),
                              ("Export ring settings (Igor .txt)…", lambda: self.export_settings("ring"), None),
                              ("Export ID settings (Igor .txt)…", lambda: self.export_settings("id"), None),
                              ("Export plot data (CSV)…", self.export_csv, "Ctrl+E"),
                              ("Save figure…", self.save_figure, None),
                              ("Load absorption edges…", self.load_edges, None),
                              ("Quit", self.close, "Ctrl+Q")]:
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(fn)
            f.addAction(a)
        self.preset_menu = mb.addMenu("&Presets")
        self._rebuild_presets()
        v = mb.addMenu("&View")
        ws = v.addMenu("Window size")
        for label, wh in [("Fit to screen (85 %)", None), ("1280 × 800", (1280, 800)), ("1440 × 900", (1440, 900)),
                          ("1600 × 1000", (1600, 1000)), ("1920 × 1080", (1920, 1080))]:
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, s=wh: self.set_window_size(*(s or self._fit_size())))
            ws.addAction(a)
        a = QAction("Custom…", self)
        a.triggered.connect(self._custom_size)
        ws.addAction(a)
        a = QAction("Maximise / restore", self)
        a.setShortcut("F11")
        a.triggered.connect(lambda: self.showNormal() if self.isMaximized() else self.showMaximized())
        v.addAction(a)
        fm = v.addMenu("Font size")
        for label, pt in [("System default", 0), ("Small (9 pt)", 9), ("Normal (10 pt)", 10),
                          ("Large (12 pt)", 12), ("Extra large (14 pt)", 14)]:
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, x=pt: self.set_font_size(x))
            fm.addAction(a)
        tm = v.addMenu("Theme")
        for label, mode in [("Follow system", "auto"), ("Light", "light"), ("Dark", "dark")]:
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, m=mode: self.set_theme(m))
            tm.addAction(a)
        a = QAction("Reset window layout", self)
        a.triggered.connect(self.reset_layout)
        v.addAction(a)
        h = mb.addMenu("&Help")
        a = QAction("About U4Opt", self)
        a.triggered.connect(lambda: QMessageBox.about(self, "About U4Opt", COPYRIGHT +
                            "\n\nAnalytic undulator, wiggler and bending-magnet radiation.\n"
                            "Formulae: Kim (1989), X-ray Data Booklet, Tanaka & Kitamura (2009),\n"
                            "Huang et al. (2017), Elleaume et al. (2000), Halbach (1981)."))
        h.addAction(a)

    def set_theme(self, mode):
        used = apply_theme(QApplication.instance(), mode)
        QSettings("SLRI", "U4Opt").setValue("theme", mode)
        self.statusBar().showMessage(f"Theme: {mode} ({used})", 5000)

    # ------------------------------------------------------------------ window size
    def _screen_rect(self) -> QRect:
        scr = self.screen() if hasattr(self, "screen") and self.screen() else QGuiApplication.primaryScreen()
        return scr.availableGeometry()

    def _fit_size(self):
        """85 % of the available screen, at least 1000 x 650 and at most 1700 x 1050."""
        r = self._screen_rect()
        return (max(1000, min(1700, int(r.width() * 0.85))), max(650, min(1050, int(r.height() * 0.85))))

    def set_window_size(self, w, h, centre=True):
        """Resize, clamped to the available screen of this OS (taskbar / menu bar excluded)."""
        if self.isMaximized():
            self.showNormal()
        r = self._screen_rect()
        w, h = min(int(w), r.width()), min(int(h), r.height())
        self.resize(w, h)
        if centre:
            self.move(r.x() + (r.width() - self.frameGeometry().width()) // 2,
                      r.y() + (r.height() - self.frameGeometry().height()) // 2)
        self.split.setSizes([max(330, int(w * 0.24)), w - max(330, int(w * 0.24))])
        self.statusBar().showMessage(f"Window {w} × {h} (screen {r.width()} × {r.height()})", 5000)

    def _custom_size(self):
        txt, ok = QInputDialog.getText(self, "Window size", "Width × height in pixels (e.g. 1440x900):",
                                       text=f"{self.width()}x{self.height()}")
        if ok:
            try:
                w, h = (int(t) for t in txt.lower().replace("×", "x").replace(" ", "").split("x"))
                self.set_window_size(w, h)
            except ValueError:
                self.statusBar().showMessage("Size not understood; use e.g. 1440x900", 5000)

    def set_font_size(self, pt):
        """Interface font size (0 = system default); plots follow. Saved for the next start."""
        app = QApplication.instance()
        f = QFont(self._system_font)
        if pt:
            f.setPointSizeF(pt)
        app.setFont(f)
        matplotlib.rcParams["font.size"] = (pt or 10) * 0.9
        self.settings.setValue("font_pt", int(pt))
        for pg in self.pages:
            pg.dirty = True
        self.redraw_current()

    def _restore_window(self):
        """Start with the saved size/position if it still fits this screen, else 85 % of it."""
        self._system_font = QFont(QApplication.instance().font())
        pt = int(self.settings.value("font_pt", 0) or 0)
        if pt:
            self.set_font_size(pt)
        geo = self.settings.value("geometry")
        ok = geo is not None and self.restoreGeometry(geo)
        if ok:
            r, g = self._screen_rect(), self.frameGeometry()
            ok = r.intersects(g) and g.width() <= r.width() + 50 and g.height() <= r.height() + 50
        if not ok:
            self.set_window_size(*self._fit_size())
        sp = self.settings.value("splitter")
        if sp is not None:
            self.split.restoreState(sp)
        if getattr(self, "_size_arg", None):
            self.set_window_size(*self._size_arg)

    def reset_layout(self):
        for k in ("geometry", "splitter", "font_pt"):
            self.settings.remove(k)
        self.set_font_size(0)
        self.set_window_size(*self._fit_size())

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("splitter", self.split.saveState())
        super().closeEvent(event)

    # ------------------------------------------------------------------ sync
    def load_params_into_widgets(self):
        self._building = True
        for attr, wd in self.widgets.items():
            v = getattr(self.p, attr)
            if isinstance(wd, QComboBox):
                wd.setCurrentText(str(v))
            else:
                wd.setValue(v)
        self.lu_t.setValue(self.p.lu_t)
        self.K_auto.setChecked(self.p.K_auto)
        self.K_t.setValue(self.p.K_t)
        self.pages[1].sync_from_params(self.p)          # Undulator / BM / MPW selection
        self._sync_slider()
        self._building = False
        self._update_enabled()

    def _sync_slider(self):
        self.lu_slider.blockSignals(True)
        self.lu_slider.setRange(int(self.p.lu_min * 10), int(self.p.lu_max * 10))
        self.lu_slider.setValue(int(round(self.p.lu_t * 10)))
        self.lu_slider.blockSignals(False)

    def _update_enabled(self):
        m = self.p.magnet
        exp = m in EXP_MODELS
        for a in ("a", "b", "c"):
            self.widgets[a].setEnabled(exp)
        for a in ("Br", "M", "h_ratio", "fill"):
            self.widgets[a].setEnabled(m == "Halbach")
        self.K_t.setEnabled(not self.p.K_auto)
        self.widgets["n_har"].setEnabled(self.p.mode == "planar")

    def _changed(self, attr, value):
        if self._building:
            return
        old = getattr(self.p, attr)
        setattr(self.p, attr, type(old)(value))
        if attr == "magnet" and value in EXP_MODELS and value != "Custom":
            self.p.set_exp_model(value)
            self._building = True
            for a in ("a", "b", "c"):
                self.widgets[a].setValue(getattr(self.p, a))
            self._building = False
        if attr in ("a", "b", "c") and self.p.magnet in EXP_MODELS and self.p.magnet != "Custom":
            self.p.magnet = "Custom"
            self._building = True
            self.widgets["magnet"].setCurrentText("Custom")
            self._building = False
        if attr in ("lu_min", "lu_max"):
            self._sync_slider()
        self._update_enabled()
        self.schedule()

    def _lu_t_changed(self, v):
        if self._building:
            return
        self.p.lu_t = float(v)
        self._sync_slider()
        self.schedule()

    def _slider_changed(self, v):
        self.lu_t.setValue(v / 10.0)

    # ------------------------------------------------------------------ presets folder
    def _rebuild_presets(self):
        """Fill the preset combos and the Presets menu from the JSON files in PRESET_DIR:
        rings/*.json, ids/*.json and Ring_ID[_note].json (full presets)."""
        if not list_presets()["ring"] and not list_presets()["full"]:
            write_default_presets()                 # first start: create the default files
        lp = list_presets()
        self._preset_paths = {"ring": lp["ring"], "id": lp["id"] + lp["full"]}
        self.ring_combo.blockSignals(True)
        self.ring_combo.clear()
        self.ring_combo.addItems(["(choose ring)"] + [q.stem for q in lp["ring"]])
        self.ring_combo.blockSignals(False)
        self.id_combo.blockSignals(True)
        self.id_combo.clear()
        self.id_combo.addItems(["(choose ID)"] + [q.stem for q in lp["id"]] + [q.stem + "  (full)" for q in lp["full"]])
        self.id_combo.blockSignals(False)
        pm = self.preset_menu
        pm.clear()
        for title, files in (("Ring", lp["ring"]), ("Insertion device", lp["id"]), ("Facility + ID (full)", lp["full"])):
            sub = pm.addMenu(title)
            for q in files:
                a = QAction(q.stem, self)
                a.triggered.connect(lambda _=False, path=str(q): self.load_preset_file(path))
                sub.addAction(a)
        pm.addSeparator()
        for text, fn in (("Open presets folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(PRESET_DIR)))),
                         ("Reload presets folder", self._rebuild_presets),
                         ("Restore default presets", self._restore_presets)):
            a = QAction(text, self)
            a.triggered.connect(fn)
            pm.addAction(a)

    def _restore_presets(self):
        n = write_default_presets(overwrite=False)
        self._rebuild_presets()
        self.statusBar().showMessage(f"{n} missing default preset files restored in {PRESET_DIR}", 8000)

    def _ring_preset(self, idx):
        if idx > 0:
            self.load_preset_file(str(self._preset_paths["ring"][idx - 1]))

    def _id_preset(self, idx):
        if idx > 0:
            self.load_preset_file(str(self._preset_paths["id"][idx - 1]))

    def load_preset_file(self, path):
        """Ring or ID preset: applied on top of the current settings, its name = file name.
        Full preset: replaces all settings; ring and ID names from the file name
        ('Ring_ID[_note].json')."""
        kind = preset_kind(path)
        if kind in ("ring", "id"):
            for k, v in read_partial(path).items():
                if hasattr(self.p, k):
                    setattr(self.p, k, type(getattr(self.p, k))(v))
            name = names_from_filename(path)[0]
            if kind == "ring":
                self.p.ring = name
            else:
                self.p.id_name = name
        else:
            self.p = Params.load(path)
        self._target_in_range()
        self.load_params_into_widgets()
        self.recalc()
        self.statusBar().showMessage(f"{os.path.basename(path)}: ring '{self.p.ring}', ID '{self.p.id_name}'", 8000)

    # ------------------------------------------------------------------ compute
    def schedule(self):
        for pg in self.pages:
            pg.dirty = True
        self.timer.start()

    def recalc(self):
        for pg in self.pages:
            pg.dirty = True
        self._update_readout()
        self.redraw_current()

    def redraw_current(self, *_):
        if self._building or not hasattr(self, "tabs"):
            return
        pg = self.tabs.currentWidget()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            pg.update_page()
            pg.dirty = False
        except Exception as exc:          # keep the GUI alive, report the problem
            self.statusBar().showMessage(f"Calculation error: {exc}", 10000)
            raise
        finally:
            QApplication.restoreOverrideCursor()

    def _update_readout(self):
        p = self.p
        Kt = model.target_K(p)
        if p.K_auto:
            self.K_t.blockSignals(True)
            self.K_t.setValue(Kt)
            self.K_t.blockSignals(False)
        B = float(ph.B_from_K(Kt, p.lu_t))
        e1 = float(ph.photon_energy(p.lu_t, Kt, 1, p.E, p.mode))
        N = float(ph.n_periods(p.L, p.lu_t))
        ext = ""
        if model.target_extrapolated(p):
            ext = (f"   ⚠ gap/λu = {p.gap_min / p.lu_t:.3g} outside {p.gl_min:g}–{p.gl_max:g}: "
                   f"field model extrapolated")
        gap = model.target_gap(p)
        if not np.isfinite(gap):
            gtxt = "gap = –   "
        else:
            gtxt = f"gap = {gap:.2f} mm" + ("" if p.K_auto else " (for K)")
            if not p.K_auto and gap < p.gap_min - 1e-9:
                gtxt += " ⚠ below min gap"
            elif not p.K_auto and not model.gap_valid(p, gap, p.lu_t):
                gtxt += " ⚠ outside valid gap/λu"
            gtxt += "   "
        self.readout.setText(gtxt + f"B = {B:.3f} T   N = {N:.0f}   E1 = {e1:.4f} keV   "
                             f"P = {float(ph.power_total(p.E, B, p.L, p.I, p.mode)):.2f} kW{ext}")
        sx, sxp = ph.electron_size_div(p.emit_x, p.beta_x, p.eta_x, p.sigE)
        sy, syp = ph.electron_size_div(p.emit_y, p.beta_y)
        self.beam_info.setText(f"εy = {p.emit_y:.3e} m·rad\nσx = {sx*1e6:.2f} µm, σx' = {sxp*1e6:.3f} µrad\n"
                               f"σy = {sy*1e6:.3f} µm, σy' = {syp*1e6:.3f} µrad")

    # ------------------------------------------------------------------ files
    def open_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open preset", str(PRESET_DIR),
                                              "U4Opt presets (*.json *.dat);;All files (*)")
        if path:
            self.file_dir = os.path.dirname(path)
            self.load_preset_file(path)

    def _target_in_range(self):
        """Re-centre the period range on the target period if the target lies outside it."""
        if not (self.p.lu_min <= self.p.lu_t <= self.p.lu_max):
            span = max(self.p.lu_max - self.p.lu_min, 4.0)
            self.p.lu_min, self.p.lu_max = max(0.5, self.p.lu_t - span / 2), self.p.lu_t + span / 2

    def import_settings(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import ring / ID settings", self.file_dir,
                                              "U4Opt settings (*.txt);;All files (*)")
        if path:
            self.file_dir = os.path.dirname(path)
            keys = import_settings(self.p, path)
            self._target_in_range()
            self.load_params_into_widgets()
            self.recalc()
            self.statusBar().showMessage(f"{len(keys)} values read from {os.path.basename(path)}", 8000)

    def export_settings(self, kind):
        name = self.p.ring if kind == "ring" else self.p.id_name
        base = f"U4Opt_{kind}" + (f"_{name}".replace(" ", "_") if name else "") + ".txt"
        path, _ = QFileDialog.getSaveFileName(self, f"Export {kind} settings", os.path.join(self.file_dir, base),
                                              "U4Opt settings (*.txt)")
        if path:
            self.file_dir = os.path.dirname(path)
            export_settings(self.p, path, kind)
            self.statusBar().showMessage(f"{kind} settings written to {path}", 8000)

    def save_preset(self):
        """Save all settings. Name the file Ring_ID[_note].json: the ring and ID names are read
        back from the file name when the preset is opened."""
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        default = os.path.join(str(PRESET_DIR), filename_from_names(self.p.ring, self.p.id_name))
        path, _ = QFileDialog.getSaveFileName(self, "Save preset (Ring_ID[_note].json)", default,
                                              "U4Opt preset (*.json)")
        if path:
            if not path.lower().endswith(".json"):
                path += ".json"
            self.file_dir = os.path.dirname(path)
            self.p.ring, self.p.id_name = names_from_filename(path)
            self.p.save(path)
            self._rebuild_presets()
            self.statusBar().showMessage(f"Saved {os.path.basename(path)}: ring '{self.p.ring}', ID '{self.p.id_name}'", 8000)

    def save_partial_preset(self, kind):
        """Save only the ring or only the ID settings to presets/rings or presets/ids.
        The file name (up to the first '_' or '.') becomes the ring / ID name on loading."""
        sub = PRESET_DIR / ("rings" if kind == "ring" else "ids")
        sub.mkdir(parents=True, exist_ok=True)
        name = self.p.ring if kind == "ring" else self.p.id_name
        default = os.path.join(str(sub), filename_from_names(name or kind, ""))
        label = "ring" if kind == "ring" else "ID"
        path, _ = QFileDialog.getSaveFileName(self, f"Save {label} preset only (Name.json)", default,
                                              "U4Opt preset (*.json)")
        if path:
            if not path.lower().endswith(".json"):
                path += ".json"
            self.file_dir = os.path.dirname(path)
            new = names_from_filename(path)[0]
            if kind == "ring":
                self.p.ring = new
            else:
                self.p.id_name = new
            save_partial_preset(self.p, path, kind)
            self._rebuild_presets()
            self.statusBar().showMessage(f"Saved {label} preset {os.path.basename(path)} ('{new}')", 8000)

    def export_csv(self):
        pg = self.tabs.currentWidget()
        cols = pg.export_columns()
        if not cols:
            return
        name = pg.title.replace(" ", "_").replace("–", "-")
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", os.path.join(self.file_dir, name + ".csv"), "CSV (*.csv)")
        if path:
            model.export_csv(path, cols)
            self.statusBar().showMessage(f"Saved {path}", 5000)

    def save_figure(self):
        pg = self.tabs.currentWidget()
        if not hasattr(pg, "fig"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save figure", self.file_dir, "PNG (*.png);;PDF (*.pdf);;SVG (*.svg)")
        if path:
            pg.fig.savefig(path, dpi=200)

    def load_edges(self):
        path, _ = QFileDialog.getOpenFileName(self, "Absorption edges (name, keV)", self.file_dir,
                                              "Text (*.txt *.csv *.dat);;All files (*)")
        if path:
            n = self.pages[1].load_edges(path)
            self.statusBar().showMessage(f"{n} edges loaded", 5000)
            self.pages[1].dirty = True
            self.redraw_current()


def _enable_high_dpi():
    """Same physical size on Windows (125-200 % scaling), macOS (Retina) and Linux (HiDPI).
    Must run before the QApplication is created."""
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):          # Qt >= 5.14
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def _system_is_dark(app) -> bool:
    """True when the OS uses a dark appearance (macOS: AppleInterfaceStyle; else the system palette)."""
    if sys.platform == "darwin":
        import subprocess
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                                 capture_output=True, text=True, timeout=2).stdout
            return "dark" in out.lower()
        except Exception:
            pass
    return app.palette().color(QPalette.Window).lightness() < 128


def apply_theme(app, mode: str = "auto") -> str:
    """Give the Fusion style a complete light or dark palette. Fusion on macOS dark mode
    otherwise mixes the system's dark colours with its own light ones, so closed combo
    boxes and arrows draw dark-on-dark. mode = 'auto' (follow the OS), 'light' or 'dark'."""
    dark = _system_is_dark(app) if mode == "auto" else mode == "dark"
    pal = QPalette()
    if dark:
        c = dict(window="#2b2b2b", base="#1e1e1e", alt="#323232", button="#3a3a3a", text="#e6e6e6",
                 dis="#7a7a7a", hl="#2f6fd0", hltext="#ffffff", tip="#3a3a3a", link="#6ea8ff", mid="#555555")
    else:
        c = dict(window="#efefef", base="#ffffff", alt="#f5f5f5", button="#e6e6e6", text="#1a1a1a",
                 dis="#9a9a9a", hl="#2f6fd0", hltext="#ffffff", tip="#ffffdc", link="#1a5fc0", mid="#b8b8b8")
    for role, key in [(QPalette.Window, "window"), (QPalette.Base, "base"), (QPalette.AlternateBase, "alt"),
                      (QPalette.Button, "button"), (QPalette.ToolTipBase, "tip"), (QPalette.Highlight, "hl"),
                      (QPalette.HighlightedText, "hltext"), (QPalette.Link, "link"), (QPalette.Mid, "mid")]:
        pal.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText,
                 QPalette.BrightText, QPalette.PlaceholderText):
        pal.setColor(role, QColor(c["text"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.PlaceholderText):
        pal.setColor(QPalette.Disabled, role, QColor(c["dis"]))
    pal.setColor(QPalette.Disabled, QPalette.Base, QColor(c["window"]))
    pal.setColor(QPalette.Disabled, QPalette.Button, QColor(c["window"]))
    app.setPalette(pal)
    for wdg in app.topLevelWidgets():                 # refresh already-open windows
        wdg.setPalette(pal)
    return "dark" if dark else "light"


def run(argv=None, params: Params | None = None, size=None, font_pt=None):
    """Start the GUI. size = (w, h) in pixels overrides the saved window size; font_pt sets the font."""
    if QApplication.instance() is None:
        _enable_high_dpi()
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")                                       # identical widgets on all three OSs
    apply_theme(app, str(QSettings("SLRI", "U4Opt").value("theme", "auto")))
    w = MainWindow(params, size=size)
    if font_pt is not None:
        w.set_font_size(font_pt)
    w.show()
    return app.exec_()
