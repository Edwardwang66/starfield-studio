# Background correction benchmark

This is an offline research tool, independent of the capture UI. It compares four **classical baselines**, not an already validated novel method:

| Method | Fitted model |
| --- | --- |
| none | Constant training-tile RGB median; corrected image equals input |
| plane | Least-squares additive RGB plane |
| quadratic | Least-squares degree-2 polynomial, including xy |
| rbf | Thin-plate radial basis function with affine tail and fixed smoothing 0.05 in normalized coordinates |

## Run on Mac or Windows

From the repository, with its Python environment active:

```sh
python -m pip install -e ".[benchmark]"
python -m starfield.benchmark.run --manifest benchmarks/pilot-manifest.json --output data/benchmark-runs/my-first-run
```

Open `data/benchmark-runs/my-first-run/index.html` in a browser. Images, CSV and PDF files are local; no server or internet is needed to read the report. Use `--skip-controls` for a faster real-image-only smoke run. To avoid BLAS oversubscription, optionally set `OPENBLAS_NUM_THREADS=1` before launching Python.

The pilot manifest expects these user-supplied files (not committed):

```text
data/benchmark-pilot/phone-night.jpg
data/benchmark-pilot/canon-edited.jpg
data/benchmark-pilot/canon-original.jpg
```

Copy the manifest to start a new experiment. Paths resolve relative to the manifest. Update `notes`, `group`, `rois` and filenames when originals arrive. Use a fresh output directory; an existing nonempty directory is rejected. Safe, case-insensitively unique image IDs become directory names. Exposure groups distinguish observations from alternate exports of one capture.

Inputs are rendered JPEG, PNG, or MPO, not RAW. MPO uses **only primary image 0**; auxiliary images are ignored and no HDR gain-map reconstruction is performed. Embedded ICC profiles are converted to sRGB; untagged inputs assume sRGB. EXIF orientation is applied. Input hashes and dimensions are saved. A future CR3/DNG route needs separate decoding and domain validation; do not rename RAW to JPEG.

## Fixed experimental protocol

1. Approximate inverse-sRGB transformation. This does **not** reverse prior tone mapping, denoising, Night mode, Photoshop edits or compression.
2. Resize in that domain only if the input exceeds `max_side` (default 1280). No upsampling. This is a working-scale baseline, not native-resolution validation.
3. One shared candidate mask per input: luminance minus Gaussian sigma 3, local scatter with sigma 15 plus a global MAD floor, positive threshold 4.5 sigma, saturated samples, 11×11 dilation. Candidates can include hot pixels/artifacts.
4. Masked median samples on a 16×16 grid. Discard tiles with <25% usable pixels or <8 usable samples. Coordinates use the medians of the actual retained pixel positions.
5. Exclude tile values where `(row + 2*column) % 5 == 0` from model fitting. **Mask/noise preprocessing uses the whole image and pixels are correlated. This is a conditional held-out tile-fit diagnostic, not independent validation.** Hyperparameters are fixed, not tuned to these scores.
6. Corrected image = input − fitted background + a shared training-tile RGB median. This removes the spatial component while preserving a common RGB pedestal. Negative samples stay in numerical output.
7. Every result for an input uses `asinh(12*x/scale)/asinh(12)`, with `scale` fixed at that input's 99.9th percentile. No per-method auto black point, white point or color balance. Display clips to [0,1], numerical output does not.

No cross-device ranking is made: the sources have different dimensions, fields, rendering and potentially export histories. Fractional ROIs are fixed **within** each input, not claimed to be registered fields between devices. The original and Photoshop Canon exports are not independent observations.

## Read the measurements correctly

- `heldout_rmse`: model prediction error against held-out tile medians in luminance; not error against true sky background.
- `heldout_span_p90_p10`: spread of held-out residuals. A lower value alone does not prove preservation of diffuse astrophysical signal.
- `highpass_mad`: robust high-frequency residual amplitude outside the original mask; includes image texture, JPEG artifacts and noise. Background fitting is not photon-noise reduction.
- `candidate_contrast_*`: change in local aperture sum (radius 3, annulus radii 7–10) at up to 60 spatially separated bright candidates selected from the input. This is **not faint-star completeness, verified star identity, or calibrated photometric flux**. Annuli may contain faint neighbors. Treat as a guardrail, not a scientific catalog.
- `negative_pixel_fraction`: fraction with any negative RGB channel before display. Inspect model failures and black clipping instead of silently clipping arrays.

Model flexibility can absorb true broad structures. Inspect removed-field maps, masked samples and profiles together; do not choose a winner from one score. Current masks are deliberately fixed so model comparisons do not also change source selection.

## Supplemental controls

Synthetic: 192² known plane/quadratic/broad-Gaussian backgrounds, compact Gaussian sources (sigma 1.25 px), independent plus correlated noise, three fixed seeds per shape. Report background RMSE against truth and image-domain aperture errors. This small suite is a correctness/control study, not broad generalization evidence.

Paired injection: each supplied image is reduced to at most 512 px for this supplementary test. Inject up to 24 separated sources with peak 2/5/12 times a high-pass MAD estimate. Original masks are shared between the original and injected branches; injected coordinates are not supplied to the fit and are not added to the mask. Refit both, subtract paired outputs, and compare the incremental aperture response with the known injection. No new photon noise or Night-mode processing is synthesized. Pair subtraction cancels original noise: 100% recovery does **not** mean detection above noise. It tests subtraction damage conditional on fixed preprocessing.

## Outputs

- `index.html`: readable offline report; PNG/PDF charts beside it.
- `metrics.csv/json`: 4 methods per input; missing measurements remain null/blank.
- `metadata.json`: input hashes, EXIF, exposure groups, source/work dimensions, parameters, dependency versions and implementation file hashes sampled at run start.
- `synthetic_controls.csv`, `injection_controls.csv`: separately labeled controls.
- `arrays/<id>.npz`: input, shared mask, candidate coordinates, samples/split/grid, each background, pedestal-preserving corrected data, and signed zero-background data. Large local research output; not in the preview report committed to GitHub.

The committed pilot report is in `docs/benchmarks/pilot-20261105/`. Source photos are never modified. Future work: native-resolution inputs, validated cross-device registration, independently confirmed point-source labels, spatially held-out preprocessing, and controlled mask ablations.
