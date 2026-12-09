# Background + blur: downstream evaluation (generated)

Frames (12): 4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144
Reference: `none+none`. Detector: DAOStarFinder (fwhm = measured FWHM of bright stars in each output, min_separation 0).
Equal false alarms: inverted-frame detections away from real stars (beyond 30 px of ≥10σ reference stars) ≤ 1 per MP; scores in units of the robust noise σ_n; each threshold is thr_eq in summary.csv.
Δm = 2.5·log10(SNR50_ref / SNR50_cfg), positive = fainter stars found; Δs50 = s50_ref − s50_cfg (px), positive = closer pairs resolved. Brackets: 95% interval, bootstrap over frames.

## Background modules (I = none): T1 first

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.83 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.81 | 0/0 | pass | reference |

## Noise modules (B = none; the denoiser N is in the I slot of the config name)

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.83 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.81 | 0/0 | pass | reference |
| none+starletw_k5 | 4.01 | -0.05 [-0.10, 0.00] | 2/7 | 4.98 | 0.00 [-0.12, 0.08] | 0.75 | 2/2 | ✗ inj. flux | ≈ / ≈ |
| none+starlet_k4 | 3.40 | 0.13 [0.08, 0.19] | 10/2 | 5.09 | -0.11 [-0.18, -0.03] | 0.77 | 0/5 | ✗ inj. flux | deeper / ≈ |
| none+cnn_s0 | 2.89 | 0.30 [0.24, 0.38] | 12/0 | 5.25 | -0.27 [-0.38, -0.07] | 0.86 | 3/9 | ✗ star flux, inj. flux, fragments | deeper / ≈ |
| none+cnn_s1 | 2.78 | 0.35 [0.28, 0.42] | 12/0 | 5.76 | -0.79 [-0.95, -0.60] | 0.61 | 0/12 | ✗ star flux, inj. flux, fragments | deeper / blurrier |
| none+cnn_s2 | 2.53 | 0.45 [0.37, 0.53] | 12/0 | 5.69 | -0.71 [-0.87, -0.54] | 0.68 | 0/12 | ✗ star flux, inj. flux, fragments | deeper / blurrier |
| none+cnnflux_s0_sig2 | 2.53 | 0.45 [0.38, 0.53] | 12/0 | 5.51 | -0.53 [-0.68, -0.36] | 0.75 | 0/11 | ✗ fragments | deeper / blurrier |
| none+cnnflux_s1_sig2 | 2.67 | 0.39 [0.32, 0.48] | 12/0 | 5.94 | -0.97 [-1.14, -0.76] | 0.53 | 0/12 | ✗ fragments | deeper / blurrier |
| none+cnnflux_s2_sig2 | 2.55 | 0.44 [0.37, 0.53] | 12/0 | 5.97 | -0.99 [-1.15, -0.81] | 0.52 | 0/12 | ✗ inj. flux, fragments | deeper / blurrier |
| none+gauss | 4.82 | -0.25 [-0.35, -0.14] | 1/10 | 7.78 | -2.80 [-3.03, -2.55] | 0.04 | 0/12 | pass | shallower / blurrier |

## All configurations

| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 3.83 | 0.00 [0.00, 0.00] | 0/0 | 4.98 | 0.00 [0.00, 0.00] | 0.81 | 0/0 | pass | reference |
| none+starletw_k5 | 4.01 | -0.05 [-0.10, 0.00] | 2/7 | 4.98 | 0.00 [-0.12, 0.08] | 0.75 | 2/2 | ✗ inj. flux | ≈ / ≈ |
| none+starlet_k4 | 3.40 | 0.13 [0.08, 0.19] | 10/2 | 5.09 | -0.11 [-0.18, -0.03] | 0.77 | 0/5 | ✗ inj. flux | deeper / ≈ |
| none+cnn_s0 | 2.89 | 0.30 [0.24, 0.38] | 12/0 | 5.25 | -0.27 [-0.38, -0.07] | 0.86 | 3/9 | ✗ star flux, inj. flux, fragments | deeper / ≈ |
| none+cnn_s1 | 2.78 | 0.35 [0.28, 0.42] | 12/0 | 5.76 | -0.79 [-0.95, -0.60] | 0.61 | 0/12 | ✗ star flux, inj. flux, fragments | deeper / blurrier |
| none+cnn_s2 | 2.53 | 0.45 [0.37, 0.53] | 12/0 | 5.69 | -0.71 [-0.87, -0.54] | 0.68 | 0/12 | ✗ star flux, inj. flux, fragments | deeper / blurrier |
| none+cnnflux_s0_sig2 | 2.53 | 0.45 [0.38, 0.53] | 12/0 | 5.51 | -0.53 [-0.68, -0.36] | 0.75 | 0/11 | ✗ fragments | deeper / blurrier |
| none+cnnflux_s1_sig2 | 2.67 | 0.39 [0.32, 0.48] | 12/0 | 5.94 | -0.97 [-1.14, -0.76] | 0.53 | 0/12 | ✗ fragments | deeper / blurrier |
| none+cnnflux_s2_sig2 | 2.55 | 0.44 [0.37, 0.53] | 12/0 | 5.97 | -0.99 [-1.15, -0.81] | 0.52 | 0/12 | ✗ inj. flux, fragments | deeper / blurrier |
| none+gauss | 4.82 | -0.25 [-0.35, -0.14] | 1/10 | 7.78 | -2.80 [-3.03, -2.55] | 0.04 | 0/12 | pass | shallower / blurrier |

## Guardrails and diagnostics

| Config | Bright-star flux | Max injected-flux change | Centroid error / ref px | Dark ring | False splits / ref | Fragments ×raw | Bright-star FWHM major/minor | Background P90−P10 % | s/frame |
|---|---|---|---|---|---|---|---|---|---|
| none+none | 1.000 | 0.0% | 0.22 / 0.22 | -0.0% | 0.6% / 0.6% | 1.00 | 6.04 / 4.65 | 32.6 | 0.0 |
| none+starletw_k5 | 1.010 | 5.5% | 0.21 / 0.21 | -0.0% | 0.0% / 0.6% | 0.91 | 6.05 / 4.66 | 32.6 | 0.8 |
| none+starlet_k4 | 1.001 | 37.6% | 0.21 / 0.22 | -0.0% | 0.2% / 0.6% | 1.30 | 6.01 / 4.62 | 32.4 | 0.8 |
| none+cnn_s0 | 0.583 | 53.1% | 0.30 / 0.22 | 0.0% | 0.9% / 0.6% | 2.39 | 4.96 / 4.17 | 27.1 | 0.9 |
| none+cnn_s1 | 0.513 | 39.6% | 0.34 / 0.22 | 0.0% | 0.4% / 0.6% | 2.21 | 5.34 / 4.45 | 27.2 | 0.7 |
| none+cnn_s2 | 0.511 | 37.7% | 0.32 / 0.22 | 0.0% | 0.6% / 0.6% | 2.69 | 5.38 / 4.49 | 26.9 | 0.8 |
| none+cnnflux_s0_sig2 | 0.980 | 4.8% | 0.27 / 0.22 | -0.0% | 1.3% / 0.6% | 2.45 | 5.98 / 5.03 | 27.3 | 1.8 |
| none+cnnflux_s1_sig2 | 0.979 | 2.8% | 0.29 / 0.22 | -0.0% | 0.2% / 0.6% | 1.81 | 6.37 / 5.34 | 27.4 | 1.8 |
| none+cnnflux_s2_sig2 | 0.976 | 9.3% | 0.27 / 0.22 | -0.0% | 0.9% / 0.6% | 2.20 | 6.41 / 5.38 | 27.2 | 1.9 |
| none+gauss | 0.984 | 1.7% | 0.29 / 0.20 | 0.0% | 0.0% / 0.6% | 0.54 | 8.27 / 7.17 | 32.6 | 0.2 |

## T1 recovery (equal false alarms) by injected SNR

| Config | SNR 2 | SNR 3 | SNR 4.5 | SNR 6.5 | SNR 10 | SNR 15 |
|---|---|---|---|---|---|---|
| none+none | 0.03 | 0.25 | 0.67 | 0.95 | 1.00 | 1.00 |
| none+starletw_k5 | 0.01 | 0.21 | 0.61 | 0.94 | 1.00 | 1.00 |
| none+starlet_k4 | 0.04 | 0.31 | 0.92 | 1.00 | 1.00 | 1.00 |
| none+cnn_s0 | 0.13 | 0.54 | 0.96 | 1.00 | 1.00 | 1.00 |
| none+cnn_s1 | 0.15 | 0.58 | 0.97 | 1.00 | 1.00 | 1.00 |
| none+cnn_s2 | 0.23 | 0.69 | 0.98 | 1.00 | 1.00 | 1.00 |
| none+cnnflux_s0_sig2 | 0.23 | 0.69 | 0.98 | 1.00 | 1.00 | 1.00 |
| none+cnnflux_s1_sig2 | 0.16 | 0.64 | 0.98 | 1.00 | 1.00 | 1.00 |
| none+cnnflux_s2_sig2 | 0.23 | 0.69 | 0.99 | 1.00 | 1.00 | 1.00 |
| none+gauss | 0.00 | 0.01 | 0.39 | 0.98 | 1.00 | 1.00 |

## T2 resolved fraction (equal false alarms, both ratios) by separation

| Config | 3 px | 4 px | 5 px | 6 px | 7 px | 8 px | 10 px | 12 px | s50 (1:1) | s50 (1:3) |
|---|---|---|---|---|---|---|---|---|---|---|
| none+none | 0.00 | 0.14 | 0.51 | 0.81 | 0.97 | 0.99 | 0.99 | 1.00 | 4.37 | 5.66 |
| none+starletw_k5 | 0.00 | 0.14 | 0.51 | 0.75 | 0.95 | 0.99 | 0.99 | 1.00 | 4.37 | 5.89 |
| none+starlet_k4 | 0.00 | 0.11 | 0.47 | 0.77 | 0.97 | 1.00 | 1.00 | 1.00 | 4.45 | 5.87 |
| none+cnn_s0 | 0.00 | 0.01 | 0.38 | 0.86 | 0.97 | 0.99 | 1.00 | 1.00 | 4.92 | 5.50 |
| none+cnn_s1 | 0.00 | 0.03 | 0.14 | 0.61 | 0.97 | 1.00 | 1.00 | 1.00 | 5.39 | 6.25 |
| none+cnn_s2 | 0.00 | 0.00 | 0.10 | 0.68 | 0.97 | 1.00 | 1.00 | 1.00 | 5.41 | 6.17 |
| none+cnnflux_s0_sig2 | 0.00 | 0.00 | 0.24 | 0.75 | 0.98 | 0.99 | 1.00 | 1.00 | 5.12 | 5.89 |
| none+cnnflux_s1_sig2 | 0.00 | 0.00 | 0.07 | 0.53 | 0.88 | 1.00 | 1.00 | 1.00 | 5.47 | 6.58 |
| none+cnnflux_s2_sig2 | 0.00 | 0.00 | 0.02 | 0.52 | 0.95 | 1.00 | 1.00 | 1.00 | 5.55 | 6.47 |
| none+gauss | 0.00 | 0.00 | 0.00 | 0.04 | 0.38 | 0.53 | 0.94 | 1.00 | 6.62 | 9.04 |

## Supplement: tutorial usage (threshold = 5 × global sigma-clipped std; not used for decisions)

| Config | T1 SNR50 @5σ | T2 s50 @5σ |
|---|---|---|
| none+none | 7.86 | 5.07 |
| none+starletw_k5 | 8.49 | 5.05 |
| none+starlet_k4 | 7.09 | 5.14 |
| none+cnn_s0 | 5.69 | 6.33 |
| none+cnn_s1 | 6.47 | 7.47 |
| none+cnn_s2 | 7.60 | 7.09 |
| none+cnnflux_s0_sig2 | 4.85 | 5.79 |
| none+cnnflux_s1_sig2 | 5.06 | 6.17 |
| none+cnnflux_s2_sig2 | 4.97 | 6.14 |
| none+gauss | 13.58 | 8.00 |

![T1 and T2](fig_t1_t2.png)

> Re-rendered in English from the CSV files of this run (the run itself printed Chinese labels). Values are unchanged.
