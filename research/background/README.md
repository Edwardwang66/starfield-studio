# Sky background: the skybg package and the background experiments (Ke Liu)

`skybg/` is the background package used by the main run of the report (Table 3, background rows) and by the
background accuracy experiments (Table 4, Figs. 8-9). All methods work on the luminance and output `I - B + mean(B)`.

| File | Content |
|---|---|
| `skybg/core.py` | star mask (64 px coarse sky + 3σ, grown by 5 px), 12 x 12 star-masked cell medians, **poly2** (6-term least squares on the cells), **P+R** (poly2 + thin plate spline on the cell residuals, smoothing by 5-fold cross validation) |
| `skybg/gx.py` | **GraXpert BGE 1.0.1** re-implemented line by line from GraXpert 3.2.0a3 (shrink to 240 x 240, MAD normalisation, ONNX model, back); matches the official program to 1.2e-7 of the sky level (`check_gx.py`) |
| `skybg/sim.py` | simulated star fields and the five gradient families (linear, bowl, horizon glow, light dome, smooth random field) |
| `skybg/phot.py`, `skybg/flat.py` | aperture photometry; self-calibrated radial flats (experiment C) |
| `skybg/config.py` | paths (`SKYBG_DATA`, `SKYBG_OUT`, `SKYBG_GX_MODEL`) and the 20 phone frames of experiments B, C and R |
| `run_A.py` | A: 135 simulated star fields with a known background (5 families x 27) |
| `run_B.py` | B: known gradients injected into 20 of our phone frames (5 families x 6 draws each, 600 cases) |
| `run_R.py` | R: sky variation left on the real frames, on fitting cells, offset cells and leave-one-out |
| `run_C.py` | C: phone against Canon sky, cell by cell (supplementary, not in the report) |
| `report.py` | collects the summaries into `REPORT.md` |
| `check_gx.py` | compares `skybg/gx.py` with an official GraXpert installation (optional; needs GraXpert's Python) |

Run from the `research/` folder: `uv run reproduce.py model` (GraXpert BGE model), then
`uv run reproduce.py background`. Outputs go to `out/background/`; the reference outputs are in
`results/background/`. Table 4 uses the background error "of variation" for A and B and the aperture flux change
for A.

The public-phone column of Table 4 (AstroSmartphoneDataset, Zenodo 10.5281/zenodo.14933725) is computed by
`../downstream_eval/analysis/bg_public.py`.
