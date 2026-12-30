#pragma TextEncoding = "UTF-8"
#pragma rtGlobals=3				// Use modern global access method and strict wave access
#pragma DefaultTab={3,20,4}		// Set default tab width in Igor Pro 9 and later
#pragma IgorVersion=8.00
#pragma version=3.06

//=============================================================================================
// U4Opt v3 : analytic undulator / wiggler / bending-magnet radiation for ID optimisation
// Copyright (C) 2024-2026 Hideki NAKAJIMA, Synchrotron Light Research Institute, Thailand. GPL-3.0
// v1 2024.01.18, v2 rev. 2026.07.11, v3 2026.10 (refactor: one physics library shared with the
// Python package u4opt; tabbed panel; undulator / wiggler code separated; bug fixes, see manual)
// v3.01 2026.10.20: smooth target-period slider -- live drag updates only the data that depend on
//       the target device (marker, tuning curves, BM/MPW) in place, without rebuilding windows
// v3.02 2026.10.20: slider drag throttled (<= 12 updates/s, data only, no DoUpdate inside the
//       action procedure) with a one-shot background catch-up and a full update on mouse-up;
//       defaults L = 3 m, gap to 10 mm, tuning K from 0.5; tuning title at bottom left;
//       Macros > U4Opt reset to defaults
// v3.03 2026.10.20: wiggler map defaults to contour; own colour table, reverse and contour levels;
//       target-device marker (period, field at min gap) on the wiggler map, moved by the slider
// v3.04 2026.10.28: import / export of ring and ID settings as key=value text files
// v3.05 2026.11.09: tuning curves of low-K devices (target K below the K start) tune from 0.1*K_t
// v3.06 2026.11.09: target K extrapolates the field model outside the valid gap/period range
//       (same file format and key names as the Python front-end)
//
// FILE LAYOUT
//   1. Menu, constants, structures
//   2. Physics library  (pure functions, no globals)  -- same formulas as u4opt/physics.py
//   3. Parameters       (globals in root:Packages:U4Opt, presets)
//   4. Calculation layer (results as waves in root:U4Opt)
//   5. Plot layer
//   6. Panel and control procedures
//   7. Self test, legacy wrappers
//
// UNITS: E GeV, I A, L m, period mm, B T, photon energy keV, emittance m rad, beta m,
//        sizes um, divergences urad (in result waves), power kW, power density kW/mrad^2
//=============================================================================================

Menu "Macros"
	"U4Opt panel (undulator && wiggler)", U4_Panel()
	"U4Opt summary of target device", U4_PrintSummary()
	"U4Opt self test", U4_SelfTest()
	"U4Opt reset to defaults", U4_ResetDefaults()
	"-"
	"U4Opt import ring/ID settings...", U4_ImportSettings("")
	"U4Opt export ring settings...", U4_ExportSettings("ring", "")
	"U4Opt export ID settings...", U4_ExportSettings("id", "")
End

//---------------------------------------------------------------------------------------------
// 1. Constants and structures
//---------------------------------------------------------------------------------------------
Constant U4_ME_C2 = 0.51099895e-3		// GeV
Constant U4_HC = 1.239841984e-6			// eV m
Constant U4_ECH = 1.602176634e-19		// C
Constant U4_KCOEF = 0.09337				// K = U4_KCOEF * B[T] * lu[mm]
Constant U4_CFLUX = 1.431e14			// central-cone flux
Constant U4_CAFD = 1.744e14				// on-axis angular flux density
Constant U4_CBMF = 2.457e13				// BM flux per mrad
Constant U4_CBMA = 1.327e13				// BM on-axis angular flux density
Constant U4_CEC = 0.665					// critical energy keV
Constant U4_CPTOT = 0.633				// total power kW
Constant U4_CPD = 10.84					// on-axis power density W/mrad^2

StrConstant ksPkg = "root:Packages:U4Opt"
StrConstant ksRes = "root:U4Opt"
StrConstant ksPanel = "U4OptPanel"

// undulator quantities (keys, labels, log flags) -- same keys as model.UND_QUANTITIES in Python
StrConstant ksUndKeys = "eph;Fn;Qn;flux;flux_eff;afd;afd_eff;brill;coh_flux;cf;cf_x;cf_y;sr;srp;Sx;Sy;Sxp;Syp;ptot;pd;B"
StrConstant ksUndLabels = "Photon energy (keV);F_n(K);Q_n(K);Flux in central cone (ph/s/0.1%bw);Flux with phase error (ph/s/0.1%bw);On-axis AFD filament (ph/s/mrad2/0.1%bw);On-axis AFD with beam (ph/s/mrad2/0.1%bw);Brilliance (ph/s/mm2/mrad2/0.1%bw);Coherent flux (ph/s/0.1%bw);Coherent fraction x*y;Coherent fraction x;Coherent fraction y;Photon natural size (um);Photon natural divergence (urad);Total size x (um);Total size y (um);Total divergence x (urad);Total divergence y (urad);Total power (kW);On-axis power density (kW/mrad2);Peak field (T)"
StrConstant ksUndLog = "0;0;0;1;1;1;1;1;1;0;0;0;0;0;0;0;0;0;0;0;0"
StrConstant ksTuneKeys = "flux;flux_eff;afd;afd_eff;brill;coh_flux;cf;cf_x;cf_y;sr;srp;Sx;Sy;Fn;Qn;GK;eph"
StrConstant ksTuneLabels = "Flux (central cone);Flux with phase error;On-axis AFD (filament);On-axis AFD (with beam);Brilliance;Coherent flux;Coherent fraction;Coherent fraction x;Coherent fraction y;Photon natural size;Photon natural divergence;Total size x;Total size y;F_n(K) vs K;Q_n(K) vs K;G(K) vs K;Photon energy vs K"
StrConstant ksWigKeys = "w_flux_pmax;w_afd_pmax;w_afd;u_afd;u_flux;u_brill"
StrConstant ksWigLabels = "Wiggler flux, L limited by Pmax (ph/s/mrad/0.1%bw);Wiggler AFD, L limited by Pmax (ph/s/mrad2/0.1%bw);Wiggler AFD at fixed L (ph/s/mrad2/0.1%bw);Undulator AFD at fixed L, best harmonic (ph/s/mrad2/0.1%bw);Undulator flux at fixed L, best harmonic (ph/s/0.1%bw);Undulator brilliance at fixed L, best harmonic (ph/s/mm2/mrad2/0.1%bw)"
StrConstant ksWigExtraKeys = "none;fan;u_n;K;Np;ppm;p_tot;length;pd"
StrConstant ksWigExtraLabels = "none;Fan angle (mrad);Harmonic number;K;Number of periods;Power per metre (kW/m);Total power (kW);Device length (m);On-axis power density (kW/mrad2)"
StrConstant ksMagnets = "PPM (Elleaume);HYB V-Permendur (Elleaume);HYB Fe;HYB Co-Fe;CPM cryogenic PPM;CPH cryogenic hybrid;SCM Nb-Ti (Elleaume);Custom (a,b,c);PPM Halbach (Br,M,h,fill);SCU (Kim 2005)"
// a;b;c of the exponential models 1..8 (8 = custom start values)
StrConstant ksMagA = "2.076;3.694;3.381;3.33;3.502;4.625;12.42;2.076"
StrConstant ksMagB = "-3.24;-5.068;-4.73;-5.47;-3.604;-5.251;-4.79;-3.24"
StrConstant ksMagC = "0;1.52;1.198;1.8;0.359;2.079;0.385;0"
StrConstant ksRings = "SPS-II;SPring-8;SPS-I"
// settings files: numeric globals written for each kind (names shared with Python, see params.py)
StrConstant ksRingFileKeys = "E_e;I_e;emit_x;coupling;beta_x;beta_y;eta_x;sig_E;bm_B"
StrConstant ksIDFileKeys = "L_id;pol;n_har;ph_err;ph_model;mag_type;mag_a;mag_b;mag_c;Br;M_blk;h_ratio;fill_f;gl_min;gl_max;gap_min;gap_max;gap_pnt;lu_t;K_t;K_auto"
StrConstant ksSetFilter = "U4Opt settings (*.txt):.txt;All Files:.*;"
StrConstant ksIDs = "PPM32;PPM60;PPM62;HYB19;HYB20;HYB52;MMM10;MMM8;MMM6;MMM4;APPLE-II (helical)"

// electron-beam and device parameters needed by the point calculation
Structure U4Par
	Variable E_e
	Variable I_e
	Variable L_id
	Variable emit_x
	Variable emit_y
	Variable beta_x
	Variable beta_y
	Variable eta_x
	Variable sig_E
	Variable ph_err
	Variable pol			// 0 planar, 1 helical
	Variable ph_model		// 0 Kim, 1 Tanaka-Kitamura
EndStructure

// all undulator quantities at one (period, K, harmonic)
Structure U4Res
	Variable eph
	Variable B
	Variable N
	Variable Fn
	Variable Qn
	Variable flux
	Variable flux_eff
	Variable afd
	Variable afd_eff
	Variable brill
	Variable coh_flux
	Variable cf
	Variable cf_x
	Variable cf_y
	Variable sr
	Variable srp
	Variable Sx
	Variable Sy
	Variable Sxp
	Variable Syp
	Variable ptot
	Variable pd
EndStructure

//---------------------------------------------------------------------------------------------
// 2. Physics library (pure functions)                     references: see the U4Opt manual
//---------------------------------------------------------------------------------------------
Function U4_Gamma(E)						// Lorentz factor
	Variable E
	return E / U4_ME_C2
End

Function U4_KfromB(B, lu)					// K from peak field (T) and period (mm)
	Variable B, lu
	return U4_KCOEF * B * lu
End

Function U4_BfromK(K, lu)					// peak field (T)
	Variable K, lu
	return K / (U4_KCOEF * lu)
End

Function U4_KFac(K, pol)					// 1+K^2/2 (planar) or 1+K^2 (helical, K = Kx = Ky)
	Variable K, pol
	return pol == 1 ? 1 + K^2 : 1 + K^2 / 2
End

Function U4_Lambda(lu, K, n, E, pol)		// resonant wavelength (m), on axis
	Variable lu, K, n, E, pol
	return lu * 1e-3 / (2 * n * U4_Gamma(E)^2) * U4_KFac(K, pol)
End

Function U4_Eph(lu, K, n, E, pol)			// photon energy (keV)
	Variable lu, K, n, E, pol
	return U4_HC / U4_Lambda(lu, K, n, E, pol) * 1e-3
End

Function U4_KforE(eph, lu, n, E, pol)		// K giving harmonic n at eph (keV); NaN if unreachable
	Variable eph, lu, n, E, pol
	Variable r = U4_Eph(lu, 0, n, E, pol) / eph - 1
	if (r < 0)
		return NaN
	endif
	return pol == 1 ? sqrt(r) : sqrt(2 * r)
End

Function U4_Fn(K, n, pol)					// on-axis brightness function F_n(K)
	Variable K, n, pol
	Variable a, xx
	if (pol == 1)
		return n == 1 ? 2 * K^2 / (1 + K^2)^2 : 0
	endif
	a = 1 + K^2 / 2
	xx = n * K^2 / (4 * a)
	return (n * K / a)^2 * (BesselJ((n - 1) / 2, xx) - BesselJ((n + 1) / 2, xx))^2
End

Function U4_Qn(K, n, pol)					// central-cone flux function Q_n(K)
	Variable K, n, pol
	return U4_KFac(K, pol) * U4_Fn(K, n, pol) / n
End

Function U4_GK(K)							// angular power density function G(K)
	Variable K
	return K * (K^6 + 24 / 7 * K^4 + 4 * K^2 + 16 / 7) / (1 + K^2)^3.5
End

Function U4_Nper(L, lu)					// number of full periods
	Variable L, lu
	return floor(L * 1e3 / lu + 1e-9)
End

Function U4_Flux(Np, K, n, I, pol)			// flux in central cone (ph/s/0.1%bw); Np = number of periods
	Variable Np, K, n, I, pol
	return U4_CFLUX * Np * U4_Qn(K, n, pol) * I
End

Function U4_AFD(Np, E, I, K, n, pol)		// on-axis angular flux density (ph/s/mrad^2/0.1%bw)
	Variable Np, E, I, K, n, pol
	return U4_CAFD * Np^2 * E^2 * I * U4_Fn(K, n, pol)
End

Function U4_Ptot(E, B, L, I, pol)			// total power (kW)
	Variable E, B, L, I, pol
	return (pol == 1 ? 2 : 1) * U4_CPTOT * E^2 * B^2 * L * I
End

Function U4_PD(E, B, N, I, K, lu, pol)		// on-axis power density (kW/mrad^2)
	Variable E, B, N, I, K, lu, pol
	Variable e1
	if (pol == 1)		// only the fundamental reaches the axis; its line width is 1/N
		e1 = U4_Eph(lu, K, 1, E, 1) * 1e3 * U4_ECH
		return U4_AFD(N, E, I, K, 1, 1) * 1e3 / N * e1 * 1e-3
	endif
	return U4_CPD * B * E^4 * I * N * U4_GK(K) * 1e-3
End

Function U4_Qa(xx)							// Tanaka-Kitamura energy-spread function, Qa(0) = 1
	Variable xx
	xx = abs(xx)
	if (xx < 1e-3)
		return 1 + xx^2 / 6
	endif
	return sqrt(2 * xx^2 / (-1 + exp(-2 * xx^2) + sqrt(2 * pi) * xx * erf(sqrt(2) * xx)))
End

Function U4_Qs(xx)							// Tanaka-Kitamura size function, Qs(0) = 2
	Variable xx
	return 2 * U4_Qa(xx / 4)^(2 / 3)
End

// natural photon size (m) and divergence (rad); model 0 = Kim (+TK spread), 1 = Tanaka-Kitamura
Function U4_SigR(lam, L, n, Np, sigE, model)
	Variable lam, L, n, Np, sigE, model
	Variable eps = 2 * pi * n * Np * sigE
	Variable s0 = sqrt(2 * lam * L) / (4 * pi)
	return model == 1 ? s0 * U4_Qs(eps) : s0 * U4_Qs(eps) / 2
End

Function U4_SigRp(lam, L, n, Np, sigE)
	Variable lam, L, n, Np, sigE
	return sqrt(lam / (2 * L)) * U4_Qa(2 * pi * n * Np * sigE)
End

Function U4_SigE(emit, bet, eta, sigE)	// electron rms size (m); bet = beta function
	Variable emit, bet, eta, sigE
	return sqrt(emit * bet + (eta * sigE)^2)
End

Function U4_SigEp(emit, bet)				// electron rms divergence (rad)
	Variable emit, bet
	return sqrt(emit / bet)
End

Function U4_PhErr(n, degRMS)				// intensity reduction by rms phase error
	Variable n, degRMS
	return exp(-(n * degRMS * pi / 180)^2)
End

Function U4_Ec(E, B)						// critical energy (keV)
	Variable E, B
	return U4_CEC * E^2 * B
End

Function U4_EstBMField(E)					// empirical BM field from ring energy (Lightsources2018 fit)
	Variable E
	Variable C = 205.687 * exp(-0.0056 * (E - 0.204)^2 + 0.31 * (E - 0.204)) - 196.846
	return 3.33564 * E / (C / (2 * pi * 4.5))
End

Function U4_K53(tt)						// integrand for G1
	Variable tt
	return BesselK(5 / 3, tt)
End

Function U4_BuildK53Table()				// ln(y) -> ln(int_y^inf K5/3), 4000 points, 1e-7 < y < 80
	DFREF saveDF = GetDataFolderDFR()
	U4_InitFolders()
	SetDataFolder $ksPkg
	Variable npt = 4000, i
	Make/O/D/N=(npt) K53_lny, K53_lnI
	K53_lny = ln(1e-7) + (ln(80) - ln(1e-7)) * p / (npt - 1)
	Variable acc = sqrt(pi / (2 * 80)) * exp(-80) * (1 + 55 / (72 * 80))
	K53_lnI[npt - 1] = ln(acc)
	for (i = npt - 2; i >= 0; i -= 1)
		acc += Integrate1D(U4_K53, exp(K53_lny[i]), exp(K53_lny[i + 1]), 2)
		K53_lnI[i] = ln(acc)
	endfor
	SetDataFolder saveDF
End

Function U4_IntK53(yy)						// int_y^inf K5/3(t) dt
	Variable yy
	if (!WaveExists($(ksPkg + ":K53_lnI")))
		U4_BuildK53Table()
	endif
	WAVE ly = $(ksPkg + ":K53_lny")
	WAVE li = $(ksPkg + ":K53_lnI")
	if (yy > 80)
		return sqrt(pi / (2 * yy)) * exp(-yy) * (1 + 55 / (72 * yy))
	endif
	return exp(interp(ln(max(yy, 1e-7)), ly, li))
End

Function U4_G1(yy)							// G1(y) = y int_y^inf K5/3
	Variable yy
	return yy * U4_IntK53(yy)
End

Function U4_H2(yy)							// H2(y) = y^2 K2/3(y/2)^2
	Variable yy
	return yy^2 * BesselK(2 / 3, yy / 2)^2
End

Function U4_BMFlux(E, I, B, eph)			// BM flux per mrad (ph/s/mrad/0.1%bw)
	Variable E, I, B, eph
	return U4_CBMF * E * I * U4_G1(eph / U4_Ec(E, B))
End

Function U4_BMAFD(E, I, B, eph)			// BM on-axis AFD (ph/s/mrad^2/0.1%bw)
	Variable E, I, B, eph
	return U4_CBMA * E^2 * I * U4_H2(eph / U4_Ec(E, B))
End

Function U4_FanAngle(K, E)					// full horizontal fan angle (mrad)
	Variable K, E
	return 2 * sqrt(1 + K^2) / U4_Gamma(E) * 1e3
End

// magnet field model: mtype 1..7 exponential presets, 8 custom (a,b,c), 9 Halbach, 10 SCU Kim
Function U4_FieldModel(mtype, gap, lu, a, b, c, Br, Mb, hr, fill, glmin, glmax)
	Variable mtype, gap, lu, a, b, c, Br, Mb, hr, fill, glmin, glmax
	Variable gl = gap / lu
	if (!(gl > glmin && gl < glmax))
		return NaN
	endif
	if (mtype == 9)
		return 2 * Br * sin(fill * pi / Mb) / (pi / Mb) * (1 - exp(-2 * pi * hr)) * exp(-pi * gl)
	elseif (mtype == 10)
		return (0.28052 + 0.05798 * lu - 0.0009 * lu^2 + 5.1e-6 * lu^3) * exp(-pi * (gl - 0.5))
	endif
	return a * exp(gl * (b + c * gl))
End

Function U4_GapModel(mtype, Bpk, lu, a, b, c, Br, Mb, hr, fill)	// inverse: gap (mm) for field B
	Variable mtype, Bpk, lu, a, b, c, Br, Mb, hr, fill
	Variable u, r
	if (mtype == 9)
		u = -ln(Bpk / (2 * Br * sin(fill * pi / Mb) / (pi / Mb) * (1 - exp(-2 * pi * hr)))) / pi
	elseif (mtype == 10)
		u = 0.5 - ln(Bpk / (0.28052 + 0.05798 * lu - 0.0009 * lu^2 + 5.1e-6 * lu^3)) / pi
	else
		r = ln(Bpk / a)
		if (abs(c) < 1e-12)
			u = r / b
		else
			u = (-b - sqrt(b^2 + 4 * c * r)) / (2 * c)
		endif
	endif
	return u * lu
End

// all quantities at (lu, K, n) for the beam in s
Function U4_UndPoint(s, lu, K, n, r)
	STRUCT U4Par &s
	Variable lu, K, n
	STRUCT U4Res &r
	Variable lam, R_ph, srp0, sex, sexp, sey, seyp
	r.N = U4_Nper(s.L_id, lu)
	lam = U4_Lambda(lu, K, n, s.E_e, s.pol)
	r.eph = U4_HC / lam * 1e-3
	r.B = U4_BfromK(K, lu)
	r.Fn = U4_Fn(K, n, s.pol)
	r.Qn = U4_Qn(K, n, s.pol)
	r.flux = U4_Flux(r.N, K, n, s.I_e, s.pol)
	r.afd = U4_AFD(r.N, s.E_e, s.I_e, K, n, s.pol)
	R_ph = U4_PhErr(n, s.ph_err)
	r.flux_eff = r.flux * R_ph
	r.sr = U4_SigR(lam, s.L_id, n, r.N, s.sig_E, s.ph_model)
	r.srp = U4_SigRp(lam, s.L_id, n, r.N, s.sig_E)
	srp0 = U4_SigRp(lam, s.L_id, n, r.N, 0)
	sex = U4_SigE(s.emit_x, s.beta_x, s.eta_x, s.sig_E)
	sexp = U4_SigEp(s.emit_x, s.beta_x)
	sey = U4_SigE(s.emit_y, s.beta_y, 0, s.sig_E)
	seyp = U4_SigEp(s.emit_y, s.beta_y)
	r.Sx = sqrt(r.sr^2 + sex^2)
	r.Sy = sqrt(r.sr^2 + sey^2)
	r.Sxp = sqrt(r.srp^2 + sexp^2)
	r.Syp = sqrt(r.srp^2 + seyp^2)
	r.brill = r.flux_eff / (4 * pi^2 * r.Sx * r.Sxp * r.Sy * r.Syp * 1e12)
	r.afd_eff = r.afd * R_ph * srp0^2 / (r.Sxp * r.Syp)
	r.cf_x = lam / (4 * pi) / (r.Sx * r.Sxp)		// coherent fraction: (lam/4pi) / (Sigma Sigma')
	r.cf_y = lam / (4 * pi) / (r.Sy * r.Syp)
	r.cf = r.cf_x * r.cf_y
	r.coh_flux = r.flux_eff * r.cf
	r.ptot = U4_Ptot(s.E_e, r.B, s.L_id, s.I_e, s.pol)
	r.pd = U4_PD(s.E_e, r.B, r.N, s.I_e, K, lu, s.pol)
	// sizes in um, divergences in urad
	r.sr *= 1e6
	r.srp *= 1e6
	r.Sx *= 1e6
	r.Sy *= 1e6
	r.Sxp *= 1e6
	r.Syp *= 1e6
End

Function U4_ResGet(r, key)					// pick one field of U4Res by key
	STRUCT U4Res &r
	String key
	strswitch (key)
		case "eph":
			return r.eph
		case "B":
			return r.B
		case "N":
			return r.N
		case "Fn":
			return r.Fn
		case "Qn":
			return r.Qn
		case "flux":
			return r.flux
		case "flux_eff":
			return r.flux_eff
		case "afd":
			return r.afd
		case "afd_eff":
			return r.afd_eff
		case "brill":
			return r.brill
		case "coh_flux":
			return r.coh_flux
		case "cf":
			return r.cf
		case "cf_x":
			return r.cf_x
		case "cf_y":
			return r.cf_y
		case "sr":
			return r.sr
		case "srp":
			return r.srp
		case "Sx":
			return r.Sx
		case "Sy":
			return r.Sy
		case "Sxp":
			return r.Sxp
		case "Syp":
			return r.Syp
		case "ptot":
			return r.ptot
		case "pd":
			return r.pd
	endswitch
	return NaN
End

//---------------------------------------------------------------------------------------------
// 3. Parameters (globals in root:Packages:U4Opt) and presets
//---------------------------------------------------------------------------------------------
Function U4_InitFolders()
	NewDataFolder/O root:Packages
	NewDataFolder/O $ksPkg
	NewDataFolder/O $ksRes
End

static Function DefVar(name, val)			// create a global only if it does not exist yet
	String name
	Variable val
	NVAR/Z v = $name
	if (!NVAR_Exists(v))
		Variable/G $name = val
	endif
End

static Function DefStr(name, val)
	String name, val
	SVAR/Z sv = $name
	if (!SVAR_Exists(sv))
		String/G $name = val
	endif
End

Function U4_InitGlobals()
	DFREF saveDF = GetDataFolderDFR()
	U4_InitFolders()
	SetDataFolder $ksPkg
	// machine (SPS-II defaults)
	DefVar("E_e", 3); DefVar("I_e", 0.3); DefVar("emit_x", 9.5e-10); DefVar("coupling", 0.01)
	DefVar("beta_x", 9.99); DefVar("beta_y", 1.6); DefVar("eta_x", 0); DefVar("sig_E", 7.7e-4); DefVar("bm_B", 0)
	// device
	DefVar("L_id", 3); DefVar("pol", 0); DefVar("n_har", 7); DefVar("ph_err", 0); DefVar("ph_model", 0)
	DefVar("mag_type", 1); DefVar("mag_a", 2.076); DefVar("mag_b", -3.24); DefVar("mag_c", 0)
	DefVar("Br", 1.38); DefVar("M_blk", 4); DefVar("h_ratio", 0.5); DefVar("fill_f", 1)
	DefVar("gl_min", 0.001); DefVar("gl_max", 1)
	// ranges
	DefVar("lu_min", 15); DefVar("lu_max", 25); DefVar("lu_pnt", 71)
	DefVar("K_min", 1); DefVar("K_max", 3); DefVar("K_pnt", 21)
	DefVar("gap_min", 4); DefVar("gap_max", 10); DefVar("gap_pnt", 4)
	// target device and tuning curves
	DefVar("lu_t", 20); DefVar("K_t", 2); DefVar("K_auto", 1); DefVar("Ktune_min", 0.5); DefVar("tune_pnt", 101)
	DefVar("eph_min", 0.1); DefVar("eph_max", 100)
	// wiggler / field-period map
	DefVar("B_min", 1); DefVar("B_max", 8); DefVar("B_pnt", 100); DefVar("eph_w", 50); DefVar("P_max", 25)
	DefVar("wlen_mode", 0)
	// plot settings
	DefVar("und_q", 1); DefVar("und_style", 1); DefVar("crev", 0); DefVar("gap_curves", 1); DefVar("und_lev", 15)
	DefVar("gap_q", 1); DefVar("tune_q", 1); DefVar("tune_bm", 0); DefVar("tune_keep", 0); DefVar("tune_nkeep", 0)
	DefVar("wig_q", 1); DefVar("wig_extra", 2); DefVar("wig_img", 0); DefVar("wig_gaps", 1)
	DefVar("wig_crev", 0); DefVar("wig_lev", 12); DefStr("wig_ctab", "Rainbow")
	DefVar("tgt_tick", 0); DefVar("tgt_pend", 0); DefVar("tgt_mtick", 0)		// slider throttling state
	DefStr("ctab", "Rainbow"); DefStr("ring", "SPS-II"); DefStr("readout", ""); DefStr("beamInfo", ""); DefStr("id_name", "")
	SetDataFolder saveDF
End

Function U4_LoadPar(s)						// fill the beam/device structure from the globals
	STRUCT U4Par &s
	DFREF d = $ksPkg
	NVAR/SDFR=d E_e, I_e, L_id, emit_x, coupling, beta_x, beta_y, eta_x, sig_E, ph_err, pol, ph_model
	s.E_e = E_e
	s.I_e = I_e
	s.L_id = L_id
	s.emit_x = emit_x
	s.emit_y = emit_x * coupling
	s.beta_x = beta_x
	s.beta_y = beta_y
	s.eta_x = eta_x
	s.sig_E = sig_E
	s.ph_err = ph_err
	s.pol = pol
	s.ph_model = ph_model
End

Function U4_Field(gap, lu)					// field model with the current panel parameters
	Variable gap, lu
	DFREF d = $ksPkg
	NVAR/SDFR=d mag_type, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f, gl_min, gl_max
	return U4_FieldModel(mag_type, gap, lu, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f, gl_min, gl_max)
End

Function U4_GapFromField(B, lu)
	Variable B, lu
	DFREF d = $ksPkg
	NVAR/SDFR=d mag_type, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f
	return U4_GapModel(mag_type, B, lu, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f)
End

Function U4_TargetK()						// K of the target device (from field at min gap if K_auto)
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, K_t, K_auto, gap_min
	NVAR/SDFR=d mag_type, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f
	Variable K
	if (K_auto)
		// field model extrapolated outside gl_min..gl_max, so K follows the minimum-gap line
		// instead of keeping an old value (see U4_TargetExtrap)
		K = U4_KfromB(U4_FieldModel(mag_type, gap_min, lu_t, mag_a, mag_b, mag_c, Br, M_blk, h_ratio, fill_f, -inf, inf), lu_t)
		if (numtype(K) == 0 && K != K_t)		// write only on change (K_t is shown by a control)
			K_t = K
		endif
	endif
	return K_t
End

Function U4_TargetExtrap()					// 1 if the target K comes from the extrapolated field model
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, K_auto, gap_min, gl_min, gl_max
	Variable gl = gap_min / lu_t
	return K_auto && !(gl > gl_min && gl < gl_max)
End

Function U4_SetMagnet(mtype)				// select a magnet model; exponential presets load a,b,c
	Variable mtype
	DFREF d = $ksPkg
	NVAR/SDFR=d mag_type, mag_a, mag_b, mag_c
	mag_type = mtype
	if (mtype <= 7)
		mag_a = str2num(StringFromList(mtype - 1, ksMagA))
		mag_b = str2num(StringFromList(mtype - 1, ksMagB))
		mag_c = str2num(StringFromList(mtype - 1, ksMagC))
	endif
End

Function U4_ApplyRing(name)
	String name
	DFREF d = $ksPkg
	NVAR/SDFR=d E_e, I_e, emit_x, coupling, beta_x, beta_y, eta_x, sig_E
	SVAR/SDFR=d ring
	strswitch (name)
		case "SPS-II":
			E_e = 3; I_e = 0.30; emit_x = 9.5e-10; coupling = 0.01; beta_x = 9.99; beta_y = 1.6; eta_x = 0; sig_E = 7.7e-4
			break
		case "SPring-8":
			E_e = 8; I_e = 0.10; emit_x = 2.395e-9; coupling = 0.002; beta_x = 31.2; beta_y = 5; eta_x = 0.146; sig_E = 1.1e-3
			break
		case "SPS-I":
			E_e = 1.2; I_e = 0.15; emit_x = 5.516e-8; coupling = 0.0678; beta_x = 31.2; beta_y = 3.884; eta_x = 0; sig_E = 1e-4
			break
		default:
			return 0
	endswitch
	ring = name
End

Function U4_ApplyID(name)
	String name
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, gap_min, M_blk, Br, h_ratio, fill_f, K_auto, pol, n_har, lu_min, lu_max
	Variable span
	K_auto = 1
	pol = 0				// all presets are planar except APPLE-II
	strswitch (name)
		case "PPM32":
			U4_SetMagnet(1); lu_t = 32; gap_min = 8
			break
		case "PPM60":
			U4_SetMagnet(1); lu_t = 60; gap_min = 25.6
			break
		case "PPM62":
			U4_SetMagnet(1); lu_t = 62; gap_min = 8
			break
		case "HYB19":
			U4_SetMagnet(2); lu_t = 19; gap_min = 5.2
			break
		case "HYB20":
			U4_SetMagnet(2); lu_t = 20; gap_min = 5.2
			break
		case "HYB52":
			U4_SetMagnet(2); lu_t = 52; gap_min = 7
			break
		case "MMM10":
			U4_SetMagnet(9); lu_t = 10; gap_min = 4.2; M_blk = 2; Br = 1.24; h_ratio = 0.5; fill_f = 2 / 3
			break
		case "MMM8":
			U4_SetMagnet(9); lu_t = 8; gap_min = 3.2; M_blk = 2; Br = 1.24; h_ratio = 0.5; fill_f = 2 / 3
			break
		case "MMM6":
			U4_SetMagnet(9); lu_t = 6; gap_min = 2.2; M_blk = 2; Br = 1.24; h_ratio = 0.5; fill_f = 2 / 3
			break
		case "MMM4":
			U4_SetMagnet(9); lu_t = 4; gap_min = 1.6; M_blk = 2; Br = 1.24; h_ratio = 0.5; fill_f = 2 / 3
			break
		case "APPLE-II (helical)":		// Halbach PPM with Br = 0.62 T, helical mode (APS LS-313)
			U4_SetMagnet(9); M_blk = 4; Br = 0.62; h_ratio = 0.5; fill_f = 1; pol = 1; n_har = 1
			break
		default:
			return 0
	endswitch
	SVAR/SDFR=d id_name
	id_name = name
	if (lu_t < lu_min || lu_t > lu_max)		// keep the target inside the period range
		span = max(lu_max - lu_min, 4)
		lu_min = max(0.5, lu_t - span / 2)
		lu_max = lu_t + span / 2
	endif
End

//---------------------------------------------------------------------------------------------
// 4. Calculation layer (waves in root:U4Opt)
//---------------------------------------------------------------------------------------------
Function U4_CalcUndMap()					// all undulator quantities on the (period, K) grid
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_min, lu_max, lu_pnt, K_min, K_max, K_pnt, n_har, pol
	STRUCT U4Par par
	STRUCT U4Res res
	U4_LoadPar(par)
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Variable nk = ItemsInList(ksUndKeys), i, j, k, lu, Kv, n = (pol == 1) ? 1 : n_har
	String key
	for (k = 0; k < nk; k += 1)
		key = StringFromList(k, ksUndKeys)
		Make/O/D/N=(lu_pnt, K_pnt) $("UM_" + key)
		WAVE w = $("UM_" + key)
		SetScale/I x, lu_min, lu_max, "mm", w
		SetScale/I y, K_min, K_max, "", w
	endfor
	for (i = 0; i < lu_pnt; i += 1)
		lu = lu_min + (lu_max - lu_min) * i / (lu_pnt - 1)
		for (j = 0; j < K_pnt; j += 1)
			Kv = K_min + (K_max - K_min) * j / (K_pnt - 1)
			U4_UndPoint(par, lu, Kv, n, res)
			for (k = 0; k < nk; k += 1)
				key = StringFromList(k, ksUndKeys)
				WAVE wv = $("UM_" + key)
				wv[i][j] = U4_ResGet(res, key)
			endfor
		endfor
	endfor
	SetDataFolder saveDF
End

Function U4_CalcGapCurves()				// K(lu) and B(lu) at each gap; gap map 2D
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_min, lu_max, lu_pnt, gap_min, gap_max, gap_pnt
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Variable i, gp, ng = max(gap_pnt, 21)
	KillWaves/Z GC_gaps
	Make/O/D/N=(gap_pnt) GC_gaps
	for (i = 0; i < gap_pnt; i += 1)
		gp = gap_pnt > 1 ? gap_min + (gap_max - gap_min) * i / (gap_pnt - 1) : gap_min
		GC_gaps[i] = gp
		Make/O/D/N=(lu_pnt) $("GC_B_g" + num2str(i)), $("GC_K_g" + num2str(i))
		WAVE wB = $("GC_B_g" + num2str(i))
		WAVE wK = $("GC_K_g" + num2str(i))
		SetScale/I x, lu_min, lu_max, "mm", wB, wK
		wB = U4_Field(gp, x)
		wK = U4_KfromB(wB, x)
	endfor
	Make/O/D/N=(lu_pnt, ng) GM_K, GM_B, GM_gl
	SetScale/I x, lu_min, lu_max, "mm", GM_K, GM_B, GM_gl
	SetScale/I y, gap_min, gap_max, "mm", GM_K, GM_B, GM_gl
	GM_gl = y / x
	GM_B = U4_Field(y, x)
	GM_K = U4_KfromB(GM_B, x)
	SetDataFolder saveDF
End

static Function NeedMake(name, npt)			// 1 if wave 'name' (current folder) is missing or has another length
	String name
	Variable npt
	WAVE/Z w = $name
	if (!WaveExists(w))
		return 1
	endif
	return numpnts(w) != npt
End

Function U4_CalcTuning([only, Kin])			// tuning curves of the target device
	String only							// optional key list: fill only these (+ eph), for live updates
	Variable Kin							// optional target K already computed by the caller
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, Ktune_min, tune_pnt, n_har, pol
	STRUCT U4Par par
	STRUCT U4Res res
	U4_LoadPar(par)
	Variable Kt = ParamIsDefault(Kin) ? U4_TargetK() : Kin
	// tune from Ktune_min up to Kt; a low-K device (Kt <= Ktune_min, e.g. MMM) tunes from 0.1*Kt
	Variable Kst = Ktune_min, n, j, k, Kv, nk
	if (Kst >= Kt)
		Kst = 0.1 * Kt
	endif
	String key, ks = RemoveFromList("GK", ksTuneKeys)
	if (!ParamIsDefault(only))
		ks = RemoveFromList("GK", only)
		if (WhichListItem("eph", ks) < 0)
			ks = AddListItem("eph", ks, ";", Inf)
		endif
	endif
	nk = ItemsInList(ks)
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	if (NeedMake("TC_GK", tune_pnt) || NeedMake("TC_K", tune_pnt))
		Make/O/D/N=(tune_pnt) $"TC_GK", $"TC_K"
	endif
	WAVE TC_GK = $"TC_GK"
	WAVE TC_K = $"TC_K"
	SetScale/I x, Kst, Kt, "", TC_GK, TC_K
	TC_K = x
	TC_GK = U4_GK(x)
	for (n = 1; n <= (pol == 1 ? 1 : n_har); n += 2)
		for (k = 0; k < nk; k += 1)
			key = StringFromList(k, ks)
			if (NeedMake("TC_" + key + "_n" + num2str(n), tune_pnt))
				Make/O/D/N=(tune_pnt) $("TC_" + key + "_n" + num2str(n))		// only when missing: keeps waves in place
			endif
			WAVE w = $("TC_" + key + "_n" + num2str(n))
			SetScale/I x, Kst, Kt, "", w
		endfor
		for (j = 0; j < tune_pnt; j += 1)
			Kv = Kst + (Kt - Kst) * j / (tune_pnt - 1)
			U4_UndPoint(par, lu_t, Kv, n, res)
			for (k = 0; k < nk; k += 1)
				key = StringFromList(k, ks)
				WAVE wv = $("TC_" + key + "_n" + num2str(n))
				wv[j] = U4_ResGet(res, key)
			endfor
		endfor
	endfor
	SetDataFolder saveDF
End

Function U4_CalcBMSpectra()				// BM and multipole-wiggler (= target device) spectra
	DFREF d = $ksPkg
	NVAR/SDFR=d E_e, I_e, bm_B, eph_min, eph_max, lu_t, L_id, emit_x, coupling, beta_x, beta_y, eta_x, sig_E
	Variable npt = 400
	Variable Bbm = bm_B > 0 ? bm_B : U4_EstBMField(E_e)
	Variable Bw = U4_BfromK(U4_TargetK(), lu_t), Nw = U4_Nper(L_id, lu_t)
	Variable sx = U4_SigE(emit_x, beta_x, eta_x, sig_E) * 1e6, sy = U4_SigE(emit_x * coupling, beta_y, 0, 0) * 1e6
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Make/O/D/N=(npt) BM_eph, BM_flux, BM_afd, BM_brill, MPW_flux, MPW_afd, MPW_brill
	BM_eph = eph_min * (eph_max / eph_min)^(p / (npt - 1))
	BM_flux = U4_BMFlux(E_e, I_e, Bbm, BM_eph[p])
	BM_afd = U4_BMAFD(E_e, I_e, Bbm, BM_eph[p])
	BM_brill = BM_afd / (2 * pi * sx * sy * 1e-6)			// rough: electron sizes only
	MPW_flux = 2 * Nw * U4_BMFlux(E_e, I_e, Bw, BM_eph[p])
	MPW_afd = 2 * Nw * U4_BMAFD(E_e, I_e, Bw, BM_eph[p])
	MPW_brill = MPW_afd / (2 * pi * sx * sy * 1e-6)
	Note/K BM_flux, "B_bm=" + num2str(Bbm) + ";B_w=" + num2str(Bw) + ";N_w=" + num2str(Nw)
	SetDataFolder saveDF
End

Function U4_CalcWigMap()					// field-period map at photon energy eph_w
	DFREF d = $ksPkg
	NVAR/SDFR=d E_e, I_e, L_id, lu_min, lu_max, lu_pnt, B_min, B_max, B_pnt, eph_w, P_max, wlen_mode, pol, ph_err
	STRUCT U4Par par
	STRUCT U4Res res
	U4_LoadPar(par)
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Make/O/D/N=(lu_pnt, B_pnt) WM_K, WM_ppm, WM_fan, WM_w_flux_pmax, WM_w_afd_pmax, WM_w_afd, WM_u_flux, WM_u_afd, WM_u_brill
	Make/O/D/N=(lu_pnt, B_pnt) WM_u_n, WM_u_K, WM_length, WM_Np, WM_p_tot, WM_pd
	SetScale/I x, lu_min, lu_max, "mm", WM_K, WM_ppm, WM_fan, WM_w_flux_pmax, WM_w_afd_pmax, WM_w_afd, WM_u_flux, WM_u_afd, WM_u_brill
	SetScale/I x, lu_min, lu_max, "mm", WM_u_n, WM_u_K, WM_length, WM_Np, WM_p_tot, WM_pd
	SetScale/I y, B_min, B_max, "T", WM_K, WM_ppm, WM_fan, WM_w_flux_pmax, WM_w_afd_pmax, WM_w_afd, WM_u_flux, WM_u_afd, WM_u_brill
	SetScale/I y, B_min, B_max, "T", WM_u_n, WM_u_K, WM_length, WM_Np, WM_p_tot, WM_pd
	Variable i, j, n, lu, B, K, Lp, Np, Nf, Kn, f, bestf, bestn, bestK, nmax = (pol == 1) ? 1 : 301
	for (i = 0; i < lu_pnt; i += 1)
		lu = lu_min + (lu_max - lu_min) * i / (lu_pnt - 1)
		Nf = U4_Nper(L_id, lu)
		for (j = 0; j < B_pnt; j += 1)
			B = B_min + (B_max - B_min) * j / (B_pnt - 1)
			K = U4_KfromB(B, lu)
			WM_K[i][j] = K
			WM_ppm[i][j] = U4_Ptot(E_e, B, 1, I_e, 0)
			WM_fan[i][j] = U4_FanAngle(K, E_e)
			Lp = P_max / WM_ppm[i][j]
			Np = Lp * 1e3 / lu
			WM_w_flux_pmax[i][j] = 2 * Np * U4_BMFlux(E_e, I_e, B, eph_w)
			WM_w_afd_pmax[i][j] = 2 * Np * U4_BMAFD(E_e, I_e, B, eph_w)
			WM_w_afd[i][j] = 2 * Nf * U4_BMAFD(E_e, I_e, B, eph_w)
			// undulator: best odd harmonic tuned to eph_w with K_n <= K(B)
			bestf = 0
			bestn = NaN
			bestK = NaN
			for (n = 1; n <= nmax; n += 2)
				if (U4_Eph(lu, K, n, E_e, pol) > eph_w)
					break		// harmonic n (and higher) cannot come down to eph_w
				endif
				Kn = U4_KforE(eph_w, lu, n, E_e, pol)
				if (numtype(Kn) == 0 && Kn <= K && Kn > 1e-3)
					f = U4_Flux(Nf, Kn, n, I_e, pol) * U4_PhErr(n, ph_err)
					if (f > bestf)
						bestf = f
						bestn = n
						bestK = Kn
					endif
				endif
			endfor
			WM_u_n[i][j] = bestn
			WM_u_K[i][j] = bestK
			if (numtype(bestn) == 0)
				U4_UndPoint(par, lu, bestK, bestn, res)
				WM_u_flux[i][j] = res.flux_eff
				WM_u_afd[i][j] = res.afd * U4_PhErr(bestn, ph_err)
				WM_u_brill[i][j] = res.brill
			else
				WM_u_flux[i][j] = NaN
				WM_u_afd[i][j] = NaN
				WM_u_brill[i][j] = NaN
			endif
			if (wlen_mode == 0)
				WM_length[i][j] = Lp
				WM_Np[i][j] = Np
			else
				WM_length[i][j] = L_id
				WM_Np[i][j] = Nf
			endif
			WM_p_tot[i][j] = WM_ppm[i][j] * WM_length[i][j]
			WM_pd[i][j] = U4_PD(E_e, B, WM_Np[i][j], I_e, K, lu, 0)
		endfor
	endfor
	SetDataFolder saveDF
	U4_CalcGapCurves()
End

Function U4_CalcPhaseErr()					// I/I0 = exp(-(n sigma_phi)^2), n = 1..15, 0..20 deg
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Make/O/D/N=(8, 201) PE_map
	SetScale/P x, 1, 2, "", PE_map
	SetScale/I y, 0, 20, "deg", PE_map
	PE_map = U4_PhErr(x, y)
	SetDataFolder saveDF
End

//---------------------------------------------------------------------------------------------
// 5. Plot layer
//---------------------------------------------------------------------------------------------
static Function/S InfoLine()
	DFREF d = $ksPkg
	NVAR/SDFR=d E_e, I_e, L_id, pol
	return num2str(E_e) + " GeV, " + num2str(I_e * 1000) + " mA, L = " + num2str(L_id) + " m, " + SelectString(pol, "planar", "helical")
End

static Function NewGraph(win, slot)		// (re)create a graph window at a fixed slot
	String win
	Variable slot
	Variable x0 = 440 + 30 * slot, y0 = 40 + 25 * slot
	if (WinType(win) != 0)
		GetWindow $win wsize
		x0 = V_left
		y0 = V_top
		KillWindow/Z $win
	endif
	Display/K=1/N=$win/W=(x0, y0, x0 + 560, y0 + 400)
End

static Function StyleGraph(win)			// call after the first trace/contour/image is on the graph
	String win
	ModifyGraph/W=$win mirror=2, minor=1, grid=1, gridStyle=3, gridRGB=(48059,48059,48059)
End

static Function/S Fmt(v, f)				// formatted number (num2str with format needs Igor 9)
	Variable v
	String f
	String out
	sprintf out, f, v
	return out
End

static Function AppendGapCurves(win, kind)	// kind 0: K vs period, 1: B vs period
	String win
	Variable kind
	DFREF d = $ksPkg
	NVAR/SDFR=d gap_pnt, lu_min, lu_max
	WAVE gaps = $(ksRes + ":GC_gaps")
	Variable i
	String nm
	for (i = 0; i < gap_pnt; i += 1)
		nm = SelectString(kind, "GC_K_g", "GC_B_g") + num2str(i)
		WAVE w = $(ksRes + ":" + nm)
		AppendToGraph/W=$win w
		ModifyGraph/W=$win lsize($nm)=1.5, rgb($nm)=(0,16019,65535)
		Tag/W=$win/C/N=$("tg" + num2str(i))/F=0/B=1/A=LB/X=1/Y=1/L=0 $nm, lu_max - (lu_max - lu_min) / 12, num2str(gaps[i]) + " mm"
	endfor
End

static Function AppendTarget(win, Kt)
	String win
	Variable Kt
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Make/O/D/N=1 TGT_lu = lu_t, TGT_K = Kt
	AppendToGraph/W=$win TGT_K vs TGT_lu
	ModifyGraph/W=$win mode(TGT_K)=3, marker(TGT_K)=19, msize(TGT_K)=6, rgb(TGT_K)=(65535,16385,55749)
	SetDataFolder saveDF
End

static Function AppendTargetB(win)		// target device on the field-period map: (period, peak field)
	String win
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t
	Variable Bt = U4_BfromK(U4_TargetK(), lu_t)
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Make/O/D/N=1 TGT_luB = lu_t, TGT_B = Bt
	AppendToGraph/W=$win TGT_B vs TGT_luB
	ModifyGraph/W=$win mode(TGT_B)=3, marker(TGT_B)=19, msize(TGT_B)=6, rgb(TGT_B)=(65535,16385,55749)
	SetDataFolder saveDF
End

static Function DisplayMap(win, src, isLog, style, nlev, ct, rev)	// contour (style 1) or image (2) of src
	String win
	WAVE src
	Variable isLog, style, nlev
	String ct								// colour table name
	Variable rev							// 1 = reversed colour table
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	Duplicate/O src, $(win + "_z")
	WAVE wz = $(win + "_z")
	if (isLog)
		wz = src[p][q] > 0 ? log(src[p][q]) : NaN
	endif
	SetDataFolder saveDF
	String zn = NameOfWave(wz)
	if (style == 2)
		AppendImage/W=$win wz
		ModifyImage/W=$win $zn ctab={*,*,$ct,rev}
		ColorScale/W=$win/C/N=cs/F=0/A=RC/X=-18 image=$zn
	else
		AppendMatrixContour/W=$win wz
		ModifyContour/W=$win $zn ctabLines={*,*,$ct,rev}, autoLevels={*,*,nlev}
		ColorScale/W=$win/C/N=cs/F=0/A=RC/X=-18 contour=$zn
	endif
	ModifyGraph/W=$win margin(right)=90
	StyleGraph(win)
End

Function U4_PlotUndMap()					// K-period map of the selected quantity
	DFREF d = $ksPkg
	NVAR/SDFR=d und_q, und_style, gap_curves, und_lev, lu_min, lu_max, K_min, K_max, n_har, pol
	U4_CalcUndMap()
	U4_CalcGapCurves()
	String key = StringFromList(und_q - 1, ksUndKeys), lbl = StringFromList(und_q - 1, ksUndLabels)
	Variable isLog = str2num(StringFromList(und_q - 1, ksUndLog))
	String win = "U4_UndMap"
	NewGraph(win, 0)
	WAVE w = $(ksRes + ":UM_" + key)
	SVAR/SDFR=d ctab
	NVAR/SDFR=d crev
	DisplayMap(win, w, isLog, und_style, und_lev, ctab, crev)
	if (gap_curves)
		AppendGapCurves(win, 0)
	endif
	AppendTarget(win, U4_TargetK())
	SetAxis/W=$win left K_min, K_max
	SetAxis/W=$win bottom lu_min, lu_max
	Label/W=$win left "K"
	Label/W=$win bottom "Period (mm)"
	TextBox/W=$win/C/N=info/F=0/A=LT/X=1/Y=1 lbl + SelectString(isLog, "", ", colour scale log10") + "\r" + InfoLine() + ", harmonic " + num2str(pol == 1 ? 1 : n_har)
End

Function U4_PlotGapMap()
	DFREF d = $ksPkg
	NVAR/SDFR=d gap_q, lu_min, lu_max, gap_min, gap_max
	U4_CalcGapCurves()
	String key = StringFromList(gap_q - 1, "K;B;gl"), lbl = StringFromList(gap_q - 1, "K;Peak field (T);Gap / period")
	String win = "U4_GapMap"
	NewGraph(win, 1)
	WAVE w = $(ksRes + ":GM_" + key)
	SVAR/SDFR=d ctab
	NVAR/SDFR=d crev
	DisplayMap(win, w, 0, 1, 21, ctab, crev)
	SetAxis/W=$win left gap_min, gap_max
	SetAxis/W=$win bottom lu_min, lu_max
	Label/W=$win left "Gap (mm)"
	Label/W=$win bottom "Period (mm)"
	TextBox/W=$win/C/N=info/F=0/A=LT/X=1/Y=1 lbl + "\r" + StringFromList(NumVarOrDefault(ksPkg + ":mag_type", 1) - 1, ksMagnets)
End

Function U4_PlotTuning()					// tuning curves vs photon energy (or vs K)
	DFREF d = $ksPkg
	NVAR/SDFR=d tune_q, tune_bm, tune_keep, tune_nkeep, n_har, pol, lu_t, eph_min, eph_max
	U4_CalcTuning()
	String key = StringFromList(tune_q - 1, ksTuneKeys), lbl = StringFromList(tune_q - 1, ksTuneLabels)
	Variable vsK = WhichListItem(key, "Fn;Qn;GK;eph") >= 0
	Variable isLog = WhichListItem(key, "flux;flux_eff;afd;afd_eff;brill;coh_flux") >= 0
	String win = "U4_Tuning", nm, xn, suf
	Variable n, xatt
	if (tune_keep && WinType(win) == 1)
		tune_nkeep += 1
		suf = "_k" + num2str(tune_nkeep)
	else
		NewGraph(win, 2)
		tune_nkeep = 0
		suf = ""
	endif
	DFREF saveDF = GetDataFolderDFR()
	SetDataFolder $ksRes
	if (cmpstr(key, "GK") == 0)
		Duplicate/O $("TC_GK"), $("TC_GK" + suf)
		AppendToGraph/W=$win $("TC_GK" + suf)
	else
		for (n = 1; n <= (pol == 1 ? 1 : n_har); n += 2)
			nm = "TC_" + key + "_n" + num2str(n)
			xn = "TC_eph_n" + num2str(n)
			if (strlen(suf))
				Duplicate/O $nm, $(nm + suf)
				Duplicate/O $xn, $(xn + suf)
			endif
			if (vsK)
				AppendToGraph/W=$win $(nm + suf)
			else
				AppendToGraph/W=$win $(nm + suf) vs $(xn + suf)
			endif
			ModifyGraph/W=$win lsize($(nm + suf))=1.5
			WAVE wt = $(nm + suf)
			xatt = pnt2x(wt, numpnts(wt) - 1)		// attach in the Y wave's own x (K) scaling
			Tag/W=$win/C/N=$("h" + num2str(n) + suf)/F=0/B=1/A=LB/L=0 $(nm + suf), xatt, num2str(n)
		endfor
	endif
	SetDataFolder saveDF
	if (strlen(suf) == 0)
		U4_SetColors(win)
		if (tune_bm && WhichListItem(key, "flux;flux_eff;afd;afd_eff;brill") >= 0)
			U4_CalcBMSpectra()
			String bk = SelectString(WhichListItem(key, "flux;flux_eff") >= 0, SelectString(cmpstr(key, "brill") == 0, "afd", "brill"), "flux")
			String bn = "BM_" + bk, mn = "MPW_" + bk
			WAVE bx = $(ksRes + ":BM_eph")
			WAVE bb = $(ksRes + ":" + bn)
			WAVE bw = $(ksRes + ":" + mn)
			AppendToGraph/W=$win bb, bw vs bx
			ModifyGraph/W=$win lstyle($bn)=2, rgb($bn)=(0,0,0), lstyle($mn)=1, rgb($mn)=(0,0,0)
			Tag/W=$win/C/N=tbm/F=0/A=LB/L=0 $bn, 100, "BM" + SelectString(cmpstr(bk, "flux") == 0, "", " (per mrad)")
			Tag/W=$win/C/N=tmpw/F=0/A=LB/L=0 $mn, 200, "MPW" + SelectString(cmpstr(bk, "flux") == 0, "", " (per mrad)")
		endif
		if (!vsK)
			ModifyGraph/W=$win log(bottom)=1
			SetAxis/W=$win bottom eph_min, eph_max
			Label/W=$win bottom "Photon energy (keV)"
			U4_AppendEdges(win)
		else
			Label/W=$win bottom "K"
		endif
		if (isLog)
			ModifyGraph/W=$win log(left)=1
		endif
		Label/W=$win left lbl
		StyleGraph(win)
		TextBox/W=$win/C/N=info/F=0/A=LB/X=1/Y=1 lbl + "\r" + InfoLine() + ", period " + num2str(lu_t) + " mm, max K " + Fmt(U4_TargetK(), "%.3f")
	endif
End

Function U4_AppendEdges(win)				// legacy option: XAS_edges.txt loaded as waves Element, K_x/K_y, L3_x/L3_y, M5_x/M5_y in root:
	String win
	WAVE/Z/T el = root:Element
	if (!WaveExists(el))
		return 0
	endif
	String sets = "K;L3;M5", nm
	Variable i
	for (i = 0; i < 3; i += 1)
		nm = StringFromList(i, sets)
		WAVE/Z wx = $("root:" + nm + "_x")
		WAVE/Z wy = $("root:" + nm + "_y")
		if (WaveExists(wx) && WaveExists(wy))
			AppendToGraph/R/W=$win wy vs wx
			String yn = nm + "_y"
			ModifyGraph/W=$win mode($yn)=3, rgb($yn)=(34952,34952,34952), textMarker($yn)={el,"default",0,0,5,0.00,0.00}
			ModifyGraph/W=$win tick(right)=3, noLabel(right)=1
		endif
	endfor
End

Function U4_PlotWigMap([noCalc])			// field-period map (wiggler / undulator at eph_w)
	Variable noCalc						// 1 = only re-draw (style change), keep the computed waves
	DFREF d = $ksPkg
	NVAR/SDFR=d wig_q, wig_extra, wig_img, wig_gaps, lu_min, lu_max, B_min, B_max, eph_w, P_max, L_id
	NVAR/SDFR=d wig_crev, wig_lev
	SVAR/SDFR=d wig_ctab
	if (ParamIsDefault(noCalc) || !noCalc || !WaveExists($(ksRes + ":WM_u_n")))
		U4_CalcWigMap()
	endif
	String key = StringFromList(wig_q - 1, ksWigKeys), lbl = StringFromList(wig_q - 1, ksWigLabels)
	String win = "U4_WigMap"
	NewGraph(win, 3)
	WAVE w = $(ksRes + ":WM_" + key)
	DisplayMap(win, w, 1, wig_img ? 2 : 1, wig_lev, wig_ctab, wig_crev)
	String ek = StringFromList(wig_extra - 1, ksWigExtraKeys)
	if (cmpstr(ek, "none") != 0)
		String en = "WM_" + ek
		WAVE we = $(ksRes + ":" + en)
		AppendMatrixContour/W=$win we
		ModifyContour/W=$win $en rgbLines=(43690,43690,43690), autoLevels={*,*,6}, labelFStyle=2
		if (cmpstr(ek, "u_n") == 0)
			ModifyContour/W=$win $en manLevels={1,2,21}
		endif
	endif
	if (wig_gaps)
		AppendGapCurves(win, 1)
	endif
	AppendTargetB(win)
	SetAxis/W=$win left B_min, B_max
	SetAxis/W=$win bottom lu_min, lu_max
	Label/W=$win left "Peak field (T)"
	Label/W=$win bottom "Period (mm)"
	String lim = SelectString(StringMatch(key, "*pmax"), "L = " + num2str(L_id) + " m", "P <= " + num2str(P_max) + " kW")
	TextBox/W=$win/C/N=info/F=0/A=LT/X=1/Y=1 lbl + "\r" + InfoLine() + ", " + num2str(eph_w) + " keV, " + lim
End

Function U4_PlotPhaseErr()
	U4_CalcPhaseErr()
	String win = "U4_PhaseErr"
	NewGraph(win, 4)
	WAVE w = $(ksRes + ":PE_map")
	AppendMatrixContour/W=$win w
	ModifyContour/W=$win PE_map autoLevels={*,*,11}
	StyleGraph(win)
	ModifyGraph/W=$win manTick(bottom)={1,2,0,0}, manMinor(bottom)={0,0}
	Label/W=$win left "RMS phase error (deg)"
	Label/W=$win bottom "Harmonic number"
	TextBox/W=$win/C/N=info/F=0/A=LT/X=1/Y=1 "I/I0 = exp(-(n sigma_phi)^2), sigma_phi = rms phase error"
End

Function U4_SetColors(win)					// 10-colour cycle for traces
	String win
	String trl = TraceNameList(win, ";", 1), item
	Variable i, k
	Make/FREE c = {{0,52428,1,39321,29524,1,39321,52428,1,0},{16019,34958,52428,39319,1,34817,1,4958,39321,0},{65535,1,1,1,58982,52428,15729,1,19939,0}}
	for (i = 0; i < ItemsInList(trl); i += 1)
		item = StringFromList(i, trl)
		k = mod(i, 10)
		ModifyGraph/W=$win rgb($item)=(c[k][0], c[k][1], c[k][2])
	endfor
End

Function U4_PrintSummary()					// target device summary in the history window
	U4_InitGlobals()
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, K_auto, gap_min, n_har, pol, E_e, I_e, L_id
	STRUCT U4Par par
	STRUCT U4Res res
	U4_LoadPar(par)
	Variable Kt = U4_TargetK(), B = U4_BfromK(Kt, lu_t), n
	printf "U4Opt target: %s, period %g mm, K = %.4f, B = %.4f T, gap = %.3f mm, N = %d\r", InfoLine(), lu_t, Kt, B, (K_auto ? U4_GapFromField(B, lu_t) : gap_min), U4_Nper(L_id, lu_t)
	printf "  total power %.3f kW, on-axis power density %.3f kW/mrad2, critical energy %.3f keV\r", U4_Ptot(E_e, B, L_id, I_e, pol), U4_PD(E_e, B, U4_Nper(L_id, lu_t), I_e, Kt, lu_t, pol), U4_Ec(E_e, B)
	printf "  n   E(keV)     Flux       AFD        Brilliance  CF       Coh.flux\r"
	for (n = 1; n <= (pol == 1 ? 1 : n_har); n += 2)
		U4_UndPoint(par, lu_t, Kt, n, res)
		printf "  %-3d %-9.4f  %.3e  %.3e  %.3e   %.4f   %.3e\r", n, res.eph, res.flux, res.afd, res.brill, res.cf, res.coh_flux
	endfor
End

//---------------------------------------------------------------------------------------------
// 6. Panel and control procedures
//---------------------------------------------------------------------------------------------
Function/S U4_UndLabelList()
	return ksUndLabels
End
Function/S U4_TuneLabelList()
	return ksTuneLabels
End
Function/S U4_WigLabelList()
	return ksWigLabels
End
Function/S U4_WigExtraList()
	return ksWigExtraLabels
End
Function/S U4_MagnetList()
	return ksMagnets
End
Function/S U4_RingList()
	return " ;" + ksRings
End
Function/S U4_IDList()
	return " ;" + ksIDs
End

static Function SV(name, var, xx, yy, title, lo, hi, inc, fmt)	// SetVariable bound to a global
	String name, var
	Variable xx, yy
	String title
	Variable lo, hi, inc
	String fmt
	SetVariable $name, win=U4OptPanel, pos={xx, yy}, size={195, 18}, bodyWidth=75, title=title
	SetVariable $name, win=U4OptPanel, limits={lo, hi, inc}, proc=U4_SVProc
	Execute/Q "SetVariable " + name + ", win=U4OptPanel, value=" + ksPkg + ":" + var
	if (strlen(fmt))
		SetVariable $name, win=U4OptPanel, format=fmt
	endif
End

static Function PM(name, xx, yy, title, listFunc, sel)		// PopupMenu with a list function
	String name
	Variable xx, yy
	String title, listFunc
	Variable sel
	String cmd
	sprintf cmd, "PopupMenu %s, win=U4OptPanel, pos={%d,%d}, title=\"%s\", mode=%d, value=%s, proc=U4_PopProc", name, xx, yy, title, sel, listFunc
	Execute/Q cmd
End

static Function CB(name, xx, yy, title, var)
	String name
	Variable xx, yy
	String title, var
	CheckBox $name, win=U4OptPanel, pos={xx, yy}, title=title, proc=U4_CBProc
	Execute/Q "CheckBox " + name + ", win=U4OptPanel, variable=" + ksPkg + ":" + var
End

static Function BT(name, xx, yy, wd, title)
	String name
	Variable xx, yy, wd
	String title
	Button $name, win=U4OptPanel, pos={xx, yy}, size={wd, 20}, title=title, proc=U4_BtnProc
End

Function U4_Panel()
	U4_InitGlobals()
	if (WinType(ksPanel) == 7)
		DoWindow/F U4OptPanel
		return 0
	endif
	DFREF d = $ksPkg
	NVAR/SDFR=d pol, ph_model, mag_type, und_q, und_style, gap_q, tune_q, wig_q, wig_extra, wlen_mode, lu_min, lu_max
	NewPanel/K=1/N=U4OptPanel/W=(10, 40, 440, 640) as "U4Opt v3.06 - undulator & wiggler"
	TabControl tb, win=U4OptPanel, pos={5, 5}, size={420, 440}, proc=U4_TabProc, value=0
	TabControl tb, win=U4OptPanel, tabLabel(0)="Machine", tabLabel(1)="Device", tabLabel(2)="Undulator", tabLabel(3)="Wiggler"
	Variable y0 = 35, dy = 22

	// ---- tab 0: machine / electron beam
	PM("t0_ring", 15, y0, "Ring preset", "U4_RingList()", 1)
	SV("t0_E", "E_e", 15, y0 + dy, "Beam energy (GeV)", 0.1, 20, 0.1, "")
	SV("t0_I", "I_e", 15, y0 + 2 * dy, "Beam current (A)", 0.001, 10, 0.05, "")
	SV("t0_ex", "emit_x", 15, y0 + 3 * dy, "Emittance x (m rad)", 1e-15, 1, 0, "%.3e")
	SV("t0_cp", "coupling", 15, y0 + 4 * dy, "Coupling ey/ex", 1e-5, 1, 0.001, "")
	SV("t0_bx", "beta_x", 15, y0 + 5 * dy, "beta x at source (m)", 0.01, 1000, 0.1, "")
	SV("t0_by", "beta_y", 15, y0 + 6 * dy, "beta y at source (m)", 0.01, 1000, 0.1, "")
	SV("t0_eta", "eta_x", 15, y0 + 7 * dy, "Dispersion x (m)", -10, 10, 0.01, "")
	SV("t0_sE", "sig_E", 15, y0 + 8 * dy, "Energy spread (rms)", 0, 0.1, 1e-4, "%.2e")
	SV("t0_bm", "bm_B", 15, y0 + 9 * dy, "BM field (T), 0 = auto", 0, 20, 0.05, "")
	TitleBox t0_info, win=U4OptPanel, pos={15, y0 + 11 * dy}, size={390, 60}, frame=0, fixedSize=1
	Execute/Q "TitleBox t0_info, win=U4OptPanel, variable=" + ksPkg + ":beamInfo"
	BT("t0_imp", 15, 405, 190, "Import ring settings...")
	BT("t0_exp", 215, 405, 190, "Export ring settings...")

	// ---- tab 1: device and magnet
	SV("t1_L", "L_id", 15, y0, "Device length (m)", 0.01, 100, 0.1, "")
	PM("t1_pol", 15, y0 + dy, "Polarisation", "\"Planar;Helical (Kx=Ky, n=1)\"", pol + 1)
	SV("t1_n", "n_har", 15, y0 + 2 * dy, "Harmonic (odd)", 1, 1001, 2, "")
	SV("t1_pe", "ph_err", 15, y0 + 3 * dy, "RMS phase error (deg)", 0, 30, 0.5, "")
	PM("t1_pm", 15, y0 + 4 * dy, "Photon beam model", "\"Kim;Tanaka-Kitamura\"", ph_model + 1)
	PM("t1_id", 15, y0 + 5 * dy, "ID preset", "U4_IDList()", 1)
	PM("t1_mag", 15, y0 + 6 * dy, "Magnet", "U4_MagnetList()", mag_type)
	SV("t1_a", "mag_a", 15, y0 + 7 * dy, "a (T)", -50, 50, 0.01, "")
	SV("t1_b", "mag_b", 15, y0 + 8 * dy, "b", -50, 50, 0.01, "")
	SV("t1_c", "mag_c", 15, y0 + 9 * dy, "c", -50, 50, 0.01, "")
	SV("t1_Br", "Br", 215, y0 + 7 * dy, "Br (T)", 0, 5, 0.01, "")
	SV("t1_M", "M_blk", 215, y0 + 8 * dy, "Blocks/period M", 1, 16, 1, "")
	SV("t1_h", "h_ratio", 215, y0 + 9 * dy, "Height/period", 0.01, 10, 0.05, "")
	SV("t1_fill", "fill_f", 215, y0 + 10 * dy, "Filling factor", 0.01, 1, 0.01, "")
	SV("t1_gl0", "gl_min", 15, y0 + 10 * dy, "Valid gap/period >", 0, 10, 0.01, "")
	SV("t1_gl1", "gl_max", 15, y0 + 11 * dy, "Valid gap/period <", 0, 10, 0.05, "")
	SV("t1_g0", "gap_min", 15, y0 + 13 * dy, "Gap from = min gap (mm)", 0.01, 500, 0.1, "")
	SV("t1_g1", "gap_max", 15, y0 + 14 * dy, "Gap to (mm)", 0.01, 500, 0.1, "")
	SV("t1_gn", "gap_pnt", 15, y0 + 15 * dy, "Gap curves", 1, 50, 1, "")
	PM("t1_gq", 215, y0 + 13 * dy, "Gap map", "\"K;Peak field;Gap/period\"", gap_q)
	BT("t1_gapmap", 215, y0 + 15 * dy, 120, "Gap map")
	BT("t1_imp", 15, 405, 190, "Import ID settings...")
	BT("t1_exp", 215, 405, 190, "Export ID settings...")

	// ---- tab 2: undulator plots
	SV("t2_lu0", "lu_min", 15, y0, "Period from (mm)", 0.1, 1000, 1, "")
	SV("t2_lu1", "lu_max", 15, y0 + dy, "Period to (mm)", 0.1, 1000, 1, "")
	SV("t2_lun", "lu_pnt", 15, y0 + 2 * dy, "Period points", 2, 2001, 10, "")
	SV("t2_K0", "K_min", 215, y0, "K from", 0.001, 100, 0.1, "")
	SV("t2_K1", "K_max", 215, y0 + dy, "K to", 0.001, 100, 0.1, "")
	SV("t2_Kn", "K_pnt", 215, y0 + 2 * dy, "K points", 2, 2001, 10, "")
	PM("t2_q", 15, y0 + 4 * dy, "Map", "U4_UndLabelList()", und_q)
	PM("t2_style", 15, y0 + 5 * dy, "Plot", "\"Contour;Image\"", und_style)
	SVAR/SDFR=d ctab
	PopupMenu t2_ctab, win=U4OptPanel, pos={130, y0 + 5 * dy}, mode=max(1, WhichListItem(ctab, CTabList()) + 1), value="*COLORTABLEPOPNONAMES*", proc=U4_PopProc
	CB("t2_rev", 300, y0 + 5 * dy + 2, "Reverse", "crev")
	CB("t2_gc", 15, y0 + 6 * dy + 2, "Gap curves", "gap_curves")
	SV("t2_lev", "und_lev", 215, y0 + 6 * dy, "Contour levels", 3, 60, 1, "")
	BT("t2_map", 15, y0 + 7 * dy + 4, 190, "K-period map")
	SV("t2_kt0", "Ktune_min", 15, y0 + 9 * dy, "Tuning K from", 0.001, 10, 0.05, "")
	SV("t2_ktn", "tune_pnt", 215, y0 + 9 * dy, "Tuning points", 5, 5001, 50, "")
	SV("t2_e0", "eph_min", 15, y0 + 10 * dy, "Energy from (keV)", 0.001, 1000, 0.1, "")
	SV("t2_e1", "eph_max", 215, y0 + 10 * dy, "Energy to (keV)", 0.001, 1000, 1, "")
	PM("t2_tq", 15, y0 + 11 * dy, "Tuning", "U4_TuneLabelList()", tune_q)
	CB("t2_bm", 15, y0 + 12 * dy + 2, "BM / MPW", "tune_bm")
	CB("t2_keep", 120, y0 + 12 * dy + 2, "Overlay (keep)", "tune_keep")
	BT("t2_tune", 15, y0 + 13 * dy + 4, 190, "Tuning curves")
	BT("t2_pe", 215, y0 + 13 * dy + 4, 190, "Phase error map")
	BT("t2_sum", 15, y0 + 14 * dy + 8, 190, "Summary to history")

	// ---- tab 3: wiggler / field-period map
	SV("t3_e", "eph_w", 15, y0, "Photon energy (keV)", 0.001, 1000, 1, "")
	SV("t3_P", "P_max", 15, y0 + dy, "Max power (kW)", 0.01, 1000, 1, "")
	PM("t3_lm", 15, y0 + 2 * dy, "Extra contours use", "\"L limited by Pmax;Fixed L\"", wlen_mode + 1)
	SV("t3_B0", "B_min", 15, y0 + 3 * dy, "Field from (T)", 0.01, 20, 0.1, "")
	SV("t3_B1", "B_max", 15, y0 + 4 * dy, "Field to (T)", 0.01, 20, 0.1, "")
	SV("t3_Bn", "B_pnt", 15, y0 + 5 * dy, "Field points", 2, 1001, 10, "")
	PM("t3_q", 15, y0 + 7 * dy, "Map", "U4_WigLabelList()", wig_q)
	PM("t3_x", 15, y0 + 8 * dy, "Extra contours", "U4_WigExtraList()", wig_extra)
	CB("t3_img", 15, y0 + 9 * dy + 2, "Image", "wig_img")
	CB("t3_gap", 100, y0 + 9 * dy + 2, "Gap curves B(period)", "wig_gaps")
	SVAR/SDFR=d wig_ctab
	PopupMenu t3_ctab, win=U4OptPanel, pos={15, y0 + 10 * dy}, title="Colours", mode=max(1, WhichListItem(wig_ctab, CTabList()) + 1), value="*COLORTABLEPOPNONAMES*", proc=U4_PopProc
	CB("t3_rev", 215, y0 + 10 * dy + 2, "Reverse", "wig_crev")
	SV("t3_lev", "wig_lev", 15, y0 + 11 * dy, "Contour levels", 3, 60, 1, "")
	BT("t3_map", 15, y0 + 12 * dy + 4, 190, "Field-period map")

	// ---- always visible: target device
	GroupBox gb_t, win=U4OptPanel, pos={5, 450}, size={420, 145}, title="Target device (tuning curves, marker)"
	SetVariable sv_lut, win=U4OptPanel, pos={15, 472}, size={150, 18}, title="Period (mm)", limits={0.1, 1000, 0.1}, proc=U4_SVProc
	Slider sl_lut, win=U4OptPanel, pos={175, 470}, size={235, 20}, vert=0, side=0, live=1, limits={lu_min, lu_max, 0.1}, proc=U4_SliderProc
	CheckBox cb_Kauto, win=U4OptPanel, pos={15, 498}, title="K from field at min gap", proc=U4_CBProc
	SetVariable sv_Kt, win=U4OptPanel, pos={215, 497}, size={150, 18}, title="K", limits={0.001, 100, 0.05}, format="%.4f", proc=U4_SVProc
	TitleBox tb_read, win=U4OptPanel, pos={15, 522}, size={400, 40}, frame=0, fixedSize=1
	Execute/Q "SetVariable sv_lut, win=U4OptPanel, value=" + ksPkg + ":lu_t"
	Execute/Q "Slider sl_lut, win=U4OptPanel, variable=" + ksPkg + ":lu_t"
	Execute/Q "CheckBox cb_Kauto, win=U4OptPanel, variable=" + ksPkg + ":K_auto"
	Execute/Q "SetVariable sv_Kt, win=U4OptPanel, value=" + ksPkg + ":K_t"
	Execute/Q "TitleBox tb_read, win=U4OptPanel, variable=" + ksPkg + ":readout"
	BT("bt_all", 15, 568, 190, "Update open plots")
	BT("bt_help", 215, 568, 190, "Self test")
	U4_ShowTab(0)
	U4_UpdateReadout()
	U4_UpdateBeamInfo()
	U4_EnableMagnet()
End

Function U4_ResetDefaults()				// discard saved settings and reopen the panel with defaults
	CtrlNamedBackground U4Target, status
	if (NumberByKey("RUN", S_info) == 1)
		CtrlNamedBackground U4Target, stop
	endif
	KillWindow/Z U4OptPanel
	KillDataFolder/Z $ksPkg
	if (DataFolderExists(ksPkg))
		DoAlert 0, "Some U4Opt settings are still in use (close graphs or tables showing them) and were not reset."
	endif
	U4_InitGlobals()
	U4_Panel()
End

Function U4_ShowTab(tab)
	Variable tab
	Variable i, dis
	String list
	for (i = 0; i < 4; i += 1)
		list = ControlNameList(ksPanel, ";", "t" + num2str(i) + "_*")
		dis = (i != tab)
		ModifyControlList list, win=U4OptPanel, disable=dis
	endfor
	if (tab == 1)
		U4_EnableMagnet()
	endif
End

Function U4_EnableMagnet()					// grey out the parameters the magnet model does not use
	DFREF d = $ksPkg
	NVAR/SDFR=d mag_type, K_auto
	ControlInfo/W=U4OptPanel tb
	Variable dexp = (mag_type <= 8) ? 0 : 2, dhal = (mag_type == 9) ? 0 : 2, dk = K_auto ? 2 : 0
	if (V_Value == 1)
		ModifyControlList "t1_a;t1_b;t1_c", win=U4OptPanel, disable=dexp
		ModifyControlList "t1_Br;t1_M;t1_h;t1_fill", win=U4OptPanel, disable=dhal
	endif
	SetVariable sv_Kt, win=U4OptPanel, disable=dk
End

Function U4_UpdateReadout([Kin])			// target read-out line; Kin = K already computed by the caller
	Variable Kin
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, E_e, I_e, L_id, pol, gap_min
	SVAR/SDFR=d readout
	Variable Kt = ParamIsDefault(Kin) ? U4_TargetK() : Kin
	Variable B = U4_BfromK(Kt, lu_t)
	sprintf readout, "B = %.3f T,  N = %d,  E1 = %.4f keV,  P = %.2f kW,  PD = %.2f kW/mrad2", B, U4_Nper(L_id, lu_t), U4_Eph(lu_t, Kt, 1, E_e, pol), U4_Ptot(E_e, B, L_id, I_e, pol), U4_PD(E_e, B, U4_Nper(L_id, lu_t), I_e, Kt, lu_t, pol)
	if (U4_TargetExtrap())
		readout += "  [gap/lu = " + Fmt(gap_min / lu_t, "%.3g") + " outside valid range: field extrapolated]"
	endif
End

Function U4_UpdateBeamInfo()				// derived electron-beam sizes (does not depend on the target)
	DFREF d = $ksPkg
	NVAR/SDFR=d emit_x, coupling, beta_x, beta_y, eta_x, sig_E
	SVAR/SDFR=d beamInfo
	sprintf beamInfo, "ey = %.3e m rad\rsx = %.2f um, sx' = %.3f urad\rsy = %.3f um, sy' = %.3f urad", emit_x * coupling, U4_SigE(emit_x, beta_x, eta_x, sig_E) * 1e6, U4_SigEp(emit_x, beta_x) * 1e6, U4_SigE(emit_x * coupling, beta_y, 0, 0) * 1e6, U4_SigEp(emit_x * coupling, beta_y) * 1e6
End

Function U4_SyncSlider()					// slider range = period range (never called while dragging)
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_min, lu_max
	if (WinType(ksPanel) == 7)
		Slider sl_lut, win=U4OptPanel, limits={lu_min, lu_max, 0.1}
	endif
End

// Live update for the target device (period lu_t and K_t). Only data that depend on the target
// are recalculated, IN PLACE in the existing waves, so graphs redraw their traces without being
// rebuilt (no flicker), and the heavy maps (K-period, field-period) are not recomputed.
// full = 0: data only (used while dragging); full = 1: also harmonic tags and the info text.
// No DoUpdate here: forcing a redraw inside a slider action procedure stalls the mouse tracking.
Function U4_UpdateTarget(full)
	Variable full
	DFREF d = $ksPkg
	NVAR/SDFR=d lu_t, tune_q, tune_bm, tgt_mtick
	Variable Kt = U4_TargetK()				// computed once per update
	U4_UpdateReadout(Kin = Kt)
	WAVE/Z tlu = $(ksRes + ":TGT_lu")
	WAVE/Z tK = $(ksRes + ":TGT_K")
	// markers on the K-period and field-period maps: redrawing those graphs is the costly part,
	// so while dragging they move at most 5 times per second; the full update places them exactly
	WAVE/Z tluB = $(ksRes + ":TGT_luB")
	WAVE/Z tB = $(ksRes + ":TGT_B")
	if (full || ticks - tgt_mtick >= 12)
		tgt_mtick = ticks
		if (WaveExists(tlu) && WaveExists(tK))
			tlu[0] = lu_t
			tK[0] = Kt
		endif
		if (WaveExists(tluB) && WaveExists(tB))		// marker on the field-period (wiggler) map
			tluB[0] = lu_t
			tB[0] = U4_BfromK(Kt, lu_t)
		endif
	endif
	if (WinType("U4_Tuning") == 1)
		String key = StringFromList(tune_q - 1, ksTuneKeys)
		U4_CalcTuning(only = key, Kin = Kt)
		if (full)
			if (tune_bm && WaveExists($(ksRes + ":MPW_flux")))
				U4_CalcBMSpectra()			// MPW curve follows on release
			endif
			U4_RetagTuning(key)
		endif
	endif
End

// While dragging: at most one data update every 5 ticks (~12 per second). A skipped step leaves
// a pending flag that a one-shot background task picks up, so the last position is always drawn.
Function U4_RequestTarget()
	DFREF d = $ksPkg
	NVAR/SDFR=d tgt_tick, tgt_pend
	tgt_pend = 1
	if (ticks - tgt_tick >= 5)
		tgt_tick = ticks
		tgt_pend = 0
		U4_UpdateTarget(0)
	endif
	CtrlNamedBackground U4Target, status
	if (NumberByKey("RUN", S_info) != 1)
		CtrlNamedBackground U4Target, period=10, proc=U4_TargetTask, start
	endif
End

Function U4_TargetTask(s)					// one-shot catch-up after the slider settles
	STRUCT WMBackgroundStruct &s
	NVAR pend = root:Packages:U4Opt:tgt_pend
	NVAR tick0 = root:Packages:U4Opt:tgt_tick
	if (!pend)
		return 1					// nothing left to draw: stop the task
	endif
	if (ticks - tick0 < 8)
		return 0					// still dragging: wait for the next period
	endif
	pend = 0
	U4_UpdateTarget(1)				// complete update (tags, info text) once the mouse is still
	return 1						// stop the task
End

Function U4_RetagTuning(key)				// move harmonic tags and refresh the info text in place
	String key
	DFREF d = $ksPkg
	NVAR/SDFR=d n_har, pol, lu_t, tune_q
	String win = "U4_Tuning", nm
	Variable n
	if (cmpstr(key, "GK") != 0)
		for (n = 1; n <= (pol == 1 ? 1 : n_har); n += 2)
			nm = "TC_" + key + "_n" + num2str(n)
			if (strlen(TraceInfo(win, nm, 0)) == 0)
				continue
			endif
			WAVE wt = $(ksRes + ":" + nm)
			Tag/W=$win/C/N=$("h" + num2str(n)) $nm, pnt2x(wt, numpnts(wt) - 1), num2str(n)
		endfor
	endif
	TextBox/W=$win/C/N=info StringFromList(tune_q - 1, ksTuneLabels) + "\r" + InfoLine() + ", period " + Fmt(lu_t, "%.2f") + " mm, max K " + Fmt(U4_TargetK(), "%.3f")
End

Function U4_Refresh()						// recalculate every plot that is open
	NVAR keep = $(ksPkg + ":tune_keep")
	U4_UpdateReadout()
	U4_UpdateBeamInfo()
	U4_SyncSlider()
	if (WinType("U4_UndMap") == 1)
		U4_PlotUndMap()
	endif
	if (WinType("U4_GapMap") == 1)
		U4_PlotGapMap()
	endif
	if (WinType("U4_Tuning") == 1)
		if (!keep)
			U4_PlotTuning()
		endif
	endif
	if (WinType("U4_WigMap") == 1)
		U4_PlotWigMap()
	endif
	DoWindow/F U4OptPanel
End

Function U4_TabProc(tca) : TabControl
	STRUCT WMTabControlAction &tca
	if (tca.eventCode == 2)
		U4_ShowTab(tca.tab)
	endif
	return 0
End

Function U4_SVProc(sva) : SetVariableControl
	STRUCT WMSetVariableAction &sva
	U4_InitGlobals()		// creates globals added in newer versions (old saved experiments)
	NVAR mt = $(ksPkg + ":mag_type")
	if (sva.eventCode == 1 || sva.eventCode == 2)
		if (WhichListItem(sva.ctrlName, "sv_lut;sv_Kt") >= 0)	// target device: fast in-place update
			U4_UpdateTarget(1)
		elseif (cmpstr(sva.ctrlName, "t3_lev") == 0)		// style only: redraw without recalculation
			if (WinType("U4_WigMap") == 1)
				U4_PlotWigMap(noCalc = 1)
			endif
		elseif (StringMatch(sva.ctrlName, "t3_*"))		// wiggler inputs: only the wiggler map
			U4_UpdateReadout()
			if (WinType("U4_WigMap") == 1)
				U4_PlotWigMap()
			endif
			DoWindow/F U4OptPanel
		elseif (WhichListItem(sva.ctrlName, "t1_a;t1_b;t1_c") >= 0)	// a, b, c edited -> custom model
			if (mt <= 7)
				mt = 8
				PopupMenu t1_mag, win=U4OptPanel, mode=8
			endif
			U4_Refresh()
		else
			U4_Refresh()
		endif
	endif
	return 0
End

Function U4_SliderProc(sa) : SliderControl
	STRUCT WMSliderAction &sa
	if (sa.eventCode <= 0)
		return 0
	endif
	if (sa.eventCode & 4)				// mouse up: complete update at the final position
		NVAR pend = $(ksPkg + ":tgt_pend")
		pend = 0
		U4_UpdateTarget(1)
		if (WinType("U4_Tuning") == 1)
			SetAxis/W=U4_Tuning/A left		// release the frozen axis
		endif
	elseif (sa.eventCode & 2)			// mouse down: freeze the tuning plot's y range (no relayout per step)
		U4_InitGlobals()
		if (WinType("U4_Tuning") == 1)
			GetAxis/W=U4_Tuning/Q left
			SetAxis/W=U4_Tuning left V_min, V_max
		endif
	elseif (sa.eventCode & 1)			// value changed while dragging: throttled, data only
		U4_RequestTarget()
	endif
	return 0
End

Function U4_CBProc(cba) : CheckBoxControl
	STRUCT WMCheckboxAction &cba
	U4_InitGlobals()		// creates globals added in newer versions (old saved experiments)
	if (cba.eventCode == 2)
		U4_EnableMagnet()
		strswitch (cba.ctrlName)
			case "t2_keep":
				break
			case "cb_Kauto":
				U4_UpdateTarget(1)
				break
			case "t3_img":
			case "t3_gap":
			case "t3_rev":
				if (WinType("U4_WigMap") == 1)
					U4_PlotWigMap(noCalc = 1)
				endif
				break
			default:
				U4_Refresh()
		endswitch
	endif
	return 0
End

Function U4_PopProc(pa) : PopupMenuControl
	STRUCT WMPopupAction &pa
	U4_InitGlobals()		// creates globals added in newer versions (old saved experiments)
	if (pa.eventCode != 2)
		return 0
	endif
	DFREF d = $ksPkg
	NVAR/SDFR=d pol, ph_model, und_q, und_style, gap_q, tune_q, wig_q, wig_extra, wlen_mode, n_har, mag_type
	SVAR/SDFR=d ctab
	strswitch (pa.ctrlName)
		case "t0_ring":
			U4_ApplyRing(pa.popStr)
			break
		case "t1_id":
			U4_ApplyID(pa.popStr)
			PopupMenu t1_mag, win=U4OptPanel, mode=mag_type
			PopupMenu t1_pol, win=U4OptPanel, mode=pol + 1
			break
		case "t1_pol":
			pol = pa.popNum - 1
			break
		case "t1_pm":
			ph_model = pa.popNum - 1
			break
		case "t1_mag":
			U4_SetMagnet(pa.popNum)
			U4_EnableMagnet()
			break
		case "t1_gq":
			gap_q = pa.popNum
			U4_PlotGapMap()
			return 0
		case "t2_q":
			und_q = pa.popNum
			break
		case "t2_style":
			und_style = pa.popNum
			break
		case "t2_ctab":
			ctab = pa.popStr
			break
		case "t2_tq":
			tune_q = pa.popNum
			U4_PlotTuning()
			return 0
		case "t3_q":
			wig_q = pa.popNum
			U4_PlotWigMap(noCalc = 1)
			return 0
		case "t3_x":
			wig_extra = pa.popNum
			U4_PlotWigMap(noCalc = 1)
			return 0
		case "t3_ctab":
			SVAR/SDFR=d wig_ctab
			wig_ctab = pa.popStr
			if (WinType("U4_WigMap") == 1)
				U4_PlotWigMap(noCalc = 1)
			endif
			return 0
		case "t3_lm":
			wlen_mode = pa.popNum - 1
			U4_PlotWigMap()
			return 0
	endswitch
	if (StringMatch(pa.ctrlName, "t2_*") && WinType("U4_UndMap") == 0)
		U4_PlotUndMap()
	else
		U4_Refresh()
	endif
	return 0
End

Function U4_BtnProc(ba) : ButtonControl
	STRUCT WMButtonAction &ba
	U4_InitGlobals()		// creates globals added in newer versions (old saved experiments)
	if (ba.eventCode != 2)
		return 0
	endif
	strswitch (ba.ctrlName)
		case "t1_gapmap":
			U4_PlotGapMap()
			break
		case "t2_map":
			U4_PlotUndMap()
			break
		case "t2_tune":
			U4_PlotTuning()
			break
		case "t2_pe":
			U4_PlotPhaseErr()
			break
		case "t2_sum":
			U4_PrintSummary()
			break
		case "t3_map":
			U4_PlotWigMap()
			break
		case "bt_all":
			U4_Refresh()
			break
		case "t0_imp":
		case "t1_imp":
			U4_ImportSettings("")
			break
		case "t0_exp":
			U4_ExportSettings("ring", "")
			break
		case "t1_exp":
			U4_ExportSettings("id", "")
			break
		case "bt_help":
			U4_SelfTest()
			break
	endswitch
	return 0
End

//---------------------------------------------------------------------------------------------
// 6b. Settings files: ring and ID parameters as plain "key=value" text, one per line.
//     Lines starting with # are comments. Unknown keys are ignored, so a file may hold both
//     ring and ID keys. The Python front-end reads and writes the same files.
//---------------------------------------------------------------------------------------------
Function U4_ExportSettings(kind, path)		// kind "ring" or "id"; path "" = ask with a dialog
	String kind, path
	U4_InitGlobals()
	DFREF d = $ksPkg
	SVAR/SDFR=d ring, id_name
	String keys = SelectString(cmpstr(kind, "ring") == 0, ksIDFileKeys, ksRingFileKeys)
	String nm = SelectString(cmpstr(kind, "ring") == 0, id_name, ring)
	String key
	Variable refNum, i
	String filt = ksSetFilter
	if (strlen(path) == 0)
		Open/D/F=filt refNum as "U4Opt_" + kind + SelectString(strlen(nm), "", "_" + CleanupName(nm, 0)) + ".txt"
		path = S_fileName
		if (strlen(path) == 0)
			return -1						// cancelled
		endif
	endif
	Open refNum as path
	fprintf refNum, "# U4Opt %s settings, v3.06, %s %s\n", kind, Secs2Date(DateTime, -2), Secs2Time(DateTime, 3)
	fprintf refNum, "# key=value; units: GeV, A, m rad, m, T, mm, deg; pol 0 planar 1 helical; ph_model 0 Kim 1 Tanaka\n"
	fprintf refNum, "kind=%s\n", kind
	fprintf refNum, "%s=%s\n", SelectString(cmpstr(kind, "ring") == 0, "id_name", "ring"), nm
	for (i = 0; i < ItemsInList(keys); i += 1)
		key = StringFromList(i, keys)
		NVAR/SDFR=d v = $key
		fprintf refNum, "%s=%.10g\n", key, v
	endfor
	Close refNum
	printf "U4Opt: %s settings written to %s\r", kind, path
	return 0
End

Function U4_ImportSettings(path)			// read ring and/or ID keys from a settings file; "" = dialog
	String path
	U4_InitGlobals()
	DFREF d = $ksPkg
	NVAR/SDFR=d pol, ph_model, mag_type
	SVAR/SDFR=d ring, id_name
	Variable refNum, eq, nset = 0, nskip = 0
	String line, key, val, allKeys = ksRingFileKeys + ";" + ksIDFileKeys
	String filt = ksSetFilter
	if (strlen(path) == 0)
		Open/D/R/F=filt refNum
		path = S_fileName
		if (strlen(path) == 0)
			return -1						// cancelled
		endif
	endif
	Open/R refNum as path
	do
		FReadLine refNum, line
		if (strlen(line) == 0)
			break						// end of file
		endif
		line = TrimString(ReplaceString("\n", ReplaceString("\r", line, ""), ""))
		eq = strsearch(line, "=", 0)
		if (strlen(line) == 0 || cmpstr(line[0], "#") == 0 || eq < 1)
			continue
		endif
		key = TrimString(line[0, eq - 1])
		val = TrimString(line[eq + 1, inf])
		if (cmpstr(key, "ring") == 0)
			ring = val
		elseif (cmpstr(key, "id_name") == 0)
			id_name = val
		elseif (WhichListItem(key, allKeys, ";", 0, 0) >= 0 && numtype(str2num(val)) == 0)
			NVAR/SDFR=d v = $key
			v = str2num(val)
			nset += 1
		elseif (cmpstr(key, "kind") != 0)
			nskip += 1
		endif
	while (1)
	Close refNum
	printf "U4Opt: %d values read from %s (%d lines ignored)\r", nset, path, nskip
	NVAR/SDFR=d lu_t, lu_min, lu_max
	Variable span
	if (lu_t < lu_min || lu_t > lu_max)		// re-centre the period range on the imported target
		span = max(lu_max - lu_min, 4)
		lu_min = max(0.5, lu_t - span / 2)
		lu_max = lu_t + span / 2
	endif
	if (WinType(ksPanel) == 7)				// show the new choices in the popups
		PopupMenu t1_pol, win=U4OptPanel, mode=pol + 1
		PopupMenu t1_pm, win=U4OptPanel, mode=ph_model + 1
		PopupMenu t1_mag, win=U4OptPanel, mode=mag_type
		PopupMenu t0_ring, win=U4OptPanel, mode=1		// presets no longer describe the settings
		PopupMenu t1_id, win=U4OptPanel, mode=1
		U4_EnableMagnet()
	endif
	U4_Refresh()
	return nset
End

//---------------------------------------------------------------------------------------------
// 7. Self test (reference values from the Python package u4opt, tests/igor_reference.py)
//    and wrappers for the helper functions of v2 (rev. 2026.07.11)
//---------------------------------------------------------------------------------------------
static Function Check(name, val, ref, tol)
	String name
	Variable val, ref, tol
	Variable rel = abs(val - ref) / max(abs(ref), 1e-300)
	printf "  %-34s %14.8g  ref %14.8g  %s\r", name, val, ref, SelectString(rel <= tol, "FAIL", "ok")
	return rel <= tol ? 0 : 1
End

Function U4_SelfTest()
	Variable nf = 0
	print "U4Opt v3.06 self test (Igor vs Python u4opt reference values)"
	//@@REFERENCE_CHECKS@@ (generated by Python/tests/igor_reference.py)
	STRUCT U4Par s
	STRUCT U4Res r
	s.E_e = 3; s.I_e = 0.3; s.L_id = 2; s.emit_x = 9.5e-10; s.emit_y = 9.5e-12; s.beta_x = 9.99; s.beta_y = 1.6
	s.eta_x = 0; s.sig_E = 7.7e-4; s.ph_err = 0; s.pol = 0; s.ph_model = 0
	Variable Kt = U4_KfromB(U4_FieldModel(1, 4, 20, 2.076, -3.24, 0, 0, 1, 0, 1, 0.001, 1), 20)
	nf += Check("Eph planar n3", U4_Eph(20, 2, 3, 3, 0), 4.27335362277, 1e-06)
	nf += Check("Eph helical", U4_Eph(20, 1.5, 1, 3, 1), 1.31487803778, 1e-06)
	nf += Check("KforE", U4_KforE(10, 20, 3, 3, 0), 0.751007439152, 1e-06)
	nf += Check("Fn planar K2 n3", U4_Fn(2, 3, 0), 0.422882548668, 1e-06)
	nf += Check("Fn helical K1.2", U4_Fn(1.2, 1, 1), 0.483740929858, 1e-06)
	nf += Check("Qn K2 n5", U4_Qn(2, 5, 0), 0.24751701553, 1e-06)
	nf += Check("G(K=0.5)", U4_GK(0.5), 0.8049844719, 1e-06)
	nf += Check("Flux", U4_Flux(100, 2, 3, 0.3, 0), 1.81543478143e+15, 1e-06)
	nf += Check("AFD", U4_AFD(100, 3, 0.3, 2, 3, 0), 1.99126934517e+18, 1e-06)
	nf += Check("Ptot planar", U4_Ptot(3, 1.086, 2, 0.3, 0), 4.0314114072, 1e-06)
	nf += Check("Ptot helical", U4_Ptot(3, 0.8, 2, 0.3, 1), 4.375296, 1e-06)
	nf += Check("PD planar", U4_PD(3, 1.086, 100, 0.3, 2.028, 20, 0), 28.0849136039, 1e-06)
	nf += Check("PD helical", U4_PD(3, U4_BfromK(1.5, 20), 100, 0.3, 1.5, 20, 1), 4.22621806207, 1e-06)
	nf += Check("Qa(1)", U4_Qa(1), 1.14410510917, 1e-06)
	nf += Check("Qs(1)", U4_Qs(1), 2.01373580369, 1e-06)
	nf += Check("SigR Kim", U4_SigR(1e-10, 2, 3, 100, 7.7e-4, 0), 1.61429680298e-06, 1e-06)
	nf += Check("SigR Tanaka", U4_SigR(1e-10, 2, 3, 100, 7.7e-4, 1), 3.22859360596e-06, 1e-06)
	nf += Check("SigRp", U4_SigRp(1e-10, 2, 3, 100, 7.7e-4), 6.31706939748e-06, 1e-06)
	nf += Check("G1(0.1)", U4_G1(0.1), 0.818185534873, 0.0001)
	nf += Check("G1(1)", U4_G1(1), 0.651422815456, 0.0001)
	nf += Check("G1(5)", U4_G1(5), 0.0212481297819, 0.0001)
	nf += Check("H2(1)", U4_H2(1), 1.45426828574, 1e-06)
	nf += Check("BM flux", U4_BMFlux(3, 0.3, 1.3, 5), 1.79832432941e+13, 0.0001)
	nf += Check("BM AFD", U4_BMAFD(3, 0.3, 1.3, 5), 5.15816356453e+13, 1e-06)
	nf += Check("BM field estimate", U4_EstBMField(3), 1.04189962702, 1e-06)
	nf += Check("Fan angle", U4_FanAngle(5, 3), 1.73706241165, 1e-06)
	nf += Check("Field PPM", U4_FieldModel(1, 6, 20, 2.076, -3.24, 0.0, 0, 1, 0, 1, 0.001, 1), 0.785404007232, 1e-06)
	nf += Check("Field HYB", U4_FieldModel(2, 6, 20, 3.694, -5.068, 1.52, 0, 1, 0, 1, 0.001, 1), 0.925991597619, 1e-06)
	nf += Check("Field CPH", U4_FieldModel(6, 6, 20, 4.625, -5.251, 2.079, 0, 1, 0, 1, 0.001, 1), 1.15406024369, 1e-06)
	nf += Check("Field Halbach MMM", U4_FieldModel(9, 4.2, 10, 0, 0, 0, 1.24, 2, 0.5, 2/3, 0.001, 1), 0.349654575695, 1e-06)
	nf += Check("Field SCU Kim", U4_FieldModel(10, 6, 20, 0, 0, 0, 0, 1, 0, 1, 0.001, 1), 2.1011153177, 1e-06)
	nf += Check("Gap from field HYB", U4_GapModel(2, U4_FieldModel(2, 6, 20, 3.694, -5.068, 1.52, 0, 1, 0, 1, 0.001, 1), 20, 3.694, -5.068, 1.52, 0, 1, 0, 1), 6, 1e-06)
	nf += Check("Target K (PPM, 4 mm, 20 mm)", U4_KfromB(U4_FieldModel(1, 4, 20, 2.076, -3.24, 0, 0, 1, 0, 1, 0.001, 1), 20), 2.02787826006, 1e-06)
	U4_UndPoint(s, 20, Kt, 1, r)
	nf += Check("point n=1 eph", r.eph, 1.39828229899, 1e-6)
	nf += Check("point n=1 flux", r.flux, 3.75341293042e+15, 1e-6)
	nf += Check("point n=1 afd_eff", r.afd_eff, 1.04503528961e+18, 1e-6)
	nf += Check("point n=1 brill", r.brill, 5.55346761733e+20, 1e-6)
	nf += Check("point n=1 cf", r.cf, 0.029081771908, 1e-6)
	nf += Check("point n=1 coh_flux", r.coh_flux, 1.09155898719e+14, 1e-6)
	nf += Check("point n=1 Sx", r.Sx, 97.5347783553, 1e-6)
	nf += Check("point n=1 Syp", r.Syp, 15.6404922721, 1e-6)
	nf += Check("point n=1 pd", r.pd, 28.0832222983, 1e-6)
	U4_UndPoint(s, 20, Kt, 7, r)
	nf += Check("point n=7 eph", r.eph, 9.7879760929, 1e-6)
	nf += Check("point n=7 flux", r.flux, 6.79044509589e+14, 1e-6)
	nf += Check("point n=7 afd_eff", r.afd_eff, 3.84195775274e+17, 1e-6)
	nf += Check("point n=7 brill", r.brill, 2.88945661569e+20, 1e-6)
	nf += Check("point n=7 cf", r.cf, 0.00170688720081, 1e-6)
	nf += Check("point n=7 coh_flux", r.coh_flux, 1.1590523822e+12, 1e-6)
	nf += Check("point n=7 Sx", r.Sx, 97.4380651274, 1e-6)
	nf += Check("point n=7 Syp", r.Syp, 10.1456230584, 1e-6)
	nf += Check("point n=7 pd", r.pd, 28.0832222983, 1e-6)
	printf "U4Opt self test finished: %d failure(s)\r", nf
	return nf
End

// v2 helper functions kept for user scripts (now using the v3 library; current is the panel value)
Function un_flux(n_har, field, period, length)
	Variable n_har, field, period, length
	Variable cur = NumVarOrDefault(ksPkg + ":I_e", 0.3)
	Variable K = U4_KfromB(field, period)
	return U4_Flux(length * 1e3 / period, K, n_har, cur, 0)
End

Function un_pe(GeV, n_har, field, period)	// photon energy in eV, as in v2
	Variable GeV, n_har, field, period
	return U4_Eph(period, U4_KfromB(field, period), n_har, GeV, 0) * 1e3
End

Function field_from_gap(mag_type, gap, period, nu)	// v2 types: 1 PPM, 2 HYB, 3 MMM (Halbach M=2, Br=1.24, harmonic 1+2nu)
	Variable mag_type, gap, period, nu
	Variable nn = 1 + 2 * nu
	if (mag_type == 1)
		return U4_FieldModel(1, gap, period, 2.076, -3.24, 0, 0, 1, 0, 0, 0, inf)
	elseif (mag_type == 2)
		return U4_FieldModel(2, gap, period, 3.694, -5.068, 1.52, 0, 1, 0, 0, 0, inf)
	endif
	return 2 * 1.24 * (sin(nn * pi * (2 / 3) / 2) / (nn * pi / 2)) * exp(-nn * pi * gap / period) * (1 - exp(-2 * nn * pi * 0.5))
End

Function gap_from_field(mag_type, field, period)
	Variable mag_type, field, period
	if (mag_type == 1)
		return U4_GapModel(1, field, period, 2.076, -3.24, 0, 0, 1, 0, 0)
	elseif (mag_type == 2)
		return U4_GapModel(2, field, period, 3.694, -5.068, 1.52, 0, 1, 0, 0)
	endif
	return U4_GapModel(9, field, period, 0, 0, 0, 1.24, 2, 0.5, 2 / 3)
End

// Open the v3 panel with the old macro name
Function Undulator()
	U4_Panel()
End
