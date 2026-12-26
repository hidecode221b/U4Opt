# U4Opt Manual — Undulator & Wiggler Radiation (Igor Pro + Python)

Oct 19, 2026 · @Hideki

## Overview

U4Opt v3 chooses an undulator or wiggler period, field and length for a storage ring by mapping analytic radiation formulas over period–K and period–field space. It has two front-ends that share one physics library, so the same inputs give the same numbers in Igor Pro and Python (checked by `U4_SelfTest()`).

What it computes:

- **Undulator (K–period map, tuning curves):** photon energy, F\_n, Q\_n, central-cone flux, on-axis angular flux density (AFD), brilliance with emittance, energy spread and phase error, coherent fraction and coherent flux, photon and total source sizes, total power, on-axis power density.
- **Magnet:** peak field and K versus gap and period for nine field models; gap map; inverse gap(B).
- **Wiggler and bending magnet:** flux per mrad and AFD at a photon energy, power-limited length, fan angle, and the best undulator harmonic reaching the same energy (field–period map).
- **Phase error:** I/I₀ map versus harmonic and rms phase error.

| File | Contents |
| --- | --- |
| `IgorPro/U4Opt.ipf` | Igor procedure: physics library, calculations, plots, tabbed panel, self test |
| `Python/main.py` | Starts the GUI, or prints a summary with `--summary` |
| `Python/u4opt/physics.py` | Physics library (same formulas as Igor section 2) |
| `Python/u4opt/model.py` | Grids, maps, tuning curves, wiggler map, CSV export |
| `Python/u4opt/params.py` | Parameter set, presets, JSON and legacy .dat presets |
| `Python/u4opt/gui.py` | PyQt5 interface |
| `Python/tests/` | pytest suite, radiation-integral check, legacy comparison, Igor reference generator |

![Diagram: One physics library, two front-ends, checked against each other (U4Opt v3 architecture · 3 layers in each front-end)](images/chart-80b28df2836c156b.png)

+ Igor Pro: U4Opt.ipf · Python: u4opt package
+ Tabbed panel and graphs · U4\_Panel, U4\_Plot\*: sections 5 and 6 · Machine / Device / Undulator / Wiggler tabs (Igor Pro: U4Opt.ipf)
+ Calculation layer · U4\_Calc\* write waves to root:U4Opt · inputs: globals in root:Packages:U4Opt (Igor Pro: U4Opt.ipf)
+ Physics library (section 2) (highlighted) · U4\_Eph, U4\_Fn, U4\_Flux, U4\_G1, U4\_Field... · pure functions, explicit arguments (Igor Pro: U4Opt.ipf)
+ PyQt5 GUI (gui.py) · 6 plot tabs, target bar, presets · CSV and figure export (Python: u4opt package)
+ Calculation layer (model.py) · maps, tuning curves, wiggler map · inputs: Params dataclass (params.py) (Python: u4opt package)
+ Physics library (physics.py) (highlighted) · same formulas, constants and units · NumPy-vectorised (Python: u4opt package)
+ Validation · pytest: 19 tests, incl. a Lienard-Wiechert radiation integral (agreement 0.02 %) · U4\_SelfTest(): 51 Igor values compared with Python references
+ Tabbed panel and graphs → Calculation layer
+ Calculation layer → Physics library (section 2)
+ PyQt5 GUI (gui.py) → Calculation layer (model.py)
+ Calculation layer (model.py) → Physics library (physics.py)
+ Physics library (section 2) → Validation
+ Physics library (physics.py) → Validation

Each front-end reads parameters, calculates on grids and plots, but both call the same physics formulas; the validation band is what keeps the two in step.

## Installation

**Igor Pro 8 or 9**

1. Close any experiment that uses the old `U4Opt.ipf` (v3 defines `Undulator()` itself, so the two files cannot be open together).
2. Copy `U4Opt.ipf` to *Igor Pro User Files/Igor Procedures* (loads at start-up) or open it with *File › Open File › Procedure* and compile.
3. Run *Macros › U4Opt self test*. All 51 lines should end in `ok`.
4. Open the panel with *Macros › U4Opt panel (undulator & wiggler)*, or type `Undulator()` as before.

Parameters are kept in `root:Packages:U4Opt`, results in `root:U4Opt`, so saved experiments keep their settings.

**Python 3.9 or newer**

```
cd Python
pip install -r requirements.txt      # numpy, scipy, matplotlib, PyQt5
python main.py                       # GUI
python main.py --preset my.json      # GUI with a preset (.json or old .dat)
python main.py --summary             # print target-device table, no GUI
python -m pytest -q tests            # 19 validation tests, ~5 s (pip install pytest)
```

The `reliability` package needed by v0.006 is no longer required.

## Formulation: undulator

All undulator results follow Kim (1989) and the X-ray Data Booklet, with the electron beam added by Gaussian convolution and energy spread by Tanaka & Kitamura (2009). Units: E in GeV, I in A, L in m, λu in mm, B in T, photon energy in keV.

**Resonance and K.** γ = E/0.51099895×10⁻³. Planar devices use 1 + K²/2, helical devices (Kx = Ky = K) use 1 + K² and only n = 1 on axis.

```latex
K = 0.09337\,B\,\lambda_u, \qquad \lambda_n = \frac{\lambda_u}{2n\gamma^2}\left(1+\frac{K^2}{2}\right), \qquad \varepsilon_n = \frac{hc}{\lambda_n} = \frac{0.9496\,n\,E^2}{\lambda_u[\mathrm{cm}]\,(1+K^2/2)}
```

**Brightness functions.**

```latex
F_n(K) = \frac{n^2K^2}{(1+K^2/2)^2}\left[J_{\frac{n-1}{2}}(\zeta)-J_{\frac{n+1}{2}}(\zeta)\right]^2, \quad \zeta=\frac{nK^2}{4(1+K^2/2)}, \quad Q_n=\frac{(1+K^2/2)F_n}{n}
```

Helical: F₁ = 2K²/(1+K²)² and Q₁ = 2K²/(1+K²).

**Flux and angular flux density.** N = floor(L/λu).

```latex
F_n = 1.431\times10^{14}\,N\,Q_n\,I \;\;[\mathrm{ph/s/0.1\%bw}], \qquad \frac{d^2F_n}{d\Omega} = 1.744\times10^{14}\,N^2E^2I\,F_n \;\;[\mathrm{ph/s/mrad^2/0.1\%bw}]
```

**Power.** G(K) → 1 for K ≫ 1; the helical on-axis density comes from integrating the fundamental line (width 1/N).

```latex
P = 0.633\,E^2B^2LI\;[\mathrm{kW}], \qquad \frac{dP}{d\Omega} = 10.84\,B\,E^4\,I\,N\,G(K)\;[\mathrm{W/mrad^2}], \qquad G(K)=\frac{K\left(K^6+\frac{24}{7}K^4+4K^2+\frac{16}{7}\right)}{(1+K^2)^{7/2}}
```

**Photon and electron beams.** Normalised energy spread ε = 2πnNσE. Model *Kim* uses Qs/2 for the size so that σE = 0 gives Kim's values; model *Tanaka–Kitamura* uses Qs as published (source size twice Kim's at σE = 0).

```latex
\sigma_r = \frac{\sqrt{2\lambda L}}{4\pi}\,\frac{Q_s(\epsilon)}{2}, \quad \sigma_r' = \sqrt{\frac{\lambda}{2L}}\,Q_a(\epsilon), \quad Q_a(x)=\left[\frac{2x^2}{-1+e^{-2x^2}+\sqrt{2\pi}\,x\,\mathrm{erf}(\sqrt2 x)}\right]^{1/2}, \quad Q_s(x)=2\,[Q_a(x/4)]^{2/3}
```

```latex
\sigma_x=\sqrt{\varepsilon_x\beta_x+(\eta_x\sigma_E)^2},\;\; \sigma_x'=\sqrt{\varepsilon_x/\beta_x},\;\; \varepsilon_y=\kappa\,\varepsilon_x, \qquad \Sigma_x=\sqrt{\sigma_r^2+\sigma_x^2},\;\; \Sigma_x'=\sqrt{\sigma_r'^2+\sigma_x'^2}
```

**Brilliance, coherence, phase error.** With σE = 0 the brilliance is identical to Huang et al. (2017), √(εr²+ε²+εrε(ζ+1/ζ)) with εr = λ/4π and ζ = 2πβ/L.

```latex
B = \frac{F_n\,R_\phi}{4\pi^2\,\Sigma_x\Sigma_x'\Sigma_y\Sigma_y'}, \qquad CF_{x,y}=\frac{\lambda/4\pi}{\Sigma_{x,y}\Sigma_{x,y}'}, \qquad F_{coh}=F_n R_\phi\,CF_xCF_y, \qquad R_\phi=e^{-(n\sigma_\phi)^2}
```

**On-axis AFD: filament versus beam.** Both give the photon flux per unit solid angle exactly on the axis (ph/s/mrad²/0.1%bw); they differ in the electron beam assumed.

- **Filament** (`afd`): every electron travels exactly on axis, with zero emittance, zero energy spread and no phase error. This is the single-electron peak 1.744×10¹⁴ N²E²I F\_n above. It grows as N² because the emission cone narrows (≈√(λ/2L)) as the device gets longer. It is an upper limit that a real ring does not reach.
- **With beam** (`afd_eff`): the same photons spread over the real, wider cone.

```latex
\left.\frac{d^2F}{d\Omega}\right|_{beam} = \left.\frac{d^2F}{d\Omega}\right|_{filament} R_\phi\,\frac{\sigma_r'(0)^2}{\Sigma_x'\Sigma_y'}, \qquad \Sigma' = \sqrt{\sigma_r'^2+\sigma_e'^2}
```

Three effects lower it: the electron divergence σe′ = √(ε/β) (electrons cross the device at slightly different angles, so their cones overlap only partly); the energy spread, which widens the photon cone through the Tanaka–Kitamura factor Qa, mostly at high n because ε = 2πnNσE grows with n; and the phase error Rφ = exp(−(nσφ)²), also mostly at high n. The central-cone flux is essentially unchanged; the photons are spread over a larger solid angle.

| SPS-II, PPM, λu = 20 mm, K = 2.03, L = 2 m | Filament | With beam | Ratio |
| --- | --- | --- | --- |
| n = 1 | 1.35×10¹⁸ | 1.05×10¹⁸ | 0.78 |
| n = 7 | 1.71×10¹⁸ | 3.84×10¹⁷ | 0.23 |

At n = 1 the photon cone (about 15 µrad) is already wider than the electron divergence, so the loss is small. At n = 7 the cone is about 10 µrad even after energy-spread widening, comparable to the horizontal electron divergence (9.75 µrad), and the energy spread costs a further factor of about 2.

Use the filament value to compare devices on an ideal footing (as in the X-ray Data Booklet). Use the with-beam value for the peak a pinhole or small on-axis aperture would see, when the aperture is small compared with the beam divergence times the distance; for apertures much larger than the central cone, use the flux instead.

## Formulation: magnet field models

The peak field B(g, λu) sets K = 0.09337 B λu at each gap; outside the validity window g/λu ∈ (gl\_min, gl\_max) the field is NaN, so gap curves stop where the fit is not valid (Elleaume's fits hold for 0.1 < g/λu < 1). The target K (K from field at min gap) is the exception: since v3.14 / Igor v3.06 it extrapolates the model outside that window, so it keeps following the minimum-gap line at short periods instead of keeping an old K. The read-out then warns "gap/λu … outside …: field model extrapolated", and on the K–period map (Python) the marker turns hollow and the extrapolated parts of the gap curves are drawn thin dashed.

```latex
\text{Exponential: } B = a\,\exp\!\left[\frac{g}{\lambda_u}\left(b + c\,\frac{g}{\lambda_u}\right)\right] \qquad \text{Halbach PPM: } B = 2B_r\,\frac{\sin(\epsilon\pi/M)}{\pi/M}\left(1-e^{-2\pi h/\lambda_u}\right)e^{-\pi g/\lambda_u}
```

```latex
\text{SCU (Kim 2005): } B = \left(0.28052+0.05798\lambda_u-0.0009\lambda_u^2+5.1\times10^{-6}\lambda_u^3\right)e^{-\pi(g/\lambda_u-0.5)}
```

| # | Model | a (T) | b | c | Source |
| --- | --- | --- | --- | --- | --- |
| 1 | PPM | 2.076 | −3.24 | 0 | [Elleaume et al. 2000](<https://doi.org/10.1016/S0168-9002(00)00544-1>) |
| 2 | Hybrid, vanadium permendur | 3.694 | −5.068 | 1.52 | Elleaume et al. 2000 |
| 3 | Hybrid, iron poles | 3.381 | −4.73 | 1.198 | Elleaume et al. 2000 |
| 4 | Hybrid, Co-Fe poles | 3.33 | −5.47 | 1.8 | [Kim 2005](https://doi.org/10.1016/j.nima.2005.03.150) |
| 5 | Cryogenic PPM | 3.502 | −3.604 | 0.359 | [ANL report 137001](https://publications.anl.gov/anlpubs/2017/07/137001.pdf) |
| 6 | Cryogenic hybrid | 4.625 | −5.251 | 2.079 | [Huang et al. 2017](https://doi.org/10.1103/PhysRevAccelBeams.20.064801) |
| 7 | Superconducting Nb-Ti | 12.42 | −4.79 | 0.385 | Elleaume et al. 2000 |
| 8 | Custom | user | user | user | Editing a, b or c of 1–7 switches to Custom |
| 9 | Halbach PPM | Br, M, h/λu, ε |  |  | [Halbach 1981](<https://doi.org/10.1016/0029-554X(81)90477-8>) |
| 10 | SCU fit | — |  |  | Kim 2005 |

ε is the filling factor of the magnet blocks (1 = no air gap). The MMM presets use M = 2, Br = 1.24 T, h/λu = 0.5, ε = 2/3, which reproduces v2. APPLE-II is approximated by the Halbach model with Br = 0.62 T in helical mode ([APS LS-313](https://www.aps.anl.gov/files/APS-sync/lsnotes/files/APS_1418272.pdf)). The inverse g(B) is analytic for all models and is used for the gap read-out of the target device.

## Formulation: wiggler and bending magnet

A multipole wiggler (MPW) is treated as 2N bending-magnet sources at its peak field; its spectrum is set by the critical energy, and its length by the power the beamline can take.

```latex
\varepsilon_c = 0.665\,E^2B\;[\mathrm{keV}], \quad y=\frac{\varepsilon}{\varepsilon_c}, \quad G_1(y)=y\int_y^\infty K_{5/3}(t)\,dt, \quad H_2(y)=y^2K_{2/3}^2(y/2)
```

```latex
\frac{dF}{d\theta}=2.457\times10^{13}\,E\,I\,G_1(y)\;[\mathrm{ph/s/mrad/0.1\%bw}], \qquad \frac{d^2F}{d\Omega}=1.327\times10^{13}\,E^2I\,H_2(y), \qquad \text{MPW} = 2N\times\text{BM}
```

```latex
P' = 0.633\,E^2B^2I\;[\mathrm{kW/m}], \quad L_{P} = \frac{P_{max}}{P'}, \quad N_P = \frac{L_P}{\lambda_u}, \quad \theta_{fan} = \frac{2\sqrt{1+K^2}}{\gamma}\;(\text{Tatchyn 1993})
```

- G₁ is tabulated once from a numerical integral of K₅/₃ (4000 points in Igor, a cubic spline of 1200 points in Python; error < 10⁻⁵).
- The bending-magnet field is the BM field input, or, when it is 0, the empirical estimate from the 2018 light-source list (`LS/Lightsources2018.csv`): circumference C(E) fit, ρ = C/(2π·4.5), B = 3.3356E/ρ (1.04 T at 3 GeV).
- **Undulator at a fixed photon energy** (field–period map): for each (λu, B) the code tries every odd harmonic n, finds the K that puts n at the requested energy, keeps it if K ≤ K(B), and reports the largest flux (with phase error). This is the best flux an undulator with that maximum field can deliver at that energy.
- BM and MPW "brilliance" curves divide the AFD by 2πσxσy of the electron beam; use them for order-of-magnitude comparison only.

## Igor Pro guide

The panel has four tabs for inputs and one bar for the target device; every edit recalculates the plots that are open, so open a plot once with its button and then tune parameters.

| Tab | Inputs | Buttons / popups |
| --- | --- | --- |
| Machine | Ring preset, E, I, εx, coupling, βx, βy, ηx, σE, BM field (0 = estimate); derived σx, σx′, σy, σy′ shown | — |
| Device | Length, polarisation, harmonic, phase error, photon-beam model, ID preset, magnet model and its parameters, validity window, gap range | Gap map (K, field or g/λu vs period and gap) |
| Undulator | Period and K ranges, map quantity, contour/image, colour table, gap curves, tuning-curve K start, points, photon-energy axis, tuning quantity, BM/MPW, overlay | K–period map, Tuning curves, Phase error map, Summary to history |
| Wiggler | Photon energy, max power, length mode for extra contours, field range | Field–period map, map quantity, extra contours, image (off = contour, default), gap curves B(period), colour table, reverse, contour levels; style changes redraw without recalculating |
| Target bar | Period box and slider; K from field at min gap (or manual K) | Read-out of B, N, E₁, P, PD; Update open plots; Self test |

**Target slider (v3.03).** While you drag the period slider, the tuning curves of the displayed quantity and the read-out update in place up to 12 times per second, and the target markers on the K–period map and the field–period (wiggler) map (period, peak field at minimum gap) up to 5 times per second; the y axis of the tuning plot is frozen during the drag. On mouse release everything that depends on the target is completed: marker, harmonic tags, info text, BM/MPW curves, and the y axis is autoscaled again. Typing a period or K, or toggling *K from field at min gap*, does the same complete update. No graph is rebuilt, and the K–period and field–period maps are not recomputed. Other inputs still rebuild the open plots. *Macros › U4Opt reset to defaults* restores the defaults below in an experiment that saved older settings.

**Ring and ID settings files (v3.04).** The Machine tab has *Import ring settings…* / *Export ring settings…* buttons and the Device tab has *Import ID settings…* / *Export ID settings…*; the same commands are in *Macros* and, from the command line, `U4_ExportSettings("ring", "")`, `U4_ExportSettings("id", "")` and `U4_ImportSettings("")` (pass a full path instead of "" to skip the dialog). A settings file is plain text, one `key=value` per line, `#` for comments, using the Igor global names:

| File | Keys |
| --- | --- |
| Ring | ring (name), E\_e, I\_e, emit\_x, coupling, beta\_x, beta\_y, eta\_x, sig\_E, bm\_B |
| ID | id\_name, L\_id, pol (0 planar, 1 helical), n\_har, ph\_err, ph\_model (0 Kim, 1 Tanaka–Kitamura), mag\_type (1–10 as in the magnet table), mag\_a, mag\_b, mag\_c, Br, M\_blk, h\_ratio, fill\_f, gl\_min, gl\_max, gap\_min, gap\_max, gap\_pnt, lu\_t, K\_t, K\_auto |

Import reads whichever known keys a file contains, so one file may hold both a ring and an ID, and unknown keys are ignored. If the imported target period lies outside the period range, the range is re-centred on it. The Python front-end reads and writes the same text files from its File menu (Import ring / ID settings, Export ring / ID settings), so a ring or ID defined in one program opens in the other. Python presets themselves are JSON (File › Open / Save preset). Example files are in `U4Opt_v3/settings`.

**Windows and waves.** Re-plotting keeps a window's position.

| Window | Waves in root:U4Opt |
| --- | --- |
| U4\_UndMap | `UM_<key>` 2-D (period × K) for every key: eph, Fn, Qn, flux, flux\_eff, afd, afd\_eff, brill, coh\_flux, cf, cf\_x, cf\_y, sr, srp, Sx, Sy, Sxp, Syp, ptot, pd, B |
| U4\_Tuning | `TC_<key>_n<n>` vs K (x scaling) and `TC_eph_n<n>`; `TC_GK`; overlay copies `_k1`, `_k2`, …; `BM_*`, `MPW_*` vs `BM_eph` |
| U4\_GapMap | `GM_K`, `GM_B`, `GM_gl` (period × gap); `GC_K_g<i>`, `GC_B_g<i>` curves, `GC_gaps` |
| U4\_WigMap | `WM_<key>` (period × field): w\_flux\_pmax, w\_afd\_pmax, w\_afd, u\_flux, u\_afd, u\_brill, u\_n, u\_K, K, ppm, fan, length, Np, p\_tot, pd |
| U4\_PhaseErr | `PE_map` (harmonic × degrees) |

Log-scaled quantities are displayed as log₁₀ in the copy `<window>_z`; the `UM_`, `WM_` waves keep linear values for your own analysis.

**Command line.** Every physics function takes explicit arguments, so it can be used in your own procedures or in a table formula:

```
print U4_Eph(20, 2.03, 3, 3, 0)                 // keV: period mm, K, n, E GeV, 0 planar / 1 helical
print U4_Flux(100, 2.03, 3, 0.3, 0)             // ph/s/0.1%bw: N, K, n, I, pol
print U4_FieldModel(2, 5, 20, 3.694, -5.068, 1.52, 0, 1, 0, 1, 0.001, 1)   // T, hybrid at 5 mm gap
print U4_BMFlux(3, 0.3, 1.04, 10)               // BM ph/s/mrad/0.1%bw at 10 keV
U4_PrintSummary()                               // table of the target device
U4_ApplyRing("SPring-8"); U4_ApplyID("HYB19"); U4_Refresh()
```

The v2 helpers `un_flux`, `un_pe`, `field_from_gap` and `gap_from_field` still exist with their old arguments; `un_flux` now uses the panel current instead of a fixed 0.3 A. The old XAS-edge overlay still works: load `XAS_edges.txt` as delimited text into root (waves `Element`, `K_x`/`K_y`, `L3_x`/`L3_y`, `M5_x`/`M5_y`) and they appear on tuning plots versus energy.

## Python guide

The window has parameter tabs on the left, six plot tabs on the right and the target-device bar at the bottom; a change recalculates the visible plot after 250 ms.

| Plot tab | Shows | Page controls |
| --- | --- | --- |
| K–period map | Any undulator quantity over period × K at the chosen harmonic, gap curves, target marker | Quantity, contour / filled / image, colour map, reverse, log, levels, gap curves, photon-energy lines |
| Tuning curves | Each odd harmonic versus photon energy (or versus K for F\_n, Q\_n, G, E) from the tuning K start to the target K | Quantity; Undulator, BM and MPW boxes switch each set of curves on or off independently (BM/MPW for flux, AFD and brilliance); the selection is saved in presets (tune\_und, tune\_bm, tune\_mpw; older presets fall back to Undulator only); overlay (v3.15): Lock keeps the curves shown now as a reference set; parameter, preset and quantity changes never add sets by themselves; Undo lock removes the last set and Clear removes all. A locked set stores its parameters and Undulator/BM/MPW selection, so it is recomputed when you switch quantity (flux, brilliance, …). Locked sets are drawn each in its own colour and marker, numbered #1, #2, … in the legend, with the parameters that differ between the sets in brackets ("#2 SPS-II PPM60 \[λu=60 mm, L=1 m\]: MPW 0.52 T, N=16"); the current curves are labelled "current"; hovering the cursor over a curve thickens it and shows its name and x, y value in a box and in the status bar. To compare an undulator with an MPW: load the undulator preset, click Lock, then load the MPW preset (or change any parameter) and click Lock again for each case you want to keep; log axes; the y range follows the curves shown |
| Gap map | K, peak field or g/λu over period × gap | Quantity, style, colours, levels |
| Field–period (wiggler) | Wiggler flux or AFD (power-limited or fixed length) and best-harmonic undulator flux, AFD, brilliance | Quantity, extra contours (fan angle, harmonic, K, N, P/m, P total, length, PD), image, gap curves |
| Phase error | I/I₀ versus harmonic and rms phase error, with the current value marked | — |
| Summary | Target device: B, gap, N, power, PD, beam sizes; table per harmonic | — |

**Menus.** File: open / save preset (JSON; the old 26-value `.dat` files from v0.006 also open), export the current plot data to CSV, save the figure (PNG, PDF, SVG), load an absorption-edge list (text lines `name, energy_keV`). Presets: built from the JSON files in the Python/presets folder (see below). The cursor read-out under each map shows the value at the pointer.

**Window size (v3.07).** The GUI uses the same Fusion style and high-DPI scaling on Windows, macOS and Linux. The first start opens at 85 % of the screen; afterwards the last size, position, panel split and font size are restored (saved per user by the OS). *View › Window size* offers Fit to screen, 1280 × 800, 1440 × 900, 1600 × 1000, 1920 × 1080 and Custom…; sizes larger than the screen are reduced to fit. *View › Font size* sets the interface and plot text (system default, 9, 10, 12 or 14 pt); F11 maximises; *Reset window layout* returns to the defaults. Control rows wrap onto a second line in narrow windows, so the window can be as small as about 820 pixels wide. From the command line: `python main.py --size 1440x900 --font 11`.

**Preset files (v3.05).** All presets are JSON files in `Python/presets`, which you can copy, edit, rename or delete; *Presets › Reload presets folder* re-reads it, *Open presets folder* shows it, and *Restore default presets* re-creates any missing built-in file without touching yours.

| Location | Kind | Applied as | Name taken from |
| --- | --- | --- | --- |
| `presets/rings/SPS-II.json` | ring | ring parameters on top of the current settings | file name → ring |
| `presets/ids/HYB20.json` | ID | ID parameters on top of the current settings | file name → ID |
| `presets/MAX-IV_HYB16-5_DanMAX.json` | full | all settings (what *Save preset…* writes) | first part → ring, second part → ID |

The file name sets the names: the text up to the first `_` (or `.`) is the ring name, the text after it up to the next `_` or `.` is the ID name, and anything further is a free note. `MAX-IV_HYB16-5_DanMAX.json` gives ring MAX-IV and ID HYB16-5; `SPS-II.json` gives ring SPS-II and no ID. Names stored inside the file are ignored on loading, so a renamed file always shows its new names. *Save preset…* proposes `Ring_ID.json` in the presets folder; use `-` instead of `_` or `.` inside a name (16.5 mm → `HYB16-5`).

To save one part only, use *File › Save ring preset only…* or *File › Save ID preset only…* (v3.10). It writes just the ring fields or just the ID fields (period, K, length, magnet model, gap range, and so on) to `presets/rings/Name.json` or `presets/ids/Name.json`. The file name is the ring or ID name, so `ids/HYB24.json` loads as ID HYB24. Loading it changes only that part and keeps the rest of the current settings.

**Scripting.** The GUI is optional; everything is in `u4opt`:

```python
from u4opt import Params, model, physics as ph, apply_preset, RING_PRESETS

p = Params()                                  # SPS-II defaults
apply_preset(p, {"ring": "SPS-II", "magnet": "HYB", "lu_t": 16, "gap_min": 4.0})
head, rows = model.summary(p)                 # target device, one row per harmonic
m = model.und_map(p)                          # dict of 2-D arrays [period, K]
t = model.tuning(p)                           # t["curves"][n]["brill"] vs t["curves"][n]["eph"]
w = model.wiggler_map(p)                      # field-period maps
print(ph.photon_energy(20, 2.03, 3, 3.0))    # 4.19 keV
model.export_csv("map.csv", {"period_mm": m["lu"], "K": m["K"], "brill": m["brill"]})
```

Parameter names match the Igor globals (Python `E`, `I`, `L`, `sigE`, `magnet` correspond to Igor `E_e`, `I_e`, `L_id`, `sig_E`, `mag_type`).

## Worked examples

All numbers below come from `python main.py --summary` or the scripting API with the SPS-II ring (3 GeV, 300 mA, εx = 0.95 nm rad, 1 % coupling, βx = 9.99 m, βy = 1.6 m, σE = 7.7×10⁻⁴) and a 2 m device (set L = 2; the default is now 3 m); Igor uses the same formulas, which \`U4\_SelfTest()\` checks point by point.

**1. Which magnet for a 20 mm period at 4 mm minimum gap?** Set the magnet model and read the target bar and Summary tab.

| Magnet | K | B (T) | E₁ (keV) | Flux n = 1 | Brilliance n = 3 | Brilliance n = 7 |
| --- | --- | --- | --- | --- | --- | --- |
| PPM | 2.03 | 1.09 | 1.40 | 3.8×10¹⁵ | 6.2×10²⁰ | 2.9×10²⁰ |
| Hybrid (V-Permendur) | 2.66 | 1.43 | 0.94 | 4.0×10¹⁵ | 5.2×10²⁰ | 3.7×10²⁰ |
| Cryogenic hybrid | 3.28 | 1.76 | 0.67 | 4.1×10¹⁵ | 4.0×10²⁰ | 3.4×10²⁰ |

Higher field lowers the fundamental and widens the tuning range; at a fixed harmonic the brilliance peaks where F\_n(K) peaks, so a stronger magnet is not always brighter at a given n.

**2. What period puts n = 3 at 10 keV with a hybrid at 5 mm gap?** Move the period slider until E₃ = 10 keV in the Summary (or solve with `brentq` on `ph.photon_energy`). Result: λu = 15.22 mm, K = 1.170, B = 0.824 T, N = 131, P = 2.32 kW, PD = 27.2 kW/mrad²; flux 8.3×10¹⁴ ph/s/0.1%bw and brilliance 5.0×10²⁰ at 10 keV.

**3. How long can a 2 T wiggler be for 25 kW, and what does it give at 50 keV?** Wiggler tab, photon energy 50 keV, max power 25 kW, quantity "Wiggler flux, L limited by Pmax". At λu = 50 mm: εc = 11.97 keV, P′ = 6.84 kW/m, L = 3.66 m, N = 73, K = 9.3, fan angle 3.2 mrad, flux 1.46×10¹⁴ ph/s/mrad/0.1%bw, AFD 1.14×10¹⁵ ph/s/mrad²/0.1%bw.

**4. How much do energy spread and phase error cost?** PPM, 20 mm, K = 2.03; change σE, phase error and the photon-beam model.

| Setting | Brilliance n = 1 | Brilliance n = 7 | CF n = 1 | CF n = 7 |
| --- | --- | --- | --- | --- |
| σE = 0 | 5.9×10²⁰ | 6.0×10²⁰ | 0.031 | 0.0035 |
| σE = 7.7×10⁻⁴, Kim | 5.6×10²⁰ | 2.9×10²⁰ | 0.029 | 0.0017 |
| σE = 7.7×10⁻⁴, Tanaka–Kitamura | 3.3×10²⁰ | 2.3×10²⁰ | 0.017 | 0.0014 |
| σE = 7.7×10⁻⁴, Kim, 3° phase error | 5.5×10²⁰ | 2.5×10²⁰ | 0.029 | 0.0017 |

Energy spread halves the n = 7 brilliance; a 3° rms phase error removes another 13 % at n = 7 and almost nothing at n = 1.

## Parameter reference

| Igor global | Python field | Meaning | Default |
| --- | --- | --- | --- |
| E\_e, I\_e | E, I | Beam energy (GeV), current (A) | 3, 0.3 |
| emit\_x, coupling | emit\_x, coupling | Horizontal emittance (m rad), εy/εx | 9.5×10⁻¹⁰, 0.01 |
| beta\_x, beta\_y, eta\_x | beta\_x, beta\_y, eta\_x | β and dispersion at the source (m) | 9.99, 1.6, 0 |
| sig\_E | sigE | Relative rms energy spread | 7.7×10⁻⁴ |
| bm\_B | bm\_field | BM field (T), 0 = estimate from E | 0 |
| L\_id, pol, n\_har | L, mode, n\_har | Device length (m), planar / helical, harmonic | 3, planar, 7 |
| ph\_err, ph\_model | phase\_err, photon\_model | RMS phase error (deg), Kim / Tanaka–Kitamura | 0, Kim |
| mag\_type, mag\_a/b/c | magnet, a, b, c | Field model and coefficients | PPM |
| Br, M\_blk, h\_ratio, fill\_f | Br, M, h\_ratio, fill | Halbach parameters | 1.38, 4, 0.5, 1 |
| gl\_min, gl\_max | gl\_min, gl\_max | Validity window of g/λu | 0.001, 1 |
| lu\_min/max/pnt | lu\_min/max/pts | Period axis (mm) | 15–25, 71 |
| K\_min/max/pnt | K\_min/max/pts | K axis | 1–3, 21 |
| gap\_min/max/pnt | gap\_min/max/pts | Gap curves (mm); gap\_min = minimum gap | 4–10, 4 |
| lu\_t, K\_t, K\_auto | lu\_t, K\_t, K\_auto | Target period, K, K from field at min gap | 20, 2, on |
| Ktune\_min, tune\_pnt | K\_tune\_min, tune\_pts | Tuning-curve K start, points | 0.5, 101 |
| eph\_min, eph\_max | eph\_min, eph\_max | Photon-energy axis (keV) | 0.1–100 |
| B\_min/max/pnt | B\_min/max/pts | Field axis of the wiggler map (T) | 1–8, 100 |
| eph\_w, P\_max, wlen\_mode | eph\_w, p\_max, w\_length\_mode | Wiggler photon energy (keV), max power (kW), power-limited / fixed length | 50, 25, power |

## References

- K.-J. Kim, [Characteristics of synchrotron radiation](https://doi.org/10.1063/1.38046), AIP Conf. Proc. 184 (1989).
- [X-ray Data Booklet](https://xdb.lbl.gov/), sections 2.1–2.2, LBNL (2009).
- T. Tanaka, H. Kitamura, [Universal function for the brilliance of undulator radiation considering the energy spread effect](https://doi.org/10.1107/S090904950900769X), J. Synchrotron Rad. 16, 380 (2009).
- J.-C. Huang et al., [doi:10.1103/PhysRevAccelBeams.20.064801](https://doi.org/10.1103/PhysRevAccelBeams.20.064801), PRAB 20, 064801 (2017).
- R. P. Walker, [Undulator radiation brightness and coherence near the diffraction limit](https://doi.org/10.1103/PhysRevAccelBeams.22.050704), PRAB 22, 050704 (2019).
- P. Elleaume, J. Chavanne, B. Faatz, [Design considerations for a 1 Å SASE undulator](<https://doi.org/10.1016/S0168-9002(00)00544-1>), NIM A 455, 503 (2000).
- K. Halbach, [Physical and optical properties of rare earth cobalt magnets](<https://doi.org/10.1016/0029-554X(81)90477-8>), NIM 187, 109 (1981).
- S. H. Kim, [doi:10.1016/j.nima.2005.03.150](https://doi.org/10.1016/j.nima.2005.03.150), NIM A 546, 604 (2005).
- R. Tatchyn, [doi:10.1016/0168-9002(93)91121-3](<https://doi.org/10.1016/0168-9002(93)91121-3>), NIM A 336, 361 (1993).
- U4Opt source: [github.com/hidecode221b/U4Opt](https://github.com/hidecode221b/U4Opt).
