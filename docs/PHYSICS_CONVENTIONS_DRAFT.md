# Physics conventions: draft for lab confirmation (Phase 1)

Status: **draft, 2026-12-15. Nothing here is approved yet. No code has changed.**

This note covers the four formulas that Phase 1 must settle (EA, CD, gCD, impedance), plus absorbance because gCD depends on it. For each one it gives:

1. what the 1.x code computes today, and from which file columns;
2. a derivation from the measurement;
3. the instrument assumptions the result depends on;
4. the questions the lab needs to answer.

Once the lab answers, each approved formula goes into `processors/public/colton_math_functions.py` (1.x) and later `core/conventions.py` (2.0). Each one gets its derivation in the docstring and a hand-calculated test.

Facts I inferred from the code rather than confirmed are marked *(inferred)*.

---

## 0. Shared measurement facts

These apply to several formulas, so they are stated once.

**Lock-in outputs are RMS.** The file columns `X810/X830 (V)` suggest SRS SR810 and SR830 lock-ins *(inferred)*. Those report X, Y and R as the RMS value of the signal component at the reference frequency. The peak amplitude of that sinusoidal component is therefore

$$V_\text{peak} = \sqrt{2}\, V_\text{RMS}.$$

**DC measured with a chopper and a lock-in.** The "Trans" (DC) files hold lock-in columns, and the code uses their `R (V)` (CD) or `X (V) Phased` (EA). If the DC level comes from a lock-in referenced to an optical chopper, the light at the detector is a square wave between 0 and $V_\text{DC}$ (50 % duty). Its fundamental has peak amplitude $(2/\pi)V_\text{DC}$, so the lock-in reads

$$R = \frac{\sqrt{2}}{\pi} V_\text{DC} = 0.4502\, V_\text{DC}, \qquad V_\text{DC} = \frac{\pi}{\sqrt2} R .$$

If the DC comes from a DC voltmeter instead (old code used a `Fluke (V)` column), $V_\text{DC}$ is read directly. Below I write $V_\text{DC} = c_\text{dc}\, V_\text{meas}$ with

| DC measured by | $c_\text{dc}$ |
| --- | --- |
| DC voltmeter (e.g. Fluke) | 1 |
| Lock-in on a 50 % square-wave chopper | $\pi/\sqrt2 = 2.2214$ |

A real chopper gives a trapezoidal wave when the beam is not small compared with the blade opening, so $\pi/\sqrt2$ is approximate. That is one reason to calibrate against a standard (see CD).

**Phasing sets the sign only up to the lock-in phase.** `read_data_simple` runs `phase_data` on every file with X and Y columns. It rotates (X, Y) by the angle within about ±90° of the lock-in's own phase that minimises std(Y), and stores `X (V) Phased`. This removes a phase offset but **cannot fix the absolute sign**: the result's sign follows the lock-in reference-phase setting. If the true signal phase sits near ±90° from that reference, the sign can flip between files.

**Two-lock-in files.** When a file has both 810 and 830 columns, `read_colton_files.py:73` hard-codes `USE_830 = True` and discards the 810 columns.

**Separate scans.** AC and DC (and blank) come from separate scans and are interpolated onto the AC wavelength grid. This assumes the source, detector gain and wavelength calibration are the same across those scans.

---

## 1. Absorbance (used by gCD and the EA-temperature overlay)

**Code today** (`abs_processor.py:62`, `cd_processor.py:86`, `ea_temp_processor.py:116`):

$$A = -\log_{10}\frac{|V_\text{sample}|}{|V_\text{blank}|}$$

with the blank interpolated onto the sample grid. Ratios ≤ 0 are replaced by $10^{-9}$ (A = 9). If no blank is given, `abs_processor` silently uses $V_\text{blank} = 1$, so A = −log10(volts).

**Derivation.** Beer–Lambert: $I = I_0\,10^{-A}$, so $A = -\log_{10}(I/I_0)$. With the same detector and gain for both scans, the voltage ratio equals the intensity ratio, and any chopper factor $c_\text{dc}$ cancels.

**Assumptions.** Same optics, gain and slit for sample and blank. Source stable between scans. Reflection and scattering losses are counted as absorbance unless the blank accounts for them (substrate blank vs air blank).

**Questions.**
- A1. Is the blank the bare substrate or an empty beam?
- A2. OK to refuse (raise an error) when no blank is given, instead of computing −log10(volts)?

---

## 2. Electroabsorption (EA)

### Code today

`colton_math_functions.py:12`:

$$\text{EA}_\text{code} = +1000\,\ln\!\left(1 + \frac{X_\text{ac}}{V_\text{dc}}\right)$$

- $X_\text{ac}$ = `X (V) Phased` of each voltage or temperature scan.
- $V_\text{dc}$ = the Trans file loaded with the **default** column priority, so `X (V) Phased` is used, not `R (V)` (`ea_processor.py:37`, `base_processor.py:87`). CD uses `R (V)` for its DC, so the two techniques differ.
- The plot labels the result mOD.
- The minus sign was removed "due to phase shift in the data".
- `ea_temp_processor.py:79` replaces DC = 0 with $10^{-9}$.

### Derivation

Transmitted intensity with and without field $F$:

$$T(F) = I_0\,10^{-A(F)}, \qquad \Delta A \equiv A(F) - A(0), \qquad \Delta T \equiv T(F) - T(0).$$

Then $T(F)/T(0) = 10^{-\Delta A}$, so

$$\boxed{\Delta A = -\log_{10}\!\left(1 + \frac{\Delta T}{T}\right)} \quad\text{(OD)}, \qquad \Delta A_\text{mOD} = 1000\,\Delta A .$$

For small signals ($|\Delta T/T| \sim 10^{-4}$), $\Delta A \approx -\dfrac{1}{\ln 10}\dfrac{\Delta T}{T} = -0.4343\,\dfrac{\Delta T}{T}$, i.e. $-434.3\,\Delta T/T$ in mOD.

**Natural log vs log10.** mOD is a base-10 unit. The code's `ln` makes values $\ln 10 = 2.303$ times larger than log10 would. The two agree only if the plotted quantity is meant as $\Delta(\alpha d)$ (natural-log absorbance) rather than ΔOD.

**From measured voltages to ΔT/T.** Write

$$\frac{\Delta T}{T} = \frac{c_\text{ac}\, X_\text{ac}}{c_\text{dc}\, V_\text{dc}},$$

where $c_\text{dc}$ is from Section 0 and $c_\text{ac}$ depends on how the field is modulated and what "ΔA" is meant to be:

| Field modulation, detection, definition of ΔA | $c_\text{ac}$ |
| --- | --- |
| Lock-in RMS → peak of the detected harmonic | $\sqrt2$ |
| Sine field $V_0\sin\omega t$ (no DC bias), quadratic response $\Delta A \propto F^2$, detected at 2f, ΔA reported **at peak field vs zero field** | $2\sqrt2$ |
| Unipolar square-wave field 0 → $F_0$, detected at 1f, ΔA = field-on minus field-off | $\pi/\sqrt2$ |

Why the factor 2 for the sine case: $F^2 = F_0^2\sin^2\omega t = \tfrac12 F_0^2 (1 - \cos 2\omega t)$. The 2f component has amplitude $\tfrac12\Delta A(F_0)$, and the other half is a DC offset the lock-in does not see.

**Proposed general form** (to be confirmed):

$$\Delta A_\text{mOD} = -1000\, s\, \log_{10}\!\left(1 + \frac{c_\text{ac}\, X_\text{ac}}{c_\text{dc}\, V_\text{dc}}\right)$$

where $s = \pm1$ is a sign fixed once per setup (see Sign below), and $c_\text{ac}$, $c_\text{dc}$ are instrument settings stored in the experiment metadata.

### How far the code is from each case

For $X_\text{ac}/V_\text{dc} = 10^{-3}$ the code gives 0.9995 mOD. Each proposed case gives:

| Case | ΔA (mOD), with s = +1 | code ÷ case |
| --- | --- | --- |
| log10 only, no RMS or chopper factor | −0.4341 | −2.303 |
| RMS AC, true DC | −0.6138 | −1.629 |
| RMS AC, chopped DC (lock-in R) | −0.2764 | −3.616 |
| sine field, 2f, peak-field ΔA, true DC | −1.2266 | −0.815 |
| sine field, 2f, peak-field ΔA, chopped DC | −0.5526 | −1.809 |

So depending on the setup, the current EA magnitudes are off by a factor between about 0.8 and 3.6, not just the 2.303 noted in the review.

### Sign

Physically, ΔA > 0 means the field increases absorption. The measured sign of $X_\text{ac}$ depends on the lock-in reference phase, the ±90° auto-phase window, and the detector or preamp polarity. The sign of $V_\text{dc}$ also matters, because EA currently uses the *phased X* of the Trans file, which can come out negative. Using `R (V)` (always positive) for the DC, as CD does, removes the second ambiguity.

The first needs a reference. Either record the lock-in phase for the setup, or measure a sample whose EA sign is known, and store $s$ as a setup setting. That replaces the per-plot "flip sign" workaround.

### Field (needed by K-analysis, not by ΔA itself)

Commented-out code assumed interdigitated electrodes with a 50 µm gap: $F\,[\text{kV/cm}] = 10\, V / g_{\mu\text{m}}$.

### Questions for the lab (EA)

- E1. Should EA be reported in mOD (log10, ΔOD)? If not, in what unit?
- E2. Field waveform: sine with no DC bias, sine with DC bias, or square wave? Which harmonic does the lock-in detect (1f or 2f)?
- E3. Should ΔA mean the amplitude of the detected harmonic, or the change between zero field and peak field?
- E4. How is the DC transmission measured: chopper plus lock-in (which one, 810 or 830?), or a DC voltmeter? Is the chopper in the beam during the EA scan itself?
- E5. Sign: what sign should a known sample show, and is the lock-in phase fixed per setup?
- E6. Is the voltage in the file names the amplitude, the RMS or the peak-to-peak of the applied voltage? Is the IDE gap always 50 µm?

---

## 3. Circular dichroism (CD)

### Code today

`colton_math_functions.py:18`:

$$\theta_\text{code}\,[\text{mdeg}] = \frac{32982}{\ln 10\; J_1(0.383\pi)} \cdot \frac{X_\text{ac}}{\sqrt2\, V_\text{dc}}$$

- $X_\text{ac}$ = `X (V) Phased` of the CD file (830 lock-in when both are present).
- $V_\text{dc}$ = `R (V)` of the separate Trans file, interpolated (`cd_processor.py:43`).

Earlier versions in the repo use different formulas:

| Source | Formula |
| --- | --- |
| Commented-out version and the tests (`colton_math_functions.py:151`, `tests/test_cd_processor.py:103`) | $\theta = -\dfrac{32982}{\ln 10\, J_1(0.587\pi)}\cdot\sqrt2\,\dfrac{X}{V}$ |
| Old smoothed version (`colton_math_functions.py:155`) | $\theta = \dfrac{180\cdot1000}{\pi}\cdot\dfrac{1}{0.5191}\cdot\dfrac{X}{V}$ |
| Old `plot_CD` (`plot_colton_graphs.py:657`) | current formula, DC from `Fluke (V)`, then plots $-\theta$ |

### Derivation

**Setup assumed:** monochromatic light → linear polarizer at 45° to the PEM axis → PEM with retardation $\delta(t) = \delta_0 \sin\omega t$ → sample → detector. The PEM switches the light between left and right circular polarization:

$$I(t) = \frac{I_0}{2}\Big[10^{-A_L}\big(1 + \sin\delta(t)\big) + 10^{-A_R}\big(1 - \sin\delta(t)\big)\Big].$$

(Which of L and R gets the "+" depends on the PEM orientation, ±45°. That is the sign convention.)

With $A = \tfrac12(A_L + A_R)$ and $\Delta A = A_L - A_R$, $10^{-A_{L,R}} = 10^{-A} e^{\mp \ln 10\,\Delta A/2}$, so

$$I(t) = I_0 10^{-A}\Big[\cosh\!\big(\tfrac{\ln10}{2}\Delta A\big) - \sinh\!\big(\tfrac{\ln10}{2}\Delta A\big)\sin\delta(t)\Big] \approx I_\text{DC}\Big[1 - \tfrac{\ln 10}{2}\,\Delta A\,\sin\delta(t)\Big],$$

where $I_\text{DC} = I_0 10^{-A}$ and the approximation holds for $\Delta A \ll 1$.

Jacobi–Anger expansion: $\sin(\delta_0\sin\omega t) = 2\sum_{k\ \text{odd}} J_k(\delta_0)\sin k\omega t$. The fundamental is $2J_1(\delta_0)\sin\omega t$, so the 1f signal has peak amplitude

$$I_{1f} = \ln 10\; J_1(\delta_0)\; I_\text{DC}\; \Delta A \quad\Longrightarrow\quad \Delta A = \frac{I_{1f}}{\ln 10\, J_1(\delta_0)\, I_\text{DC}}.$$

**Ellipticity.** For small ΔA, $\theta\,[\text{rad}] = \tfrac{\ln 10}{4}\Delta A$. In millidegrees:

$$\theta_\text{mdeg} = 1000\cdot\frac{180}{\pi}\cdot\frac{\ln 10}{4}\,\Delta A = 32982.1\;\Delta A .$$

32982 is this exact constant. 32980 is the usual rounded value; the code uses both.

**From measured voltages.** $I_{1f} = \sqrt2\, X_\text{ac}$ (lock-in RMS → peak) and $I_\text{DC} = c_\text{dc} V_\text{dc}$:

$$\boxed{\theta_\text{mdeg} = s\,\frac{32982}{\ln 10\; J_1(\delta_0)}\cdot\frac{\sqrt2\, X_\text{ac}}{c_\text{dc}\, V_\text{dc}}} \;=\; s\,\frac{45000}{\pi}\cdot\frac{\sqrt2\,X_\text{ac}}{J_1(\delta_0)\,c_\text{dc}\,V_\text{dc}}$$

The ln 10 cancels: $32982/\ln 10 = 45000/\pi = 14323.9$.

### The three points of disagreement

**1. The √2 multiplies, it does not divide.** If X is an RMS reading and the DC is a true DC level, the derivation multiplies by √2. The current code divides, a factor of 2 difference. Dividing is correct only if the DC reading is half the true DC level. A chopped lock-in reads 0.450 of the true DC, close to one half, which may be where the current form came from. With a chopped DC, the current code agrees with the derivation to within about 13 % (table below).

**2. PEM retardation units.** PEM controllers usually set retardation in waves $r$, so $\delta_0 = 2\pi r$:

| Argument used | $\delta_0$ (rad) | $J_1(\delta_0)$ | $J_0(\delta_0)$ | Meaning |
| --- | --- | --- | --- | --- |
| $2\pi\cdot0.383$ | 2.406 | 0.5188 | −0.0009 | 0.383 waves, the standard setting where $J_0 = 0$ (exact zero at 0.3827 waves, $J_1 = 0.5191$, the value in the old smoothed code) |
| $0.383\pi$ (current code) | 1.203 | 0.4991 | 0.6695 | treats 0.383 as half-waves; 3.8 % low if the PEM is at 0.383 waves |
| $0.587\pi$ (tests) | 1.844 | 0.5819 | 0.3143 | ≈ the maximum of $J_1$ (1.841 rad = 0.293 waves), the other common setting |

**3. Sign.** The tests carry a minus sign; the current code does not. The standard convention is CD > 0 when $A_L > A_R$. The measured sign depends on PEM orientation, lock-in phase, the auto-phase window and detector polarity, so it should be fixed once per setup with a standard of known sign, as $s = \pm1$.

### Numbers to compare

For $X_\text{ac} = 0.1$ V, $V_\text{dc} = 2$ V:

| Convention | Prefactor K (θ = K·X/V) | θ (mdeg) | ÷ current code |
| --- | --- | --- | --- |
| Current code | 20 293 | 1014.65 | 1 |
| Tests / commented-out | −34 814 | −1740.71 | −1.716 |
| Derived: √2 multiplies, 0.383 waves, voltmeter DC ($c_\text{dc}=1$) | 39 047 | 1952.33 | 1.924 |
| Derived: same, chopped lock-in DC ($c_\text{dc}=\pi/\sqrt2$) | 17 577 | 878.86 | 0.866 |
| Old smoothed version | 110 375 | 5518.76 | 5.44 |

### Assumptions

- The PEM retardation tracks the monochromator wavelength during the scan, so $\delta_0$ is constant. If the PEM is set at one wavelength and left there, $\delta_0 \propto 1/\lambda$ and $J_1(\delta_0)$ changes across the scan, which needs a wavelength-dependent correction.
- Linear dichroism and birefringence of the sample, substrate and optics are negligible in the 1f signal.
- No baseline (substrate or solvent CD) is subtracted today.
- Small-signal linearisation: valid for ΔA ≲ 0.01 (θ ≲ 330 mdeg); the error grows as $(\ln 10\,\Delta A)^2$.
- If the chopper is in the beam during the CD scan, the 1f lock-in sees the PEM signal only half the time, which adds another factor (≈ 1/2 for a 50 % chopper) *(not modelled by any version of the code)*.

### Questions for the lab (CD)

- C1. What retardation is the PEM set to (0.383 waves? 0.293 waves?), in what units does the controller display it, and does it track the monochromator?
- C2. Is the CD lock-in reading RMS (SR830 default)? Which lock-in, 810 or 830, measures the PEM 1f signal in two-lock-in files?
- C3. How is the CD's DC measured: chopper plus lock-in (`R (V)` of the Trans file), or a DC voltmeter? Is the chopper in the beam during the CD scan?
- C4. Sign convention: CD > 0 for $A_L > A_R$? Is there a reference sample with a known CD sign and magnitude in our wavelength range, to set $s$ and check the overall factor?
- C5. Should a substrate or blank CD baseline be subtracted?

---

## 4. Dissymmetry factor (gCD)

### Code today

`cd_processor.py:86`:

$$g_\text{code} = \frac{\theta_\text{mdeg}}{32980\, A}, \qquad A = -\log_{10}\frac{|V_\text{trans}|}{|V_\text{blank}|}$$

using `R (V)` of the Trans and Blank files. The result is NaN only where A is exactly 0 or non-finite. The gCD tests compute θ/A without the 32980, so they are stale; the code is consistent with the definition below.

### Derivation

Kuhn's dissymmetry factor:

$$g = \frac{A_L - A_R}{\tfrac12(A_L + A_R)} = \frac{\Delta A}{A}.$$

With $\Delta A = \theta_\text{mdeg}/32982$:

$$\boxed{g = \frac{\theta_\text{mdeg}}{32982\;A}}$$

Substituting the CD formula, the ellipticity constant cancels:

$$g = s\,\frac{\sqrt2\,X_\text{ac}}{\ln 10\;J_1(\delta_0)\;c_\text{dc}\,V_\text{trans}\;A}.$$

So g does not depend on 32982 at all, but it does depend on every CD calibration choice: √2, $J_1(\delta_0)$, $c_\text{dc}$ and $s$.

### Assumptions

- Both ΔA and A are base-10 absorbances of the same beam. A comes from the Trans (sample DC) and Blank scans with identical optics and gain, so $c_\text{dc}$ cancels inside A.
- A counts reflection and scattering losses as absorption, which makes |g| too small where those losses matter.
- g is meaningless where A is close to 0 (outside the band). It diverges there instead of being masked.

### Questions for the lab (gCD)

- G1. Confirm g = ΔA/A, the definition with ½(A_L + A_R) in the denominator, not (A_L + A_R).
- G2. Use 32982 everywhere (the exact value), or 32980?
- G3. Below what absorbance should g be masked (e.g. A < 0.05 OD, or A < some multiple of the noise)?

---

## 5. Impedance calibration

Code: `utils/colton_math.py`, `processors/impedance_calibration_processor.py`, `modeling_engines/impedance_calibration_dashboard.py`.

### 5a. Series mode

$$Z = R + jX$$

taken directly from the instrument's R and X columns.

### 5b. Parallel mode

The instrument gives admittance $Y = G + jB$. Then

$$Z = \frac{1}{Y} = \frac{G - jB}{G^2 + B^2}.$$

Correct, and covered by `test_calculate_true_z_uses_parallel_g_and_b_conjugate`.

**Silent fallback:** if the G/B columns are not found, the processor (`impedance_calibration_processor.py:177`) falls back to the R/X columns but still treats them as admittance and inverts them. That gives a wrong Z with no warning. It should raise an error.

**Convention assumed:** engineering $e^{+j\omega t}$ convention, as used by LCR meters and impedance analysers. A capacitor has $Z = 1/(j\omega C) = -j/(\omega C)$, so $X < 0$ and $B = \omega C > 0$.

### 5c. Open/short/load correction

Code (`impedance_calibration_processor.py:110`):

$$Z_\text{DUT} = Z_\text{std}\,\frac{(Z_s - Z_x)(Z_l - Z_o)}{(Z_x - Z_o)(Z_s - Z_l)}$$

with measured $Z_x$ (sample), $Z_s$ (short), $Z_o$ (open), $Z_l$ (load standard) and $Z_\text{std}$ (the "Known Load" trace, the true value of the load standard).

**Derivation.** Model the fixture as a linear two-port. The measured impedance is then a bilinear (Möbius) function of the true one:

$$Z_m = \frac{aZ + b}{cZ + d}.$$

Short ($Z = 0$) gives $Z_s = b/d$. Open ($Z \to \infty$) gives $Z_o = a/c$. Inverting:

$$Z = \frac{d}{c}\cdot\frac{Z_m - Z_s}{Z_o - Z_m}.$$

The load standard ($Z = Z_\text{std}$, measured as $Z_l$) fixes $d/c = Z_\text{std}(Z_o - Z_l)/(Z_l - Z_s)$. Therefore

$$\boxed{Z_\text{DUT} = Z_\text{std}\,\frac{(Z_o - Z_l)(Z_x - Z_s)}{(Z_l - Z_s)(Z_o - Z_x)}}$$

This is the code's expression with all four factors negated, so the code is **correct**. Checks: $Z_x = Z_s \Rightarrow 0$; $Z_x = Z_l \Rightarrow Z_\text{std}$; $Z_x = Z_o \Rightarrow \infty$. The existing test value (7.1310 + 0.2911j) matches this form.

**Assumptions:**
- The fixture (cables, probes, positions) is linear and unchanged between the standards and the sample.
- All five scans use identical frequency points. The code multiplies the arrays element by element with no interpolation. Different lengths raise an error; the same length with different frequencies gives a silently wrong result.
- $Z_\text{std}$ is the *true* impedance of the load standard at each frequency.

### 5d. Capacitance

**Code today** (dashboard line 59, processor lines 100 and 321):

$$C_\text{code} = \frac{1}{2\pi f\, Z''}$$

**Derivation, series model** ($Z = R_s + 1/(j\omega C_s)$): $Z'' = -1/(\omega C_s)$, so

$$\boxed{C_s = -\frac{1}{2\pi f\, Z''}}$$

**Parallel model** ($Y = G_p + j\omega C_p$):

$$\boxed{C_p = \frac{\operatorname{Im} Y}{2\pi f} = -\frac{Z''}{2\pi f\,|Z|^2}}, \qquad C_p = \frac{C_s}{1 + D^2},\quad D = \frac{Z'}{-Z''}.$$

Under the standard sign convention the code returns $-C_s$, which is negative for a real capacitor. The code also always returns the series capacitance, even when the experiment's circuit model is "Parallel".

**Hand check:** an ideal 1 nF capacitor at 1 kHz has $X = -159\,154.9\ \Omega$. The code gives −1.000 nF; $C_s$ above gives +1.000 nF.

### Questions for the lab (impedance)

- Z1. Which instrument records these files, and does it report X < 0 (B > 0) for a capacitor?
- Z2. Should "Capacitance" mean $C_s$ in series mode and $C_p$ in parallel mode, or always one of them?
- Z3. What is the "Known Load" file: a measurement of the load standard on a reference instrument, or a nominal value? If it is a nominal resistor, should it be entered as a number instead of a file?
- Z4. Are open, short, load, known load and sample always measured on the same frequency list?

---

## 6. Summary checklist for the lab meeting

| # | Decision | Current code | Options |
| --- | --- | --- | --- |
| 1 | EA unit and log base | 1000·ln | mOD with log10; or Δ(αd) with ln |
| 2 | EA modulation and ΔA definition | none | $c_\text{ac}$ = √2, 2√2 or π/√2 (E2, E3) |
| 3 | DC measurement (EA and CD) | raw lock-in value | $c_\text{dc}$ = 1 or π/√2 (E4, C3) |
| 4 | EA DC column | phased X | R (magnitude), as CD uses |
| 5 | PEM retardation | J1(0.383π) = 0.499 | J1(2π·0.383) = 0.519, or J1(1.841) = 0.582 (C1) |
| 6 | CD √2 direction | divides | multiplies, if lock-in is RMS (C2) |
| 7 | EA and CD sign | ad hoc, flip button | setup-level s = ±1 set from a reference sample (E5, C4) |
| 8 | Ellipticity constant | 32982 in CD, 32980 in gCD | one constant, 32982.1 (G2) |
| 9 | gCD masking | only A = 0 | threshold on A (G3) |
| 10 | Capacitance sign and model | 1/(ωZ″), always series | $C_s = -1/(\omega Z'')$; $C_p = -Z''/(\omega|Z|^2)$ (Z1, Z2) |
| 11 | Absorbance without blank | silently −log10(V) | raise an error (A2) |

## 7. Related code issues found while writing this (not formulas)

These are not physics decisions but affect the same numbers. They are listed so they get fixed in Phase 1 alongside the formulas:

- nm ↔ eV uses 1240 in every processor (`abs_processor.py:134` and others); CLAUDE.md requires 1239.84193. That is a 0.013 % shift in energy.
- `USE_830 = True` is hard-coded in the reader; the lock-in choice should be a profile or metadata setting.
- Silent substitutions: ratio ≤ 0 → 1e-9 (absorbance, gCD), DC = 0 → 1e-9 (EA temperature), missing blank → 1, impedance G/B → R/X fallback.
- AC and DC scans are combined by interpolation with no check that their wavelength ranges overlap; `np.interp` holds end values constant outside the range.
