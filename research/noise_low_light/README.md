# Low-light noise research

This folder contains Junchi Feng's ECE 253 work:

1. Build an inverse-variance stack and a sigma-clipped stack as classical
   controls.
2. Train a residual CNN after the common stack using a leave-one-out burst
   average when no clean target is available.
3. Preserve the input point-spread function and sky level in the denoising
   target.
4. Evaluate background noise, flux retention, and P0/P1 star detection.

The four phone datasets should be copied or mounted outside the repository
and referenced from a manifest. Do not commit the original RAW files to git.
The initial CNN path is self-supervised and does not require `target_path`.

## Dataset layout

```text
dataset_iphon14pro/
  dataset1/
  dataset2/
  dataset3/
  dataset4/
```

All four datasets are iPhone 14 Pro data. The dataset number is preserved as
`dataset_id` in the manifest until capture metadata confirms what each group
represents. Do not infer normal/low-light labels from the folder name alone.

## Drive inventory checked on 2026-11-17

- `dataset1`: 23 DNG files, `IMG_3708.DNG` through `IMG_3730.DNG`.
- `dataset2`: 21 DNG files, `IMG_3754.DNG` through `IMG_3774.DNG`.
- `dataset3`: 25 DNG files, `IMG_3776.DNG` through `IMG_3800.DNG`.
- `datatset4`: 25 DNG files, visibly the same filename range as dataset3.

The fourth folder is spelled `datatset4` in Drive. Its matching filenames do
not prove that its contents are duplicates; compare file IDs, timestamps, and
hashes after download before merging or deduplicating it.

## Initial 20-frame subset

For the first local prototype, use the first 20 consecutive DNG frames from
each dataset:

- `dataset1`: `IMG_3708.DNG`–`IMG_3727.DNG`
- `dataset2`: `IMG_3754.DNG`–`IMG_3773.DNG`
- `dataset3`: `IMG_3776.DNG`–`IMG_3795.DNG`
- `datatset4`: the first 20 files in Drive sort order

Keep each dataset together as one capture group while testing alignment,
stacking, and the CNN input pipeline. The remaining frames can be added later
for the final baseline and evaluation.

Each capture burst must remain in one split. The prototype assigns dataset1
and dataset2 to train, dataset3 to validation, and dataset4 to test. Review
this after checking whether dataset3 and dataset4 are independent captures.
Do not split frames from the same burst across train, validation, and test.

## First task

Fill `manifest_template.csv` with one row per image and verify the capture
groups using timestamps, ISO, exposure time, focus, and image dimensions.
