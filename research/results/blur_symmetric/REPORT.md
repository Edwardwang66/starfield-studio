# Background + blur: downstream evaluation (generated)

Frames (12): 4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144
Reference: `none+none`. Detector: DAOStarFinder (fwhm = measured FWHM of bright stars in each output, min_separation 0).
Equal false alarms: inverted-frame detections away from real stars (beyond 30 px of ≥10σ reference stars) ≤ 1 per MP; scores in units of the robust noise σ_n; each threshold is thr_eq in summary.csv.
Δm = 2.5·log10(SNR50_ref / SNR50_cfg), positive = fainter stars found; Δs50 = s50_ref − s50_cfg (px), positive = closer pairs resolved. Brackets: 95% interval, bootstrap over frames.

## Background modules (I = none): T1 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.82 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |

## Blur modules (B = none): T2 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.82 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| none+wglob | 4.03 | -0.06 [-0.15, 0.01] | 4/6 | 5.06 | -0.08 [-0.21, 0.06] | 0.88 | 3/5 | ✗ fragments | ≈ / ≈ |
| none+gxdec | 2.94 | 0.29 [0.21, 0.37] | 12/0 | 4.37 | 0.61 [0.43, 0.84] | 0.97 | 11/0 | ✗ star flux, inj. flux | deeper / sharper |
| none+gxflux | 3.11 | 0.22 [0.16, 0.31] | 12/0 | 4.33 | 0.64 [0.44, 0.95] | 0.96 | 11/0 | pass | deeper / sharper |

## All configurations

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.82 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| none+wglob | 4.03 | -0.06 [-0.15, 0.01] | 4/6 | 5.06 | -0.08 [-0.21, 0.06] | 0.88 | 3/5 | ✗ fragments | ≈ / ≈ |
| none+gxdec | 2.94 | 0.29 [0.21, 0.37] | 12/0 | 4.37 | 0.61 [0.43, 0.84] | 0.97 | 11/0 | ✗ star flux, inj. flux | deeper / sharper |
| none+gxflux | 3.11 | 0.22 [0.16, 0.31] | 12/0 | 4.33 | 0.64 [0.44, 0.95] | 0.96 | 11/0 | pass | deeper / sharper |

## Guardrails and diagnostics

| Config | Bright-star flux | Max injected-flux change | Centroid error / ref px | Dark ring | False splits / ref | Fragments ×raw | Bright-star FWHM major/minor | Background P90−P10 % | s/frame |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 1.000 | 0.0% | 0.22 / 0.22 | -0.0% | 0.6% / 0.6% | 1.00 | 6.04 / 4.65 | 32.6 | 0.0 |
| none+wglob | 1.016 | 1.6% | 0.22 / 0.21 | -0.6% | 1.5% / 0.6% | 1.53 | 5.61 / 4.47 | 32.6 | 3.1 |
| none+gxdec | 0.337 | 46.5% | 0.20 / 0.22 | -0.1% | 0.6% / 0.6% | 1.39 | 2.80 / 2.58 | 32.6 | 51.9 |
| none+gxflux | 0.990 | 0.9% | 0.20 / 0.22 | 0.0% | 1.1% / 0.6% | 1.00 | 3.74 / 3.32 | 32.6 | 23.7 |

## T1 recovery (equal false alarms) by injected SNR

| Config | SNR 2 | SNR 3 | SNR 4.5 | SNR 6.5 | SNR 10 | SNR 15 |
|---|---|---|---|---|---|---|
| none+none | 0.03 | 0.25 | 0.67 | 0.95 | 1.00 | 1.00 |
| none+wglob | 0.02 | 0.16 | 0.63 | 0.95 | 1.00 | 1.00 |
| none+gxdec | 0.13 | 0.52 | 0.88 | 0.98 | 1.00 | 1.00 |
| none+gxflux | 0.11 | 0.47 | 0.81 | 0.98 | 1.00 | 1.00 |

## T2 resolved fraction (equal false alarms, both ratios) by separation

| Config | 3 px | 4 px | 5 px | 6 px | 7 px | 8 px | 10 px | 12 px | s50 (1:1) | s50 (1:3) |
|---|---|---|---|---|---|---|---|---|---|---|
| none+none | 0.00 | 0.14 | 0.51 | 0.82 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.66 |
| none+wglob | 0.00 | 0.00 | 0.47 | 0.88 | 0.99 | 0.98 | 0.99 | 1.00 | 4.61 | 5.56 |
| none+gxdec | 0.02 | 0.33 | 0.78 | 0.97 | 1.00 | 1.00 | 0.99 | 1.00 | 4.12 | 4.59 |
| none+gxflux | 0.02 | 0.37 | 0.77 | 0.96 | 0.98 | 1.00 | 0.99 | 1.00 | 4.08 | 4.58 |

## Supplement: tutorial usage (threshold = 5 × global sigma-clipped std; not used for decisions)

| Config | T1 SNR50 @5σ | T2 s50 @5σ |
|---|---|---|
| none+none | 7.86 | 5.07 |
| none+wglob | 7.62 | 5.22 |
| none+gxdec | 6.89 | 4.52 |
| none+gxflux | 6.02 | 4.45 |

![T1 and T2](fig_t1_t2.png)

> Re-rendered in English from the CSV files of this run (the run itself printed Chinese labels). Values are unchanged.
