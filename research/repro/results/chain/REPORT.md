# Background + blur: downstream evaluation (generated)

Frames (12): 4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144
Reference: `none+none`. Detector: DAOStarFinder (fwhm = measured FWHM of bright stars in each output, min_separation 0).
Equal false alarms: inverted-frame detections away from real stars (beyond 30 px of ≥10σ reference stars) ≤ 1 per MP; scores in units of the robust noise σ_n; each threshold is thr_eq in summary.csv.
Δm = 2.5·log10(SNR50_ref / SNR50_cfg), positive = fainter stars found; Δs50 = s50_ref − s50_cfg (px), positive = closer pairs resolved. Brackets: 95% interval, bootstrap over frames.

## Background modules (I = none): T1 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.82 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| pr+none | 3.58 | 0.07 [0.02, 0.12] | 9/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |

## Blur modules (B = pr): T2 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| pr+none | 3.58 | 0.07 [0.02, 0.12] | 9/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |
| pr+starlet_k4 | 3.22 | 0.18 [0.12, 0.26] | 11/1 | 5.08 | -0.11 [-0.18, -0.03] | 0.78 | 0/5 | ✗ inj. flux, fragments | deeper / ≈ |
| pr+starlet_k4.gxflux | 3.07 | 0.24 [0.19, 0.30] | 12/0 | 4.44 | 0.54 [0.39, 0.71] | 0.94 | 11/0 | ✗ inj. flux, false splits, fragments | deeper / sharper |
| pr+gxflux | 2.95 | 0.28 [0.20, 0.36] | 12/0 | 4.27 | 0.71 [0.53, 0.93] | 0.96 | 12/0 | pass | deeper / sharper |

## All configurations

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.82 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| pr+none | 3.58 | 0.07 [0.02, 0.12] | 9/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |
| pr+starlet_k4 | 3.22 | 0.18 [0.12, 0.26] | 11/1 | 5.08 | -0.11 [-0.18, -0.03] | 0.78 | 0/5 | ✗ inj. flux, fragments | deeper / ≈ |
| pr+starlet_k4.gxflux | 3.07 | 0.24 [0.19, 0.30] | 12/0 | 4.44 | 0.54 [0.39, 0.71] | 0.94 | 11/0 | ✗ inj. flux, false splits, fragments | deeper / sharper |
| pr+gxflux | 2.95 | 0.28 [0.20, 0.36] | 12/0 | 4.27 | 0.71 [0.53, 0.93] | 0.96 | 12/0 | pass | deeper / sharper |

## Guardrails and diagnostics

| Config | Bright-star flux | Max injected-flux change | Centroid error / ref px | Dark ring | False splits / ref | Fragments ×raw | Bright-star FWHM major/minor | Background P90−P10 % | s/frame |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 1.000 | 0.0% | 0.22 / 0.22 | -0.0% | 0.6% / 0.6% | 1.00 | 6.04 / 4.65 | 32.6 | 0.0 |
| pr+none | 1.000 | 0.0% | 0.22 / 0.22 | -0.0% | 1.1% / 0.6% | 1.13 | 6.04 / 4.65 | 2.4 | 1.5 |
| pr+starlet_k4 | 1.001 | 37.6% | 0.21 / 0.22 | -0.0% | 0.2% / 0.6% | 1.52 | 6.01 / 4.63 | 2.6 | 0.9 |
| pr+starlet_k4.gxflux | 0.994 | 38.1% | 0.20 / 0.22 | -0.0% | 2.7% / 0.6% | 1.73 | 3.82 / 3.34 | 2.6 | 8.4 |
| pr+gxflux | 0.990 | 0.8% | 0.20 / 0.22 | 0.0% | 1.7% / 0.6% | 1.22 | 3.76 / 3.34 | 2.4 | 9.6 |

## T1 recovery (equal false alarms) by injected SNR

| Config | SNR 2 | SNR 3 | SNR 4.5 | SNR 6.5 | SNR 10 | SNR 15 |
|---|---|---|---|---|---|---|
| none+none | 0.03 | 0.25 | 0.67 | 0.95 | 1.00 | 1.00 |
| pr+none | 0.05 | 0.31 | 0.74 | 0.98 | 1.00 | 1.00 |
| pr+starlet_k4 | 0.05 | 0.40 | 0.96 | 1.00 | 1.00 | 1.00 |
| pr+starlet_k4.gxflux | 0.09 | 0.47 | 0.94 | 1.00 | 1.00 | 1.00 |
| pr+gxflux | 0.15 | 0.52 | 0.84 | 0.97 | 1.00 | 1.00 |

## T2 resolved fraction (equal false alarms, both ratios) by separation

| Config | 3 px | 4 px | 5 px | 6 px | 7 px | 8 px | 10 px | 12 px | s50 (1:1) | s50 (1:3) |
|---|---|---|---|---|---|---|---|---|---|---|
| none+none | 0.00 | 0.14 | 0.51 | 0.82 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.66 |
| pr+none | 0.00 | 0.14 | 0.51 | 0.81 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.68 |
| pr+starlet_k4 | 0.00 | 0.11 | 0.47 | 0.78 | 0.97 | 1.00 | 1.00 | 1.00 | 4.45 | 5.86 |
| pr+starlet_k4.gxflux | 0.00 | 0.30 | 0.76 | 0.94 | 1.00 | 1.00 | 0.99 | 1.00 | 4.10 | 4.81 |
| pr+gxflux | 0.02 | 0.38 | 0.82 | 0.96 | 0.99 | 1.00 | 0.99 | 1.00 | 4.04 | 4.52 |

## Supplement: tutorial usage (threshold = 5 × global sigma-clipped std; not used for decisions)

| Config | T1 SNR50 @5σ | T2 s50 @5σ |
|---|---|---|
| none+none | 7.86 | 5.10 |
| pr+none | 2.69 | 5.00 |
| pr+starlet_k4 | 3.10 | 5.11 |
| pr+starlet_k4.gxflux | 2.85 | 4.42 |
| pr+gxflux | 3.51 | 4.28 |

![T1 and T2](fig_t1_t2.png)
