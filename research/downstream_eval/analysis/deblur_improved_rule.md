# Improved deblurring method `gxflux`: selection rule (written 2026-11-20, before the validation results)

Replaces `wmap`, which brought no gain. Added after the main test run, so every result is a supplementary analysis.

## Method
Run GraXpert stellar deconvolution as in `gxdec` (same model, strength 0.5, psfsize = measured FWHM), giving D. Then add back the flux it removed, low-passed:

    out = D + G_sigma * (Y - D)

GraXpert keeps a sharp core but loses about 2/3 of each star's flux (aperture flux 0.34 of the input). A Gaussian keeps the integral, so every star keeps its total flux, and the sharp core that separates close pairs stays.

`gxscale` (rescaling the star layer by a local flux ratio) was tried on one frame (IMG_4109) and dropped: flux 0.84, fragments 5.4x.

## Tuning (validation split only, run `dblr`, B = none)
- Candidates: sigma = 1.0, 1.5, 2.0 px.
- Rule:
  1. Main protocol (report.py, equal false alarms at 1/MP, auto fwhm).
  2. Keep only candidates that pass all six guardrails.
  3. Pick the largest delta-s50. On a tie, pick the larger 6 px resolved fraction.
- If no candidate passes, report that; do not widen the search.

## Test
Run the chosen sigma once on the test split, together with none, wglob and gxdec (run `dblr_test`, B = none). Score it with report.py (main protocol) and with `analysis/tutorial_threshold.py`.

## Validation result (applied 2026-11-20)
| sigma | delta-s50 px | 6 px resolved | guardrails |
|---|---|---|---|
| 1.0 | +0.966 | 0.926 | pass |
| 1.5 | +1.069 | 0.926 | pass |
| 2.0 | +1.069 | 0.941 | pass |

sigma = 1.5 and 2.0 tie on delta-s50 (identical to 6 decimals). The larger 6 px fraction picks **sigma = 2.0** (`gxflux@2`).
