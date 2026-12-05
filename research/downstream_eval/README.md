# System-level downstream evaluation (B → N → I → star detection)

> **Status (2026-11-22):** the final protocol is the one in `syseval/config.py` and Section 5 of the paper: DAOStarFinder, an equal-false-alarm threshold (1 per megapixel on the inverted frame), the three evaluations E1–E3 and six guardrails. Parts of this file were written earlier; the split and the detector settings have changed since: 10 dev, 7 val and 12 test frames, see `SPLITS` in `config.py`.
> - The background methods need `skybg` (from `E:\ece253\repro`, not in this folder); set its path with the environment variable `SKYBG_REPRO`. The dataset path is `SKYBG_DATA` and the DNG folder `SYSEVAL_DNG`. Without the original `skybg`, `skybg_fallback/` re-implements P+R from the experiment plan.
> - `run.py` loops over B and I only (`--B`, `--I`). The combined chain with N is in `run_chain.py` (see "Combined artifacts" below).

A phone night-sky frame goes through background removal B → denoising N → star sharpening I and is then given to an **off-the-shelf star detector** (the downstream task). The question: at the same false-alarm level, are more stars and fainter stars found, without damaging the stars?

- Wired in: B = P+R, GraXpert; N = Gaussian smoothing `gauss`, star-protected smoothing `ssm`, wavelet denoising `starlet` (conventional; the teammate's CNN comes from `../noise_denoise`); I = whole-frame Wiener, 2×2 local Wiener.
- Downstream detectors: SEP (Source Extractor, 64 px local background mesh) and photutils DAOStarFinder (used as in the tutorial: threshold from the global sigma-clipped median and standard deviation; its kernel sums to zero, so ranking is insensitive to a slowly varying background, but the background gradient raises the threshold). Parameters are fixed for every configuration.
- Data: `E:\253_project\photo_aligne0d_dataset`; background code from `E:\ece253\repro\skybg`; FROC scoring from `ECE253_plan\score_catalogs.py`.

## Running

```powershell
cd E:\253_project\system_eval
uv sync
uv run python run.py --split dev,val --workers 3
uv run python report.py --split dev,val
```

Results: `out\REPORT.md` (main table), `out\summary_detection.csv`, `out\summary_quality.csv`, `out\recovery.csv`, `out\per_frame.csv`, `out\fig_froc.png`, `out\fig_recovery.png`.

- dev = 4096, 4098, 4102; val = 4109, 4117; test = 4120, 4121, 4132, 4144; cloud = 4100, 4138.
- **All parameters (`syseval\config.py`) are tuned on dev/val only; freeze them, then run `--split test` once.**
- A subset of configurations: `--B none,pr --I none,wloc`.

## Combined artifacts (B → N → I)

`run_chain.py` chains the best module of each artifact and scores every step (raw, +B, +B+N, +B+N+I, and B+I) with the same protocol, under both false-alarm rules:

```powershell
powershell -ExecutionPolicy Bypass -File run_chain.ps1 -Frames IMG_4144   # one-frame check
powershell -ExecutionPolicy Bypass -File run_chain.ps1                    # 12 test frames + reports
```

`RUN_smoke.cmd`, `RUN_full.cmd` and `RUN_reports.cmd` (rescore only) do the same by double-click. Results: `out\runs\chain\REPORT*.md`, E2 counts in `logs\chain_e2_*.log`.

## What happens per frame

1. **Injection**: 120 stars of known position and flux are injected into the raw phone frame (before any processing), 6 levels × 20 stars, at matched-filter SNR = 2, 3, 4.5, 6.5, 10, 15 on the raw frame (5.4 px Gaussian filter; noise = robust standard deviation of the filtered image, which includes the spatial correlation of ProRAW noise). The star shape is the mean of the 5 nearest bright isolated real stars, not the PSF model of any restoration method.
2. **Each configuration** runs twice: on the raw frame (base) and on the injected frame (inj).
3. **Both detectors** search both outputs; candidates are kept down to 2.5σ so that thresholds can be swept.
4. **Reference catalogue**: sources ≥10σ in the valid rectangle of the undenoised Canon frame (FROC only; 4098 has no undenoised frame and is used for injection only).
5. **Fidelity measurements**: FWHM, dark ring and flux of bright stars (bright isolated real stars of the raw frame); flux and shape of injected stars on the difference "injected output − base output"; background flatness and sky noise; run time.

## How to judge: metrics, meaning, good and bad

### Level 1: downstream detection (main metrics, the downstream task the TA asked for)

| Metric | Meaning | Good | Bad |
|---|---|---|---|
| **CPM** (mean recall) | recall against the Canon catalogue, averaged at 2, 5, 10, 20, 50 unmatched per MP. False alarms are fixed too, so lowering the threshold cannot game it | above raw (ΔCPM ≥ +0.02), and most frames improve | ΔCPM ≤ −0.02, or only a few frames improve |
| **Δm (equal false alarms)** | the nominal SNR at 50% recovery of injected stars is SNR50; Δm = 2.5·log10(SNR50_raw / SNR50_method), i.e. "how many magnitudes deeper". Each configuration's threshold is set so that unmatched/MP equals that of raw at 5σ, so false alarms are equal | ≥ +0.1 mag clearly deeper; ≥ +0.25 substantial | ≤ −0.1 mag shallower |
| recall@5σ, unmatched/MP@5σ | results at the detector's default 5σ threshold, i.e. "used as is" | recall up, unmatched not up | both up = just a looser threshold, not a real gain |
| SNR50 @5σ | same, depth of injected stars at the default threshold | lower | higher |
| recovery per level | how many injected stars are recovered at each level | faint levels (SNR 3–6.5) improve | only bright levels change |

**Whether a module helps is decided by CPM and Δm (equal false alarms); the @5σ columns are only for explanation.** With only 4 frames, look at the number of frames that improve or get worse, not only at the mean.

### Level 2: guardrails (are the stars damaged? exceeding one rules a configuration out, even if detection improves)

| Metric | Meaning | Limit (from the plan) |
|---|---|---|
| bright-star flux ratio | total flux of output / raw at the same position (r = 10 px aperture) | 0.95–1.05 |
| injected-star flux change | flux of injected stars on the difference image, relative to the raw configuration (median) | absolute ≤ 5% |
| centroid error | distance of detected injected stars to the truth, median/P90 | at most 0.5 px above raw |
| dark ring | most negative mean of the outer ring (4–12 px) of bright stars / peak | not below −5% |

### Level 3: image quality and cost (for explanation)

| Metric | Meaning | Expected |
|---|---|---|
| bright-star FWHM major/minor | sharpening target 4.5 px; raw about 5.8 / 4.6 px | I should bring the major axis near 4.5 without making the minor axis much below 4.5 |
| injected bright-star FWHM | width of injected SNR ≥ 10 stars in the output | same |
| background P90−P10 % | spread of the 12×12 star-masked cell medians / sky level | B should lower it clearly |
| sky noise / raw | MAD of the star-free area relative to raw | B and I near 1; N clearly < 1 |
| seconds per frame | CPU time on this machine | report only |

### Final choice

1. Guardrails first, on the validation frames.
2. Among configurations that pass, pick the highest CPM and Δm (equal false alarms).
3. If a module improves level 3 clearly (e.g. FWHM, background) but level 1 is flat, the conclusion is "better image quality, but no more detections with this detector", which is a valid result.
4. If the two detectors disagree, say so: B helps DAOStarFinder, whose threshold comes from global statistics, a lot, and SEP, which has its own local background mesh, hardly at all.

## Adding a denoiser N

Add a function to `syseval\modules.py` and register it:

```python
def n_teammate(img, ctx):
    # img: HxWx3 float32 linear RGB (after B), not stretched or clipped to [0, 1], may be negative
    # return float32 of the same size on the same grid
    ...
N_METHODS = {"none": n_none, "teammate": n_teammate}
```

For a chained run use `run_chain.py` (N steps from `../noise_denoise/denoisers/protocol.py`), then `report.py`.

## Known limitations

- The Canon reference is only 2–3× deeper than the phone, so some unmatched candidates are real stars the Canon missed; hence "unmatched/MP", not "false alarms/MP". The injection evaluation is not affected.
- SEP's "score ≥ 5" keeps a few more candidates than running with thresh=5 directly (effect of minarea=5); the same rule applies to every configuration.
- Injected stars carry no photon noise of their own (faint stars are dominated by sky noise).
- Wiener k = 0.003 was chosen on dev frames 4096 and 4102 (minor-axis FWHM ≈ 4.5 px). The whole-frame PSF is a stack of all stars; the elongation direction varies across the field, so the stack is rounder and the major axis improves little.
- The unmatched density is high (raw SEP at 5σ about 67 per MP), mainly because a single Canon frame is only 2–3× deeper than the phone and many "unmatched" detections are real stars the Canon missed. So the CPM budget goes up to 50 per MP, and the equal-false-alarm point is anchored at the raw density at 5σ.
