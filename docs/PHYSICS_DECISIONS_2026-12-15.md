# Physics decisions for Phase 1: brief for the PI

Date: 2026-12-15. Status (2026-12-17): **interim answers adopted** for questions 1, 2, 3 and 5, following the recommendations below. The equations and their setup values are at the top of `processors/public/colton_math_functions.py` (`MeasurementSetup`). The final values come after the experiment-table change. Question 4 (impedance) is set aside.

Phase 1 of the restructure (`docs/ARCHITECTURE.md`) ends when all tests pass and the PI has approved golden outputs: reference results computed from real lab files, which the new code must reproduce exactly. Two things block that:

1. Five formula questions only the lab can answer (Sections 1 to 5). Until they are settled, the code cannot be fixed and those techniques cannot have golden outputs.
2. Golden outputs for the techniques whose formula is not in question (Section 6). Candidates for absorption are ready for review.

Each section gives what the code computes today, the alternatives, and what each one does to numbers from real files in `Data/`. The full derivations, with assumptions, are in `docs/PHYSICS_CONVENTIONS_DRAFT.md`; section references below point there. Results that rest on an inference rather than a confirmed fact are marked *(inferred)*.

## Decisions needed

| # | Question                                                             | Code today                                  | Recommendation                                                              | Effect on real data                                                              | Lab answer                                                                                            |
| - | -------------------------------------------------------------------- | ------------------------------------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| 1 | EA: log base, modulation and DC factors, sign                        | +1000·ln(1 + X/T)                          | −1000·s·log10(1 + c_ac·X / (c_dc·T)), with c_ac, c_dc, s set per setup | factor 0.8 to 3.6 in magnitude, plus sign (Section 1)                            | Interim, 2026-12-17: adopted with c_ac = √2, c_dc = π/√2, s = −1 (the sign plots already had). Final values after the experiment-table change. |
| 2 | CD calibration: PEM retardation, √2 direction, DC measurement, sign | 32982 / (ln10·J1(0.383π)) · X / (√2·V) | the derived form with the lab's PEM setting and DC method                   | factor 0.77 to 1.92, plus sign (Section 2)                                       | The 0.383 is the setting we usually use but we could have it somewhere that allows us to chnage that. Done 2026-12-17: `MeasurementSetup.pem_retardation_waves` (default 0.383 waves); interim c_ac = √2, c_dc = π/√2, s = +1. |
| 3 | gCD: constant and masking                                            | θ / (32980·A); tests omit 32980           | g = ΔA / A, one constant 32982.1, mask where A is small                    | 32980 vs 32982: 6×10⁻⁵ relative; the rest follows #2                          | Interim, 2026-12-17: adopted with K = 32982.1; masking threshold A_min = 0 OD until set. |
| 4 | Impedance: what the R/X columns hold, capacitance sign and model     | C = 1/(ωZ″)                               | C_s = −1/(ωZ″), C_p = B/ω; record the meter mode                        | sign of every capacitance; high-frequency rows of some files misread (Section 4) | Set aside 2026-12-17: the impedance work was a trial and is on hold. |
| 5 | Absorbance: no blank, negative signals                               | no blank: I₀ = 1; uses \|V\|               | raise an error without a blank; no \|V\|                                    | 1.80 OD becomes 3.32 OD at 400 nm without the blank (Section 5)                  | Adopted 2026-12-17: a blank is required, and signals are used as measured (A2 and A3: yes). |

---

## 1. Electroabsorption (EA)

**Code today** (`processors/public/colton_math_functions.py`, `EA`): EA = +1000·ln(1 + X/T), plotted as mOD. X is the phased lock-in X of each voltage scan; T is the phased X of the Trans file.

**Derivation** (draft §2). With T(F) = I₀·10^(−A(F)), the change in absorbance is ΔA = −log10(1 + ΔT/T). mOD is a base-10 unit, so `ln` makes values ln 10 = 2.303 times too large. On top of that, ΔT/T must be built from the measured voltages:

ΔT/T = c_ac·X / (c_dc·T)

| Factor | Value  | When                                                                            |
| ------ | ------ | ------------------------------------------------------------------------------- |
| c_ac   | √2    | lock-in X is RMS, ΔA = amplitude of the detected harmonic                      |
| c_ac   | 2√2   | sine field, quadratic response, 2f detection, ΔA = peak field minus zero field |
| c_ac   | π/√2 | unipolar square-wave field, 1f detection                                        |
| c_dc   | 1      | T measured with a DC voltmeter                                                  |
| c_dc   | π/√2 | T measured as lock-in R of chopped light (50 % chopper)                         |

**Effect on a real file.** EA voltage series of 2026-02-17 (`Data/2026-02-17`, 16 K), at 435 nm, in mOD. The alternatives use ΔA = −log10(1 + ΔT/T) with s = +1:

| Voltage      | Code    | log10 only | RMS AC, voltmeter DC | RMS AC, chopped DC | 2f sine, peak field, voltmeter DC | 2f sine, peak field, chopped DC |
| ------------ | ------- | ---------- | -------------------- | ------------------ | --------------------------------- | ------------------------------- |
| 100 V        | −0.817 | +0.355     | +0.502               | +0.226             | +1.005                            | +0.452                          |
| 200 V        | −2.788 | +1.211     | +1.714               | +0.771             | +3.434                            | +1.542                          |
| 300 V        | −5.423 | +2.355     | +3.335               | +1.498             | +6.695                            | +3.001                          |
| 350 V        | −7.285 | +3.164     | +4.481               | +2.012             | +9.009                            | +4.032                          |
| code ÷ case | 1       | −2.30     | −1.63               | −3.62             | −0.81                            | −1.81                          |

For signals this small (ΔT/T ≈ 10⁻⁴) each case is a constant factor, the same at every wavelength and voltage, so the shape of the spectra and the K-analysis exponents do not change. Absolute magnitudes, and anything compared with literature values, do.

**Sign.** At 435 nm X/T is negative: the field lowers the transmission, which the derivation reads as increased absorption (ΔA > 0). The code reports it as negative because the minus sign was removed "due to phase shift in the data". The true sign depends on the lock-in reference phase and the auto-phase window, so it should be fixed once per setup (s = ±1) from a sample of known sign, replacing the per-plot flip.

**DC column.** EA uses the phased X of the Trans file; CD uses R. In both EA series on this machine the two are identical (median ratio R / phased X = 1.0000, no negative points), so switching EA to R changes nothing here. I recommend R anyway, because a phased X can come out negative.

**Questions** (draft §2): E1 report in mOD (log10)? E2 field waveform and detected harmonic? E3 ΔA as harmonic amplitude or peak-minus-zero field? E4 how T is measured, and is the chopper in the beam during the EA scan? E5 sign reference? E6 is the voltage in the file name the amplitude, RMS or peak-to-peak?

**Recommendation.** ΔA_mOD = −1000·s·log10(1 + c_ac·X / (c_dc·T)), with c_ac, c_dc and s stored as setup settings in the experiment metadata, so the formula is the same for every setup and the numbers say which setup they came from. The values of c_ac and c_dc follow from E2 to E4; I cannot choose them from the data.

---

## 2. Circular dichroism (CD)

**Code today** (`circular_dichrosim`): θ_mdeg = 32982 / (ln10·J1(0.383π)) · X / (√2·V), with X the phased lock-in X of the CD scan and V the lock-in R of the Trans scan.

**Derivation** (draft §3). With the PEM at retardation δ₀, the 1f signal has peak amplitude ln10·J1(δ₀)·V_DC·ΔA, and θ_mdeg = 32982.1·ΔA. With an RMS lock-in (peak = √2·X) and V_DC = c_dc·V:

θ_mdeg = s · 32982 / (ln10·J1(δ₀)) · √2·X / (c_dc·V)

The three disagreements are the PEM argument (0.383π rad or 2π·0.383 rad), whether √2 multiplies or divides, and the sign.

**Effect.** θ = K·X/V, so every version differs from the code by a constant factor, the same for every file:

| Version                                                            | K        | ÷ code |
| ------------------------------------------------------------------ | -------- | ------- |
| Current code                                                       | 20 293   | 1       |
| Tests and old commented-out code                                   | −34 814 | −1.716 |
| Derived: PEM at 0.383 waves (J1 = 0.519), voltmeter DC             | 39 046   | +1.924  |
| Derived: PEM at 0.383 waves, chopped DC (lock-in R)                | 17 577   | +0.866  |
| Derived: PEM at J1 maximum (0.293 waves, J1 = 0.582), voltmeter DC | 34 814   | +1.716  |
| Derived: PEM at J1 maximum, chopped DC                             | 15 672   | +0.772  |

Each old version matches a different hardware assumption. The tests' magnitude is exactly the derived value for a PEM at the J1 maximum with a voltmeter DC (J1(0.587π) = 0.58186). The current code is about 13 % below the derived value for 0.383 waves with a chopped lock-in DC. So the question is which setup the lab actually uses, not which algebra is right.

**No raw CD data here.** `Data/` holds no CD scans. The lab's compiled CD temperature series (three samples) hold results only, with no record of which formula produced them. A CD golden set needs one raw CD experiment (CD scan, Trans, Blank) from the lab.

**Questions** (draft §3): C1 PEM retardation, in what units, and does it track the monochromator? C2 which lock-in reads the PEM 1f signal, and is it RMS? C3 how is the DC measured, and is the chopper in the beam during the CD scan? C4 sign convention, and is there a reference sample of known CD? C5 subtract a substrate CD baseline?

**Recommendation.** Use the derived form with δ₀, c_dc and s as setup settings, and check the overall factor once against a reference sample of known CD (C4). That check matters more than the algebra: a trapezoidal chopper waveform changes the factor, and a PEM that does not track the wavelength changes it differently at each wavelength.

**Tests.** Done 2026-12-17: the three CD/gCD tests were rewritten from the adopted formula with hand-calculated values, and the `PENDING_CD_DECISION` marker is gone.

---

## 3. Dissymmetry factor (gCD)

**Code today** (`cd_processor.py`): g = θ_mdeg / (32980·A), with A from the Trans and Blank scans.

**Derivation** (draft §4). g = ΔA / A with A = ½(A_L + A_R). Since ΔA = θ_mdeg / 32982.1, the ellipticity constant cancels if CD and gCD use the same one.

**Effect.** CD uses 32982 and gCD 32980: a relative difference of 6×10⁻⁵, negligible. The gCD tests compute θ / A with no constant at all, a factor of 32980 off, so the tests are wrong, not the code. Every CD calibration choice from Section 2 carries into g unchanged.

**Questions:** G1 confirm g = ΔA / A (½(A_L + A_R) in the denominator). G2 one constant, 32982.1? G3 below what absorbance should g be masked rather than diverge?

**Recommendation.** Compute g directly as ΔA / A from ΔA, with one constant 32982.1 in the constants module, and mask g where A is below a threshold the lab sets.

---

## 4. Impedance calibration

This section has three findings from the real files besides the formula question. One of them is a regression I introduced in Phase 1 item 9.

### 4a. The R and X columns do not always hold R and X

The meter's csv files have the columns `F (Hz), Z, Phi (or Theta), R, X, L, C`. In the capacitor files in `Data/`, the R and X columns often hold conductance G and susceptance B in siemens, and in some files their meaning changes partway through the frequency sweep:

| File                                  | Z and phase columns       | R and X columns hold                        | C from the data, 1 kHz to 1 MHz |
| ------------------------------------- | ------------------------- | ------------------------------------------- | ------------------------------- |
| `82pF n=3.csv`                      | \|Y\| in S, phase +90°   | G, B in every row                           | 82.43 to 82.31 pF               |
| `2026-07-10/JustCapacitor3 n=5.csv` | \|Y\| in S, phase +89°   | G, B in every row                           | 931.5 to 881.3 pF               |
| `2026-07-10/JustCapacitor2 n=5.csv` | \|Z\| in Ω, phase −89° | G, B up to 155 kHz; R, X in Ω from 179 kHz | 931.7 to 881.4 pF               |
| `2026-07-10/JustCapacitor n=5.csv`  | \|Z\| in Ω, phase −90° | G, B up to 133 kHz; R, X from 155 kHz       | 995.3 to 953.8 pF               |

"C from the data" is B/ω in the G/B rows and −1/(ωX) in the R/X rows. The two agree where they meet, and the file named 82 pF gives 82.4 pF. Hand check, `82pF n=3.csv` at 3323.2 Hz: the X column holds 1.721×10⁻⁶, and 1.721×10⁻⁶ / (2π·3323.2 Hz) = 82.4 pF. JustCapacitor2 and JustCapacitor3 give the same capacitance (931.7 and 931.5 pF at 1 kHz), so they look like one capacitor measured in two modes *(inferred)*.

In the mixed files the switch happens where |Z| falls through about 1.1 kΩ (1147 → 990 Ω and 1233 → 1055 Ω). That looks like the meter choosing a parallel equivalent for high impedances and a series one for low *(inferred)*. When the whole file is in admittance mode, the Z column also holds |Y|, so the file alone cannot always tell the two cases apart; only the phase sign hints at it, and that depends on the sample.

### 4b. The Series/Parallel choice saved with an experiment is not used

The experiment editor saves the circuit model under `parameters.circuit_model`. The processor reads `global_settings.circuit_model`, which nothing writes, and defaults to Parallel. So every impedance experiment is processed as Parallel, whatever the user picked. This is a code bug, not a formula question; it gets fixed with 4c.

### 4c. Regression from Phase 1 item 9

Item 9 made Parallel mode raise an error when a file has no columns named G and B, on the assumption that R and X columns hold impedance. The real files hold G and B under the R/X headers, and with 4b every experiment runs as Parallel. So **the 1.x app currently cannot load the lab's impedance files**: the experiment "test Z_C" fails with "Parallel circuit model needs conductance G and susceptance B columns". Before item 9, Parallel read R/X as G/B, which is right for the G/B rows and wrong for the R/X rows of mixed files.

**Update 2026-12-17:** the pre-item-9 reading is restored, so the lab's files load again. When Parallel mode reads R/X as G/B, the Analysis tab shows a warning that names the files. The R/X rows of mixed files are still wrong, and 4b is still open.

What each path gives for `JustCapacitor2 n=5.csv`:

|                                                       | 1.02 kHz (G/B row) | 1.06 MHz (R/X row) |
| ----------------------------------------------------- | ------------------ | ------------------ |
| From the data                                         | +931.7 pF          | +881.4 pF          |
| 1.x Parallel, before item 9 and again from 2026-12-17 | −931.8 pF         | 2.6×10⁷ pF       |
| 1.x Series                                            | 2.6×10¹³ pF     | −881.4 pF         |
| 1.x Parallel, 2026-12-15 to 12-17                     | error              | error              |

### 4d. Capacitance sign and model

**Code today:** C = 1/(2πf·Z″), always the series form.

**Derivation** (draft §5d). For Z = R_s + 1/(jωC_s), Z″ = −1/(ωC_s), so C_s = −1/(ωZ″). For Y = G_p + jωC_p, C_p = B/ω = −Z″/(ω|Z|²).

**Evidence for the minus sign.** In the four files of 4a, all 55 rows that hold R and X have X < 0, and all 236 rows that hold G and B have B > 0 (rows the meter marks as over range, phase ±200°, excluded; 10 low-frequency rows fit neither pattern). Wherever 1.x interprets the columns correctly it returns a negative capacitance (−82.43 pF for the 82 pF capacitor), so the code is missing the minus sign.

**Questions** (draft §5): Z1 which instrument and software write these files? Z5 (new) what decides whether the R/X columns hold G/B, and can the mode be written into the file? Z2 should "Capacitance" be C_s in series mode and C_p in parallel mode? Z3 what is the "Known Load" file? Z4 are all scans always on the same frequency list?

**Recommendation.**

- Formula: C_s = −1/(ωZ″) in series mode and C_p = B/ω in parallel mode.
- Columns: interpret each row from the meter's recorded mode once Z5 is answered. Until then, either restore the pre-item-9 reading (Parallel reads R/X as G/B, with a visible warning that it assumes this), or keep the error. The first makes the lab's files load again in 1.x, but gives wrong values for the R/X rows of mixed files above about 150 kHz.
- Fix 4b so the saved circuit model is used.

---

## 5. Absorbance without a blank

**Code today** (`abs_processor._calculate_absorbance`): A = −log10(|V_sample| / |V_blank|). With no blank file, V_blank = 1, so A = −log10(V_sample in volts).

**Effect.** For the experiment "ABS test" (`Data/2026-05-06`), at 400 nm: 1.803 OD with the blank, 3.316 OD without it. The no-blank range is 1.13 to 3.32 OD, against 0.095 to 1.80 OD with the blank. The result depends on the detector gain, so it is not an absorbance.

**The |V|.** Taking absolute values turns a negative (mis-phased) sample or blank signal into a valid-looking absorbance. None of the four sample and blank files used for the golden candidates has a negative point, so it does not affect them.

**Questions** (draft §1): A1 is the blank the bare substrate or an empty beam? A2 raise an error when there is no blank? A3 (new) drop the |V|, so a negative signal becomes a gap with a warning, as zero or negative ratios already do?

**Recommendation.** Yes to A2 and A3.

---

## 6. Golden outputs: candidates ready for review

`tools/golden.py` runs the 1.x processor on an experiment and stores, in `golden_candidates/<technique> - <experiment>/`:

- `trace_N.csv`: wavelength (nm) and the computed quantity at full precision, before display options (smoothing, cropping, offsets, normalisation);
- `manifest.json`: the SHA-256 of every input file, the technique, the formula, the code commit, the tolerance (relative 10⁻¹², NaN positions must match) and a status, `"candidate"`.

`py tools/golden.py verify` recomputes every set and reports OK or the differences. The sets are derived from lab data, so they are not in git (`golden_candidates/` is ignored) until the PI decides where they should live.

**Ready for review: Absorption.** This formula is not in question (with a blank, A = −log10(V_sample / V_blank), blank interpolated onto the sample wavelengths).

| Set                   | Inputs                                         | Points | Range         | A (OD)         |
| --------------------- | ---------------------------------------------- | ------ | ------------- | -------------- |
| Absorption - ABS test | `2026-05-06`: Transmission 16 K, Blank 295 K | 251    | 350 to 600 nm | 0.095 to 1.803 |
| Absorption - sdjfsjdf | `2026-02-17`: Trans 16 K, Blank 16 K         | 251    | 350 to 600 nm | 0.085 to 1.093 |

"ABS test" pairs a 295 K blank with a 16 K sample, so it checks the code, not a physical spectrum. Both sets verify.

**Not yet possible:**

- EA Voltage and EA Temp Series: wait for decision 1.
- CD Series: waits for decisions 2 and 3, and needs a raw CD experiment from the lab.
- Impedance Calibration: waits for decision 4.
- ABS Temp Series: same formula as Absorption, but no experiment for it on this machine. One experiment from the lab is enough.

**How to approve a set.** Plot `trace_0.csv` against what you expect for that sample, then in its `manifest.json` set `"status": "approved"` and `"approved_by": "<name>, <date>"`. From then on the 2.0 code must reproduce the set within the tolerance (Phase 3's exit), and any change to an approved number needs a new decision.

**Questions for the PI:**

- P1. Are the two absorption candidates acceptable references, or should they come from a published dataset?
- P2. Where should approved sets live: in the repository (which then holds lab-derived data), or on lab storage, with the tests skipping when they are absent?

---

## 7. What happens after the answers

For each approved formula:

1. The formula and its derivation go into the docstring in `processors/public/colton_math_functions.py` (1.x), and later `core/conventions.py` (2.0).
2. A test with a hand-calculated value is added.
3. Any stale tests are rewritten. For CD and gCD, the `PENDING_CD_DECISION` marker is removed.
4. Candidate golden sets are made from real files and sent for approval.

Phase 1 is done when all tests pass (on 2026-12-17: 198 pass, none expected to fail) and the PI has approved golden sets for every technique. EA and CD golden sets wait for the final setup values.
