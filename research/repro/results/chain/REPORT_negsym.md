# Background + blur: downstream evaluation (generated)

Frames (12): 4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144
Reference: `none+none`. Detector: DAOStarFinder (fwhm = measured FWHM of bright stars in each output, min_separation 0).
Equal false alarms: inverted-frame detections away from real stars (beyond 30 px of ≥10σ reference stars) ≤ 1 per MP; scores in units of the robust noise σ_n; each threshold is thr_eq in summary.csv.
Δm = 2.5·log10(SNR50_ref / SNR50_cfg), positive = fainter stars found; Δs50 = s50_ref − s50_cfg (px), positive = closer pairs resolved. Brackets: 95% interval, bootstrap over frames.

## Background modules (I = none): T1 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.55 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| pr+none | 3.58 | -0.01 [-0.07, 0.02] | 4/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |

## Blur modules (B = pr): T2 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| pr+none | 3.58 | -0.01 [-0.07, 0.02] | 4/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |
| pr+starlet_k4 | 3.22 | 0.11 [0.04, 0.18] | 7/1 | 5.08 | -0.11 [-0.18, -0.03] | 0.78 | 0/5 | ✗ inj. flux | deeper / ≈ |
| pr+starlet_k4.gxflux | 3.68 | -0.04 [-0.09, -0.00] | 2/8 | 4.49 | 0.49 [0.34, 0.66] | 0.92 | 11/0 | ✗ inj. flux | ≈ / ≈ |
| pr+gxflux | 3.79 | -0.07 [-0.18, 0.00] | 3/6 | 4.28 | 0.70 [0.52, 0.92] | 0.95 | 12/0 | pass | ≈ / sharper |

## All configurations

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.55 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.82 | 0/0 | pass | reference |
| pr+none | 3.58 | -0.01 [-0.07, 0.02] | 4/1 | 4.98 | 0.00 [-0.01, 0.00] | 0.81 | 0/0 | pass | ≈ / ≈ |
| pr+starlet_k4 | 3.22 | 0.11 [0.04, 0.18] | 7/1 | 5.08 | -0.11 [-0.18, -0.03] | 0.78 | 0/5 | ✗ inj. flux | deeper / ≈ |
| pr+starlet_k4.gxflux | 3.68 | -0.04 [-0.09, -0.00] | 2/8 | 4.49 | 0.49 [0.34, 0.66] | 0.92 | 11/0 | ✗ inj. flux | ≈ / ≈ |
| pr+gxflux | 3.79 | -0.07 [-0.18, 0.00] | 3/6 | 4.28 | 0.70 [0.52, 0.92] | 0.95 | 12/0 | pass | ≈ / sharper |

## Guardrails and diagnostics

| Config | Bright-star flux | Max injected-flux change | Centroid error / ref px | Dark ring | False splits / ref | Fragments ×raw | Bright-star FWHM major/minor | Background P90−P10 % | s/frame |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 1.000 | 0.0% | 0.23 / 0.23 | -0.0% | 0.8% / 0.8% | 1.00 | 6.04 / 4.65 | 32.6 | 0.0 |
| pr+none | 1.000 | 0.0% | 0.22 / 0.22 | -0.0% | 1.0% / 0.8% | 1.00 | 6.04 / 4.65 | 2.4 | 1.5 |
| pr+starlet_k4 | 1.001 | 37.6% | 0.22 / 0.22 | -0.0% | 0.2% / 0.8% | 1.36 | 6.01 / 4.63 | 2.6 | 0.9 |
| pr+starlet_k4.gxflux | 0.994 | 38.1% | 0.20 / 0.22 | -0.0% | 0.2% / 0.8% | 0.89 | 3.82 / 3.34 | 2.6 | 8.4 |
| pr+gxflux | 0.990 | 0.8% | 0.20 / 0.21 | 0.0% | 0.6% / 0.8% | 0.61 | 3.76 / 3.34 | 2.4 | 9.6 |

## T1 recovery (equal false alarms) by injected SNR

| Config | SNR 2 | SNR 3 | SNR 4.5 | SNR 6.5 | SNR 10 | SNR 15 |
|---|---|---|---|---|---|---|
| none+none | 0.05 | 0.33 | 0.74 | 0.97 | 1.00 | 1.00 |
| pr+none | 0.05 | 0.31 | 0.74 | 0.98 | 1.00 | 1.00 |
| pr+starlet_k4 | 0.05 | 0.40 | 0.96 | 1.00 | 1.00 | 1.00 |
| pr+starlet_k4.gxflux | 0.02 | 0.26 | 0.74 | 0.99 | 1.00 | 1.00 |
| pr+gxflux | 0.04 | 0.29 | 0.65 | 0.90 | 0.99 | 1.00 |

## T2 resolved fraction (equal false alarms, both ratios) by separation

| Config | 3 px | 4 px | 5 px | 6 px | 7 px | 8 px | 10 px | 12 px | s50 (1:1) | s50 (1:3) |
|---|---|---|---|---|---|---|---|---|---|---|
| none+none | 0.00 | 0.14 | 0.51 | 0.82 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.66 |
| pr+none | 0.00 | 0.14 | 0.51 | 0.81 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.68 |
| pr+starlet_k4 | 0.00 | 0.11 | 0.47 | 0.78 | 0.97 | 1.00 | 1.00 | 1.00 | 4.45 | 5.86 |
| pr+starlet_k4.gxflux | 0.00 | 0.28 | 0.73 | 0.92 | 0.98 | 1.00 | 0.99 | 1.00 | 4.10 | 4.92 |
| pr+gxflux | 0.02 | 0.38 | 0.80 | 0.95 | 0.99 | 1.00 | 0.99 | 1.00 | 4.04 | 4.57 |

## Supplement: tutorial usage (threshold = 5 × global sigma-clipped std; not used for decisions)

| Config | T1 SNR50 @5σ | T2 s50 @5σ |
|---|---|---|
| none+none | 7.86 | 5.10 |
| pr+none | 2.69 | 5.00 |
| pr+starlet_k4 | 3.10 | 5.11 |
| pr+starlet_k4.gxflux | 2.85 | 4.42 |
| pr+gxflux | 3.51 | 4.28 |

![T1 and T2](fig_t1_t2_negsym.png)
