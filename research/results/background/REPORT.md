# Background experiments (generated)

All numbers are medians. Each percentage is defined in its section.

**GraXpert check**: largest difference between our re-implementation and the official GraXpert 3.2.0a3, as a fraction of the sky level: RGB 1.2e-07, single channel 6.4e-08.

## A: simulated star fields (135 cases)

Background error = std(B_est - B_true), divided by the injected variation (std) or by the sky level. Flux change = |F_est - F_ref| / F_ref, with F_ref measured on I - B_true; 'annulus' subtracts a local annulus, 'aperture' is the plain aperture sum (Table 4 uses this one).

| Method | Background error % (of variation) | Background error % (of sky) | Flux change % (annulus) | Flux change % (aperture) |
|---|---|---|---|---|
| poly2 (conv.) | 9.08 | 0.62 | 0.021 | 1.40 |
| P+R: poly2 + thin plate spline (ours) | 1.72 | 0.17 | 0.012 | 0.66 |
| GraXpert BGE (AI) | 4.70 | 0.48 | 0.024 | 6.71 |
| variant: P+R with the deep star mask | 2.10 | 0.22 | 0.011 | 1.61 |
| variant: GraXpert, area shrink | 3.98 | 0.40 | 0.024 | 2.86 |
| variant: GraXpert, star-masked block-median shrink | 4.42 | 0.46 | 0.025 | 5.91 |
| variant: GraXpert (block median) + poly2 | 3.54 | 0.35 | 0.025 | 1.41 |


Background error by family (% of variation):

| Method | bowl | dome | grf | horizon | linear |
|---|---|---|---|---|---|
| poly2 (conv.) | 0.62 | 21.58 | 63.07 | 9.08 | 0.41 |
| P+R: poly2 + thin plate spline (ours) | 0.80 | 2.17 | 3.81 | 2.05 | 0.52 |
| GraXpert BGE (AI) | 5.39 | 3.59 | 5.86 | 4.42 | 4.40 |
| variant: P+R with the deep star mask | 1.11 | 2.44 | 4.33 | 2.51 | 0.64 |
| variant: GraXpert, area shrink | 4.14 | 2.71 | 5.33 | 4.04 | 3.77 |
| variant: GraXpert, star-masked block-median shrink | 4.80 | 3.43 | 5.89 | 4.46 | 4.05 |
| variant: GraXpert (block median) + poly2 | 4.05 | 2.96 | 4.68 | 3.88 | 2.59 |


## B: gradients injected into our phone frames (20 frames, 600 cases per method)

Error = std((B_after - B_before) - G), divided by std(G) or by the sky level.

| Method | Error % (of gradient) | Error % (of sky) |
|---|---|---|
| poly2 (conv.) | 7.71 | 0.73 |
| P+R: poly2 + thin plate spline (ours) | 2.36 | 0.23 |
| GraXpert BGE (AI) | 24.46 | 2.45 |
| variant: P+R with the deep star mask | 2.83 | 0.27 |
| variant: GraXpert, area shrink | 21.17 | 2.22 |
| variant: GraXpert, star-masked block-median shrink | 23.02 | 2.36 |
| variant: GraXpert (block median) + poly2 | 15.02 | 1.54 |


Error by gradient family (% of gradient):

| Method | bowl | dome | grf | horizon | linear |
|---|---|---|---|---|---|
| poly2 (conv.) | 0.55 | 21.89 | 47.90 | 7.87 | 0.43 |
| P+R: poly2 + thin plate spline (ours) | 2.26 | 2.30 | 3.24 | 2.33 | 1.75 |
| GraXpert BGE (AI) | 26.58 | 20.80 | 28.35 | 23.34 | 23.22 |
| variant: P+R with the deep star mask | 2.96 | 2.61 | 3.60 | 2.50 | 2.11 |
| variant: GraXpert, area shrink | 24.01 | 17.40 | 24.04 | 20.61 | 20.35 |
| variant: GraXpert, star-masked block-median shrink | 26.20 | 18.99 | 23.88 | 22.44 | 22.94 |
| variant: GraXpert (block median) + poly2 | 16.67 | 12.69 | 17.80 | 15.05 | 13.78 |


## R: sky variation left on the real frames (20 frames)

Amplitude = (max - min) of the cell levels / sky level; RMS = std of the cell levels / sky level. 'fit cells': the 144 cells used for fitting; 'offset cells': 11 x 11 cells shifted by half a cell, never used for fitting; 'leave one out': error of predicting each cell with that cell removed.

| Method | Amplitude, fit cells | Amplitude, offset cells | Amplitude, 24x24 | RMS, fit cells | RMS, offset cells | RMS, leave one out |
|---|---|---|---|---|---|---|
| no correction | 49.05 | 43.17 | 53.86 | 10.73 | 10.02 | — |
| poly2 (conv.) | 23.16 | 23.86 | 30.36 | 4.29 | 4.33 | 4.47 |
| P+R: poly2 + thin plate spline (ours) | 5.18 | 8.41 | 13.57 | 0.85 | 1.41 | 2.32 |
| GraXpert BGE (AI) | 21.84 | 20.27 | 27.64 | 4.37 | 4.23 | — |
| variant: P+R with the deep star mask | 7.41 | 8.49 | 14.59 | 1.04 | 1.41 | — |
| variant: GraXpert, star-masked block-median shrink | 17.45 | 17.18 | 22.08 | 3.72 | 3.65 | — |
| variant: GraXpert (block median) + poly2 | 11.88 | 11.31 | 17.38 | 2.23 | 2.12 | — |




## C: phone against Canon (10 pairs with usable cells; 12x12 cells inside the fully valid rectangle)

C0: corrected phone cell levels and Canon target cell levels, each divided by its median; std (%) of the difference and correlation r. C1 (variant): both cameras flat-fielded with self-calibrated flats, Canon from target_noisy cell means; the phone background estimate is compared with the Canon sky by a gain + offset fit, residual in % of the Canon sky. In C1 the 'no correction' row compares the raw phone data.

| Method | C0 difference std % | C0 r | C0 phone flatness % | C0 Canon flatness % | C1 no flat, residual % | C1 no flat, r | C1 flat, residual % | C1 flat, r |
|---|---|---|---|---|---|---|---|---|
| no correction | 5.85 | 0.81 | 6.42 | 9.85 | 5.70 | 0.81 | 7.04 | 0.56 |
| poly2 (conv.) | 11.37 | 0.15 | 4.69 | 9.85 | 5.37 | 0.83 | 7.17 | 0.58 |
| P+R: poly2 + thin plate spline (ours) | 10.08 | 0.11 | 2.27 | 9.85 | 4.87 | 0.87 | 7.30 | 0.49 |
| GraXpert BGE (AI) | 8.75 | 0.34 | 3.67 | 9.85 | 4.41 | 0.89 | 7.73 | 0.21 |


Self-calibrated flats: phone from 20 frames, centre (2000, 1500), falloff {'r=0.25': -5.46, 'r=0.5': -19.35, 'r=0.75': -34.25}; Canon from 22 frames, centre fixed at the frame centre, falloff {'r=0.25': -11.1, 'r=0.5': -38.61, 'r=0.75': -65.23} (r in units of each frame's half diagonal, % relative to the centre).
