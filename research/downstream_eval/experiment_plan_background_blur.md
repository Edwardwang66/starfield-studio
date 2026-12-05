# Experiment plan: background and blur correction of smartphone night-sky photos, and their effect on star detection

ECE 253 · 2026-11-20 · This file replaces the denoising and "false-star rejection" parts of the earlier plan

## 0. One-page overview

**Scope**: two artifacts only, the **sky background** (B) and the **optical blur** (I). Denoising N, false-star rejection (catalogue purity), the SEP detector and the FROC against the Canon catalogue are all dropped.

**Downstream program**: photutils **DAOStarFinder** (an off-the-shelf algorithm, parameters fixed for every configuration).

**Two downstream tasks**, one per artifact:

| Downstream task | Question it answers | Mainly for | Truth |
|---|---|---|---|
| T1 faint-star detection | How faint a star can be found at the same false-alarm level | background B | single stars injected into the raw frame |
| T2 close-pair resolution | How close two stars can be and still be split into two | blur I | star pairs injected into the raw frame |

**Three methods per artifact** (course requirement: at least two, one of them conventional, plus an improvement of an existing method for our own data):

| Artifact | Conventional | AI | Improvement for our dataset (our method) |
|---|---|---|---|
| Background B | quadratic polynomial surface fit (poly2) | GraXpert background extraction (BGE 1.0.1, frozen) | polynomial + thin-plate-spline residual (P+R): improves the conventional method for light domes and horizon glow that a quadratic cannot follow on phone skies |
| Blur I | star-layer Wiener deconvolution, whole-frame PSF (wglob) | GraXpert stellar deconvolution (deconv-stellar, frozen) | star-layer Wiener + **zoned PSF map pooled across frames** (wmap): improves the conventional method for lens aberrations that vary across the field |

**Whole system**: B ∈ {none, poly2, gx, pr} × I ∈ {none, wglob, gxdec, wmap}, 16 configurations, each scored on T1 and T2.

**Decision**: guardrails first (star flux, position and shape not damaged), then the main metric (T1 depth Δm, T2 resolved separation s50). Parameters are tuned only on development and validation frames; after freezing, the test frames are run once.

---

## 1. Data

### 1.1 Our own data

- **Phone**: iPhone 18 Pro Max ProRAW, 48 mm equivalent, 1 s, ISO 16000; Anza-Borrego, night of 2026-11-16, one star field.
- Both tasks use **injected stars as truth and need no Canon**, so every phone frame with a normal sky is usable, including the 4 pairs with a trailed Canon (only the Canon is trailed; the phone frame is fine).

| Use | Frames (i = input.tiff exists, D = rebuilt from DNG) | Count |
|---|---|---|
| dev: build the PSF map, tune method internals | 4094 i, 4095 D, 4096 i, 4097 i, 4098 i, 4102 i, 4103 i, 4105 i, 4107 D, 4108 D | 10 |
| val: choose parameters, the final configuration and the threshold rule | 4109 i, 4110 i, 4111 D, 4113 D, 4114 i, 4115 i, 4117 i | 7 |
| test: run once after freezing | 4119 D, 4120 i, 4121 i, 4122 D, 4127 D, 4129 D, 4130 D, 4131 D, 4132 i, 4134 D, 4135 i, 4144 i | 12 |
| cloudy frames (optional stress test) | 4100 i, 4125 D, 4137 i, 4138 i | 4 |

- The split keeps the time boundary of the original plan (≤ 4117 dev/val, ≥ 4119 test). Neighbouring frames see highly correlated sky, so patches must not be split at random.
- Test frames 4120, 4121, 4132 and 4144 appeared in the midterm slides; the other 8 were never used. The report states this separately.
- **Rebuilding from DNG**: decoded as in the dataset README (rawpy linear, camera white balance, no auto-brightness, scaled to [0, 1]). Checked on 4096: identical to the existing input.tiff pixel by pixel (max difference 3e-8). Rebuilt frames use the full 4032×3024 frame with sensor origin (0, 0); for input.tiff frames the origin comes from `crop_xywh_on_phone_grid` in `run_results.json`.
- DNG location: the phone folder under `E:\ece253\dataset\photo\` on the original machine (`SYSEVAL_DNG` in `syseval/config.py`).

### 1.2 Existing (public) data: a course requirement to fulfil

The course asks for "an existing dataset in addition to the collected data". Two options; pick one for the report:
1. **External validation of the background methods**: public phone night-sky images (e.g. Pixel 4a) are already listed in `E:\ece253\benchmark\external_manifest.csv`. Inject known gradients as in repro experiment B and compare the three background methods. **Check the source and licence of these data first, and cite them in the report.**
2. **Existing resources used by the methods**: GraXpert's pretrained models. This only counts as "an existing implementation", not a dataset, so option 1 must be done.

### 1.3 Role of the Canon

The downstream tasks do not use the Canon. It is used optionally in two places: a real-sky check of the background methods (repro experiment C, mostly vignetting, qualitative only), and a crop of the same region from the phone, the Canon and each output for the report.

---

## 2. Background artifact (B)

### 2.1 Problem
The sky brightness of a phone frame varies slowly with position: light domes, horizon glow and vignetting add up. On the raw frame, the P90−P10 of the 12×12 star-masked cell grid is about 28% of the sky level; vignetting is about −19% at radius 0.5 and about −34% at 0.75 (repro self-calibrated flat field).

Effect on DAOStarFinder: its kernel sums to zero, so ranking is not affected by a slowly varying background. But **the threshold is set from the global sigma-clipped standard deviation**, which the gradient inflates; the threshold rises and faint stars are lost. Background removal therefore mainly affects T1.

### 2.2 Three methods (common output convention: corrected = Y − B + median(B), per channel)

| Code | Method | Implementation | Existing results (repro) |
|---|---|---|---|
| `poly2` conventional | 12×12 cell medians after star masking, 6-term quadratic least squares | `skybg.core.bg_poly2` | simulation A 9.08%; injected gradient B 7.71%; real-frame held-out cells RMS 4.33% |
| `gx` AI | GraXpert BGE 1.0.1, official preprocessing (resize to 240×240, MAD normalisation), smoothing 0, subtraction mode | `skybg.gx.background` (max difference to official 3.2.0a3: 1.2e-7) | A 4.70%; B 24.46%; 4.23% |
| `pr` improved | same cells and quadratic, then a thin-plate spline on the cell residuals, smoothing by 5-fold cross-validation | `skybg.core.bg_poly2_tps` (already wired into system_eval) | A 1.72%; B 2.36%; 1.41% |

**Why the improvement (for the report)**: by background shape, the quadratic surface errs by 21–63% on light domes and smooth random fields (repro A/B per-family table), and real phone frames keep 4.3% RMS after a quadratic fit; the thin-plate-spline residual brings this to about 1.4%.

**Optional 4th row**: an improved GraXpert variant (smaller star-masked block medians + quadratic residual, already in repro: B error 24.5% → 15.0%). Add it if time allows, as an "improved AI method" control.

### 2.3 Module-level metrics for the background (diagnostic, not downstream)
- P90−P10 of the star-masked cells / sky level (smaller = flatter)
- Error in recovering injected gradients (repro experiment B, done)

---

## 3. Blur artifact (I)

### 3.1 Problem (measured)
- Phone star FWHM about 6.0 / 4.6 px (major/minor), axis ratio 1.21–1.29.
- The elongation direction varies across the field: the "direction coherence" R (0 = random directions, 1 = all aligned) is only 0.08–0.55 per frame. So it is a lens aberration, not motion blur.
- Consequence: stacking all stars of a frame into one PSF makes it rounder (5.07×4.94 px), and deconvolving with it cannot correct the local elongation. The midterm "per-frame 2×2 zoned PSF" mostly fell back to the whole-frame PSF because there were too few stars (only 4, 5, 34 and 44 usable stars in the four quadrants of 4096).

Downstream effect: the larger the stars, the more easily two close stars merge into one. Deblurring therefore mainly affects T2.

### 3.2 Three methods

| Code | Method | Key points |
|---|---|---|
| `wglob` conventional | star-layer Wiener deconvolution (midterm method) | PSF stacked from bright isolated stars of this frame; G = (1+k)·H0·H* / (\|H\|² + k), target a 4.5 px Gaussian, DC gain 1; only the star layer inside the star mask is filtered, the background is untouched; k = 0.003 (chosen on 4096 and 4102, re-checked on val). Implemented |
| `gxdec` AI | GraXpert stellar deconvolution (deconv-stellar, frozen weights) | psfsize = measured FWHM of this frame's bright stars (geometric mean); strength compared on val at 0.25 / 0.5 / 0.75. The model must be downloaded first (Section 6) |
| `wmap` improved | star-layer Wiener + **zoned PSF map pooled across frames** | see 3.3 |

**Implementation details of GraXpert deconvolution (from the source `graxpert/deconvolution.py`, 3.2.0a3)**:
- Tiles of 512 px with stride 448. Each tile: subtract the minimum, take the log, standardise, run the network, invert the transform; finally clip to [0, 1].
- psfsize is mapped to (FWHM/2.355 − 1.5)/3 and clipped to 0.05–0.95, i.e. usable FWHM of about 3.9–10.2 px. The phone's 5.4–6.0 px is in range.
- strength is multiplied by 0.95 internally.
- Record the model version and the time per frame.

### 3.3 How the improved method `wmap` works
Rationale: same lens, same night, fixed focal length, so the aberrations are fixed in **sensor coordinates**. One frame does not have enough stars, but many frames together do.

1. **Build the PSF map (dev frames only, 10 frames)**: in each frame pick bright, unsaturated, isolated stars (matched-filter SNR ≥ 50, saturation level 0.8, no other ≥5σ star within 20 px), convert to sensor coordinates (frame coordinates + sensor origin), assign them to 4×3 zones (about 1000×1000 px each), and stack the normalised star images of each zone into one PSF. Expect tens to hundreds of stars per zone. Zones with fewer than 15 stars use the mean of their neighbours. Save to `out/psfmap.npz`.
2. **Per-frame scale correction**: focus and seeing change slightly between frames (frame FWHM 4.6–6.5 px in the manifest). Measure the overall FWHM from this frame's bright stars, compare it with the mean FWHM of the PSF map, and scale the PSF map accordingly. Only the size changes, not the shape.
3. **Deconvolution**: each zone uses its own PSF in a Wiener filter (same star layer, k and target kernel as `wglob`), and zones are blended with smooth weights that sum to 1. The only difference from `wglob` is the spatial PSF model, so any difference can be attributed to the zoned PSF map.
4. **Validate the PSF map itself** (on val frames): hold out some bright stars, compare the star shape the map predicts with the measured shape of these stars (FWHM, axis ratio, elongation direction), and compare with the whole-frame PSF.

**Optional**: Richardson–Lucy (scikit-image, damped) as a second conventional method, if time allows.

### 3.4 Module-level metrics for the blur (diagnostic)
Bright-star FWHM major/minor, axis ratio, dark-ring depth (most negative mean of the outer ring of bright stars / peak).

---

## 4. Downstream tasks

### 4.1 Common setup
- **Detector**: `photutils.detection.DAOStarFinder`, fwhm = 5.4 px, used as in the tutorial (threshold from the global sigma-clipped median and standard deviation; the median is subtracted before detection). Candidates are kept down to 2.5σ so that thresholds can be swept.
- **⚠ `min_separation` must be set explicitly**: photutils 3.x (3.1.1 here) defaults to min_separation = 2.5×FWHM = 13.5 px, i.e. only one star is kept within 13.5 px, which would break T2 entirely. It is fixed at **0** (the behaviour before photutils 3.0: local maxima decided by the kernel size only) for every configuration.
- **Injection** (into the raw phone frame, before any processing):
  - star shape = mean image of the 5 bright isolated real stars nearest to the site, not the PSF model of any restoration method;
  - brightness defined by the matched-filter SNR on the raw frame: F = SNR · σ_mf / Σ(p·k), where k is a 5.4 px Gaussian kernel and σ_mf the robust standard deviation of the filtered image (which includes the spatial correlation of the ProRAW noise);
  - random sub-pixel positions; ≥ 48 px from the frame edge, ≥ 15 px from any ≥3σ peak of the raw frame, ≥ 40 px between injected sources;
  - fixed random seed per frame; every configuration gets the same injections.
- Each configuration runs once on the **raw frame (base)** and once on the **injected frame (inj)**.
- **False-alarm control (replaces the Canon-based method): the inverted frame.**
  - Invert the base output of each configuration (−Y) and run the same DAOStarFinder. Stars are positive, so every detection on the inverted frame is a "peak" made by noise or processing artifacts; their density estimates the false-alarm rate. This is not affected by stars the Canon misses.
  - **Equal-false-alarm operating point**: let A₀ (per MP) be the inverted-frame detection density of the raw frame at 5σ. Each configuration sets its own threshold so that its inverted-frame density also equals A₀, and T1 and T2 are scored at that threshold.
  - The inverted frame only catches "negative artifacts" (e.g. dark rings from deconvolution). Positive artifacts (bright stars broken into fragments) are covered by the "bright-star fragments" guardrail in 4.4.
- Results at the detector's default 5σ are also reported, as a supplement, not for decisions.

### 4.2 T1 faint-star detection (mainly for B)
- **Injection**: 6 levels × 20 single stars per frame, SNR = 2, 3, 4.5, 6.5, 10, 15.
- **Matching**: an injected star is recovered if a detection lies within 3 px (one-to-one, by detection score from high to low). Sites that already have a detection on the base frame count as confused and are dropped for every configuration.
- **Metrics**:
  - recovery per level;
  - **SNR50**: the SNR at 50% recovery, log-interpolated between neighbouring levels;
  - **depth gain Δm = 2.5·log10(SNR50_raw / SNR50_config)** in magnitudes; positive means fainter stars are found;
  - Δm per frame, and the number of frames that improve and that get worse.

### 4.3 T2 close-pair resolution (mainly for I)
- **Injection**: 80 pairs per frame: separation s = 3, 4, 5, 6, 7, 8, 10, 12 px, brightness ratio (secondary/primary) 1:1 and 1:3, 5 pairs per combination. Primary SNR = 30 (both components are detected reliably on their own, so a failure can only come from blending). Random orientation and sub-pixel position.
- **Control singles**: 40 more single stars per frame, each as bright as a whole pair, to measure how often a single star is falsely split in two.
- **"Resolved"**: each component has a different detection within r = clip(0.4·s, 1.0, 2.0) px, matched one-to-one.
- **Metrics**:
  - resolved fraction per separation (two curves, 1:1 and 1:3);
  - **s50**: separation at 50% resolved, linear interpolation;
  - **Δs50 = s50_raw − s50_config** (px, positive is better), also expressed in units of the raw FWHM;
  - change of the resolved fraction at a separation of about 1 FWHM (6 px), in percentage points;
  - false-split rate of single stars.

### 4.4 Guardrails (a configuration that exceeds any of them cannot be chosen, however good its main metric)

| Guardrail | How it is measured | Limit |
|---|---|---|
| Bright-star flux | at bright isolated real stars of the raw frame, 10 px aperture (sky from a 13–17 px annulus), output / raw | 0.95–1.05 |
| Injected-star flux | aperture flux on the difference "injected output − base output", relative to the raw configuration, levels SNR ≥ 6.5 | median change per level ≤ 5% |
| Position | injected singles recovered both in raw and in the configuration, median centroid error | at most 0.5 px worse than raw |
| Dark ring | most negative mean of the outer ring (4–12 px) of bright stars / peak | ≥ −5% |
| False splits | share of T2 control singles detected as two or more | at most 2 percentage points above raw |
| Bright-star fragments | extra detections within 25 px of bright stars (score ≥ 50) | at most 1.5× raw |

### 4.5 What counts as good

| Result | Good | Neutral | Bad |
|---|---|---|---|
| T1 Δm | ≥ +0.10 mag, and most frames improve | −0.10 to +0.10 | ≤ −0.10 |
| T2 Δs50 | ≥ +0.5 px, and ≥ 10 points more resolved at s ≈ 6 px | in between | ≤ −0.5 px |

---

## 5. Experiment matrix and report tables

### 5.1 Configurations to run
- **Whole system**: B ∈ {none, poly2, gx, pr} × I ∈ {none, wglob, gxdec, wmap}, 16 configurations, scored on T1 and T2.
- **Background module table**: the 4 rows with I = none (none, poly2, gx, pr). Main metric T1; T2 listed too.
- **Blur module table**: B fixed to the best background method on val (expected pr), the 4 rows of I (none, wglob, gxdec, wmap). Main metric T2; T1 listed too. Also the same 4 rows with B = none, to show that the conclusion does not depend on the upstream module.
- **Ablation**: the final configuration B\*+I\* against "B\* only", "I\* only" and "neither".

### 5.2 Main table in the report (one row per configuration)
T1: SNR50, Δm, frames better/worse | T2: s50, Δs50, resolved fraction at s ≈ 6 px, false-split rate | guardrails: bright-star flux ratio, injected-star flux change, centroid error, dark ring, fragments | diagnostics: background P90−P10, bright-star FWHM major/minor | seconds per frame

### 5.3 Statistics
- 12 test frames. Compute Δm and Δs50 per frame, then report the median and a **95% confidence interval from resampling frames (bootstrap)**. Single injected stars are not treated as independent samples.
- Binomial errors on the recovery per level.

### 5.4 Selection rule (written into the config before looking at the test frames)
1. Select on validation frames only.
2. For each module: guardrails first, then the best main metric (B: Δm on T1; I: Δs50 on T2).
3. Whole system = best B + best I; freeze `config.py` (keep a dated copy), then run the test frames once.

---

## 6. How: code changes (on `E:\253_project\system_eval`)

| File | Change |
|---|---|
| `pyproject.toml` | add `rawpy` |
| `syseval/config.py` | new frame split (Section 1.1); `dao_min_separation = 0`; T2 injection parameters (separations, ratios, pairs per group, primary SNR, number of control singles); `gxdec_strength`; PSF map with 4×3 zones and at least 15 stars per zone; remove the Canon and FROC parameters (`budgets`, `edge_margin`, ...) |
| `syseval/frames.py` | read input.tiff if present (origin from run_results.json), otherwise decode the full DNG (origin (0, 0)) |
| `syseval/modules.py` | add `b_poly2` (`bg_poly2` per channel); add `i_gxdec` (calls GraXpert, see below); add `i_wmap` (reads `out/psfmap.npz`); remove the N methods, or keep them but stop running them |
| `syseval/psfmap.py` (new) | build the PSF map from dev frames; per-frame scale correction; held-out-star validation |
| `syseval/inject.py` | add pairs and control singles to the single stars; output table gains `kind` (single / pair_a / pair_b / control), `pair_id`, `sep`, `ratio` |
| `syseval/detect.py` | keep only DAOStarFinder, pass `min_separation`; add inverted-frame detection |
| `gx_deconv_worker.py` (new) | runs in GraXpert's environment: read .npy, call `graxpert.deconvolution.deconvolve(image, ai_path, strength, psfsize)`, write .npy |
| `run.py` | per frame: base and inj images; DAOStarFinder on base (positive and inverted) and inj (positive); save catalogues and measurements; no more SEP or Canon reference |
| `report.py` | rewrite scoring: inverted-frame false-alarm curve → equal-false-alarm threshold → T1 (SNR50, Δm) → T2 (resolved fraction, s50, false splits) → guardrails → per-frame table, bootstrap, figures (recovery curve, resolution curve) → `out/REPORT.md` |

**Calling GraXpert deconvolution**: GraXpert is installed in `E:\ece253\tools\gx` (3.2.0a3). Run the worker with its own Python, to avoid dependency conflicts between the two environments:

```powershell
E:\ece253\tools\gx\Scripts\python.exe gx_deconv_worker.py in.npy out.npy --strength 0.5 --psfsize 5.6
```

**Download the model first**: `deconvolution-stars-ai-models` is empty for now. Run the command line once on any FITS file and GraXpert downloads the latest model (needs internet):

```powershell
E:\ece253\tools\gx\Scripts\graxpert.exe some_frame.fits -cmd deconv-stellar -strength 0.5 -psfsize 5.6 -output test_out
```

The model is stored in `%LOCALAPPDATA%\GraXpert\GraXpert\deconvolution-stars-ai-models\<version>\`; state the version in the report.

**Running**:

```powershell
cd E:\253_project\system_eval
uv run python -m syseval.psfmap --split dev
```

```powershell
uv run python run.py --split dev,val --B none,poly2,gx,pr --I none,wglob,gxdec,wmap --workers 3
```

```powershell
uv run python report.py --split dev,val
```

Test frames (after freezing):

```powershell
uv run python run.py --split test --B none,poly2,gx,pr --I none,wglob,gxdec,wmap --workers 3
```

```powershell
uv run python report.py --split test
```

**Compute estimate**: earlier, 24 configurations × 5 frames took about 8 minutes (3 processes). Now 16 configurations × 29 frames, about 1–1.5 hours without GraXpert deconvolution. The CPU time of GraXpert deconvolution is unknown: **time it on one frame on day 1**. If it takes minutes per image:
- prefer the GPU for GraXpert (RTX 2060, `-gpu true`);
- otherwise run `gxdec` only with B ∈ {none, best B}, skip the other combinations and say so in the report.

---

## 7. Schedule (working days)

| Day | Work | Result expected that day |
|---|---|---|
| 1 | frame loading (incl. DNG decoding), new split; DAOStarFinder with min_separation = 0; inverted-frame false alarms; download the GraXpert deconvolution model and time it on one frame | inverted-frame false-alarm curve of the raw frame; T1 rerun with the new false-alarm method, to check whether the earlier "P+R about +0.2 mag" still holds |
| 2 | T2: pair and control-single injection, resolved test, s50 | resolution curve of the raw frame (expected s50 about 5–7 px); false-split rate of the raw frame |
| 3 | background: wire in poly2; run the background module table on dev and val | background module table (T1 first) |
| 4 | blur: build the PSF map and validate it on held-out stars; wire in GraXpert deconvolution; choose k and strength on val | PSF map validation; blur module table (T2 first) |
| 5 | all 16 configurations on dev + val; pick the final configuration with the rule of 5.4; freeze the config | frozen config and the validation main table |
| 6 | run the test frames once; bootstrap intervals; figures | final main table, two curve figures, same-region crops |
| 7–9 | write the report | first draft |

---

## 8. Expected results and risks

### 8.1 Expectations from existing results
Earlier, on 5 dev and val frames (false alarms anchored on the Canon catalogue; to be remeasured with the new method), DAOStarFinder gave:
- T1: P+R about +0.23 mag, GraXpert +0.19 mag, whole-frame and local Wiener ≈ 0.
- Bright-star FWHM after Wiener: from 6.0/4.6 px to about 5.6/4.45 px, all guardrails passed.

| | Expectation |
|---|---|
| B on T1 | clearly useful (about +0.2 mag); expected pr ≥ gx > poly2 |
| B on T2 | essentially no effect |
| I on T1 | essentially no effect |
| I on T2 | **unknown, the largest uncertainty of this plan.** wglob makes stars only about 7% narrower, so the gain may be small. wmap should beat wglob if it corrects the local elongation. gxdec untested |

### 8.2 Risks and mitigations

| Risk | Mitigation |
|---|---|
| every deblurring method gains little on T2 | report it as is; analyse why (phone stars are only about 1.1× the target width); use the safer title (Section 9) |
| GraXpert deconvolution too slow, or the model download fails | use the GPU, or narrow the gxdec configurations; if the download fails, say so in the report and use Richardson–Lucy as the second method |
| focus drifts between frames, so the pooled PSF map is inaccurate | per-frame scale correction; the held-out-star validation shows the map error directly |
| the inverted frame misses positive artifacts | bright-star fragment guardrail; inspect a few crops after deconvolution by eye |
| the value of min_separation affects T2 | fixed at 0 beforehand for every configuration; stated in the report |
| the test set is still one night, one field | claim only "holds within one night"; other nights are future work |

---

## 9. Report structure and title

**Title** (two artifacts, two downstream tasks):
- Preferred: **Deeper and Sharper: Background and Blur Correction for Star Detection in Smartphone Night-Sky Photos**
- If the T2 gain is small: **Does Image Restoration Help Find Stars? A Downstream Evaluation of Background and Blur Correction on Smartphone Astrophotography**

**Sections**:
1. Introduction: the two degradations of phone night-sky photos; why image quality alone is not enough
2. Data: our paired data, DNG rebuilding, frame split; existing public data (Section 1.2)
3. Methods: three background and three blur methods; the improvements and the data behind them (Sections 2.2, 3.1, 3.3)
4. Downstream tasks and metrics: DAOStarFinder; T1, T2; inverted-frame false-alarm control; guardrails; selection rule
5. Results: background module table, blur module table, 16-configuration system table, ablation; two curve figures; same-region crops
6. Discussion:
   - why background removal only helps T1 (the global threshold raised by the gradient);
   - how much deblurring gains on T2 and why not more (the detector's own convolution; phone stars are not that blurred to begin with);
   - effect of detector parameters (min_separation) on the conclusions;
   - limits of one night of data
7. Conclusion and future work: other nights and devices; Gaia catalogue for real-star completeness; GraXpert fine-tuning; denoising

---

## 10. To confirm soon
1. Report deadline (to compress or extend the schedule in Section 7).
2. Who does the blur part (Junchi in the original plan), and whether the code stays on `system_eval`.
3. Source and licence of the public data in Section 1.2.
4. Whether downloading the GraXpert deconvolution model on this machine is OK.
