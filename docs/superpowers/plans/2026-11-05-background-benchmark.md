# Background benchmark implementation plan

**Goal:** Reproducible background-method comparisons on the three supplied photographs; replace inputs later without changing the experiment.

**Architecture:** An offline benchmark independent of live capture. JSON manifest identifies input provenance, exposure groups and fractional crops. Fixed shared source mask, tile samples, held-out tiles and rendering per image compare identity, plane, quadratic and smoothed thin-plate RBF. Outputs include CSV, metadata, floating-point arrays, PNG figures and a local HTML report.

**Tech stack:** existing Python / NumPy / OpenCV / Pillow plus optional Matplotlib. Implement locally under the user's existing authorization; do not change live capture or LaTeX.

## Scientific constraints
- JPEG inverse-sRGB is an approximate analysis domain, not calibrated sensor radiance. Preserve negative corrected samples until display.
- Per-image comparisons only: no cross-device registration, no parity, no true-star detection completeness claims.
- Camera edited and original exports are one exposure group. Phone attachment is downsampled.
- Same source masks, spatial train/holdout split and display transfer for all methods on each input.
- Preserve the global RGB background pedestal; subtract only the spatially varying component. Also export zero-background signed arrays for analysis.
- Source masks are candidate masks, not ground-truth labels. Local aperture contrast drift is not physical flux recovery.
- Controlled star injection uses paired runs and measures incremental recovery, not native Night-mode sensor recovery.

## Tasks
1. Tests first: recover a known gradient without absorbing compact sources; constant image stability; masked/invalid data handling; untouched holdout fit; signed output; local contrast measurement. Implement `starfield/benchmark/background.py`.
2. Implement manifest loader and runner; preserve SHA256, EXIF, software versions, parameters, sizes and grouping. Reject duplicate IDs and nonempty output paths to prevent stale results.
3. Produce full-grid, fixed crops, background maps, residual profiles, mask diagnostics, paired injection controls and HTML. Make run command portable on Mac and Windows.
4. Run all tests, generate the real-photo report, inspect figures and HTML, review scientific interpretation. Publish code and a bounded preview report to the existing private repository; source photos and numerical arrays stay local.

## Review focus
Empty/overmasked frames; JPEG black clipping; RBF edge extrapolation; shared display scaling; edited camera exports counted twice. Test numerical failures; disclose observational limitations rather than inventing labels.

## Execution record
- Baseline repository clean at 401d034. Input EXIF confirms Canon 24 mm, f/4, 10 s, ISO 100; phone attachment 960x1280 has no EXIF.
- Implemented and verified four shared-preprocessing baselines, manifest runner, fixed figures, offline report, synthetic and paired-injection controls. Full local suite: 58 Python + 10 JavaScript tests passed.
- Ruling: held-out scores are conditional tile-fit diagnostics because candidate masking uses the full image; explicitly not independent validation. Review found and fixed masked-edge plot indexing and portable image-ID collisions, with failing-then-passing regression tests.
- Canon original container is MPO with two images. Read primary image 0 only and record ignored auxiliary data; regression tested. No RAW / HDR gain-map equivalence asserted.
- Final complete run: data/benchmark-runs/pilot-20261105-release. Preview copy excludes large arrays and source photos. Implementation hashes sampled at run start.
- HTML local-file browser opening was blocked by browser URL policy. Used offline link/data validation and direct figure inspection instead; no interactive rendering claim.
