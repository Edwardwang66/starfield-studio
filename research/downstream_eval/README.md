# Evaluation protocol and the background / blur modules (Ke Liu)

A phone night-sky frame goes through background removal B, denoising N and deblurring I, and is then given to an
off-the-shelf star detector, photutils DAOStarFinder. The question: at the same false-alarm rate, are more and
fainter stars found, without damaging the stars? The protocol (Sec. 3 of the report) is fixed in `syseval/config.py`:
an equal-false-alarm threshold (1 false peak per MP on the inverted frame), the evaluations E1 (injected faint
stars), E2 (real stars confirmed by the Canon) and E3 (injected double stars), and six fidelity guardrails.

Run everything from the `research/` folder with `uv run reproduce.py ...` (see the main README). The files here:

| File | Role |
|---|---|
| `syseval/config.py` | paths, frame splits, every fixed parameter (frozen copy of the test run: `frozen/`) |
| `syseval/frames.py`, `stars.py`, `inject.py`, `detect.py` | frame loading, star stamps and PSF, star injection (E1, E3), DAOStarFinder wrapper |
| `syseval/modules.py` | B: `poly2`, `gx` (GraXpert BGE), `pr` (P+R); I: `wglob` (Wiener), `gxdec` (GraXpert deconvolution), `gxflux` (ours), and variants |
| `syseval/gxdec.py` | GraXpert deconv-stellar 1.0.0 on ONNX Runtime (DirectML on Windows, CPU elsewhere) |
| `run.py` | runs B x I configurations on a split; `report.py` scores them (Table 3, background and blur rows) |
| `run_chain.py` | Table 6: chains such as `pr+starlet_k4.gxflux` (N from `../noise_denoise/denoisers/protocol.py`) |
| `get_gx_model.py`, `make_gx_probe.py` | fetch the GraXpert model (used by `reproduce.py model`) |
| `analysis/` | Canon truth, tutorial threshold, fixed-kernel run, figures; see `analysis/README.md` |
| `experiment_plan_background_blur.md` | the plan written before the test run |

The background package `skybg` (sky model, star mask, poly2, P+R, GraXpert BGE) is in `../background`; it is the
default (`SKYBG_REPRO`). The noise, gx72 and chain runs used the re-implementation in `../skybg_standin`, and their
scripts select it.

Manual use, from this folder:

```
uv run python run.py --split test --B none,poly2,pr --I none --run test --workers 3
uv run python report.py --run test --split test
uv run python run.py --split test --B none --I none,wglob,gxdec,gxflux@2 --run dblr_test --workers 3
uv run python report.py --run dblr_test --split test
uv run python run_chain.py --split test --run chain --workers 4
```

Parameters were tuned on dev/val only and frozen before `--split test` was run once.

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

For a chained run use `run_chain.py` (N steps from `../noise_denoise/denoisers/protocol.py`), then
`../noise_denoise/team_eval/report_n.py` (it adds the symmetric false-alarm rule to `report.py`).

## Known limitations

- The Canon reference is only 2–3× deeper than the phone, so some unmatched candidates are real stars the Canon missed; hence "unmatched/MP", not "false alarms/MP". The injection evaluation is not affected.
- SEP's "score ≥ 5" keeps a few more candidates than running with thresh=5 directly (effect of minarea=5); the same rule applies to every configuration.
- Injected stars carry no photon noise of their own (faint stars are dominated by sky noise).
- Wiener k = 0.003 was chosen on dev frames 4096 and 4102 (minor-axis FWHM ≈ 4.5 px). The whole-frame PSF is a stack of all stars; the elongation direction varies across the field, so the stack is rounder and the major axis improves little.
- The unmatched density is high (raw SEP at 5σ about 67 per MP), mainly because a single Canon frame is only 2–3× deeper than the phone and many "unmatched" detections are real stars the Canon missed. So the CPM budget goes up to 50 per MP, and the equal-false-alarm point is anchored at the raw density at 5σ.
