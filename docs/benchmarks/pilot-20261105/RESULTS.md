# Pilot 01 — background correction on supplied photographs

Read [the offline report](index.html). This is a baseline experiment, not a camera-parity result or a validated novel algorithm.

## Observations on the phone attachment

| Method | Held-out residual span remaining, relative to no correction | P95 absolute change in selected candidates' local aperture contrast |
| --- | ---: | ---: |
| No correction | 100% | ~0% |
| Plane | 35.05% | 6.24% |
| Quadratic | 18.26% | 7.60% |
| Smooth RBF | 3.80% | 8.25% |

Source: `metrics.csv`, rows `phone_night`. Residual span is P90−P10 of masked held-out tile residuals. Shared full-image preprocessing means this is a conditional fit diagnostic, **not independent validation**. The 60 candidates are selected bright peaks, not a verified faint-star catalog. Changes can reflect background-estimation changes in the aperture and annulus; they are not automatically star-light losses.

RBF fits this image's spatial background most closely under the chosen parameters. The plane leaves substantial curvature and problematic edges; the quadratic improves broad structure but leaves residual texture. This does not establish RBF as the best star-preserving method or prove that remaining texture is noise. Stronger models can fit real broad structures.

## Important failure indicator

The edited Canon JPEG has substantial negative corrected RGB samples: about 46.5% of pixels for plane, 29.9% for quadratic, and 15.5% for RBF (any negative channel). Those samples are retained in NPZ but clipped in display. This is a reason to inspect model/black-level behavior, **not** to interpret the darker output as cleaner data. The original and edited Canon exports are one exposure, not two samples for aggregate statistics.

## Controls

- Known synthetic backgrounds: simpler models perform well when the true background is simple; RBF is better on the tested broad hump. Only three fixed seeds per shape were used.
- Paired injection (phone attachment only): local incremental point-source contrast is mostly preserved in these smooth-background fits. It is an intentionally limited subtraction-damage check; original noise cancels, so it cannot establish detectability or completeness.

## Next experiment

Replace the downsampled phone attachment with its original file, update the manifest notes and filename, then rerun unchanged methods into a new directory. Compare parameters and measurement scales explicitly. Next methodological extension should be mask/smoothing sensitivity and diffuse-signal failure cases, not adding neural restoration before these baselines are understood.

## Verification

58 Python tests and 10 UI JavaScript tests passed locally. All 3 inputs, 12 real-image method runs, 36 synthetic control rows and 12 paired-injection rows completed (phone only; both Canon inputs lacked enough clear injection sites and are explicitly marked unavailable). Images were inspected directly; offline HTML references and machine-readable metrics were checked. Browser automation could not open the local-file protocol, so interactive browser rendering was not verified in this session. The report uses ordinary local HTML, relative images and native details elements, with no external resources or scripts.
