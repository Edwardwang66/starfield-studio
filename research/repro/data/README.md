# Dataset

**Download:** https://drive.google.com/drive/folders/1mYs_Xn0nJ-ECDlnFETj7zL1E5dH-lglP (4.1 GB)

Put the folder `photo_aligned` here, so that this file exists:

```
data/photo_aligned/run_results.json
```

If you keep the data elsewhere, point the code to it instead: `SKYBG_DATA=/path/to/photo_aligned`
(PowerShell: `$env:SKYBG_DATA = "D:\path\to\photo_aligned"`). Then check with `uv run reproduce.py check`.

## What it is

45 time-matched pairs taken on 16 November 2026 at Anza-Borrego Desert State Park, one field, one night:

| Camera | Setting | Role |
|---|---|---|
| iPhone 18 Pro Max, 48 mm-equiv., ProRAW | 1 s, ISO 16000 | the frames we restore and run the detector on |
| Canon EOS R5 II, RF 50 mm f/1.8 | 2.5 s, ISO 100, triggered at the same time | reference for real stars (evaluation E2) |

The Canon frames are registered onto the phone pixel grid (homography per pair plus a shared distortion model,
held-out residual 1.33 px median). The phone image is never resampled.

## Layout

```
photo_aligned/
  run_results.json              crop box of every pair on the phone sensor (read by the code)
  manifest.csv                  one row per pair, with a quality flag
  session_geometry.json         shared distortion model and per-pair homographies
  IMG_4144__463A7501/           one folder per pair: <phone frame>__<Canon frame>
    input.tiff                  phone frame, float32 linear RGB, crop of the original pixel grid
    target_noisy.tiff           Canon frame on the phone grid, decoded without clipping, not denoised  (used for E2)
    target.tiff                 the same, denoised (used to train the residual CNN and by background experiment C)
    valid_mask.png              255 where the Canon geometry is trustworthy                            (used for E2)
    alignment.json, pair.json, quality.json, matched_stars.csv, *.jpg, *.png   registration records and previews
```

## Which frames each experiment uses

The split is by time, fixed before the test run (`SPLITS` in `research/downstream_eval/syseval/config.py`):

| Split | Frames | Used for |
|---|---|---|
| dev | 4094, 4095, 4096, 4097, 4098, 4102, 4103, 4105, 4107, 4108 | developing the methods |
| val | 4109, 4110, 4111, 4113, 4114, 4115, 4117 | choosing every parameter (frozen before test) |
| test | 4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144 | all numbers in the report |
| cloud | 4100, 4125, 4137, 4138 | not used (mostly cloud) |

E2 (real stars) uses the 8 test frames with a usable, untrailed Canon frame: 4119, 4120, 4121, 4127, 4130, 4131,
4135, 4144. The Canon truth catalogue is built from these 8 and the val frames 4109, 4114, 4115, 4117.

The background experiments of Table 4 (`reproduce.py background`) use 20 frames from all splits: 4094, 4096, 4097,
4098, 4100, 4102, 4103, 4105, 4109, 4110, 4114, 4115, 4117, 4120, 4121, 4132, 4135, 4137, 4138, 4144
(`FROZEN_PAIRS` in `research/background/skybg/config.py`); experiment C also reads `target.tiff`.

The simplest is to download the whole folder. The chain and noise runs alone need `run_results.json` and the 12 test
folders (about 1 GB): `input.tiff` is enough for E1 and E3, and E2 also needs `target_noisy.tiff` and
`valid_mask.png`. Without the 4 val folders, those runs use the Canon truth catalogue shipped in `results/canon/`.

The original RAW files (DNG and CR3) are not needed and not distributed.
