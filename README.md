# Does Image Restoration Help Find Stars?

ECE 253 (Digital Image Processing), UC San Diego, Fall 2026, Team 32: Ke Liu, Junchi Feng, Edward Wang.

**Project page:** https://edwardwang66.github.io/starfield-studio/

Smartphone night-sky frames suffer from three artifacts: a sky background, sensor noise and optical blur.
Restoration methods are usually judged by how the image looks. We ask whether they help a detector find stars.
For each artifact we compare a conventional method, an AI method and a method we modified for our data.
All of them are scored by the same detector (DAOStarFinder) at the same false-alarm rate and under six fidelity guardrails.

## Results (12 test frames, each method alone, gain over the raw frame)

| Artifact | Method | E1: depth on injected faint stars | E2: real faint stars found | E3: double stars, s50 | Guardrails |
|---|---|---|---|---|---|
| Background | poly2 (conventional) | +0.07 mag | +49 | 0.00 px | pass |
| | GraXpert BGE (AI) | +0.08 mag | +47 | 0.00 px | pass |
| | **P+R (ours)** | +0.08 mag | +52 | 0.00 px | pass |
| Noise* | Starlet, white-noise model (conventional) | -0.05 mag | -20 | 0.00 px | fails: faint-star flux |
| | Residual CNN (AI, 3 seeds) | +0.03 mag | +125 | -0.86 px | fails: flux |
| | **Starlet, noise measured per scale (ours)** | +0.13 mag | +217 | -0.11 px | fails: faint-star flux |
| Blur | Wiener (conventional) | -0.06 mag | +6 | -0.04 px | fails: fragments |
| | GraXpert deconvolution (AI) | +0.24 mag | +110 | +0.73 px | fails: flux |
| | **gxflux (ours)** | +0.19 mag | +61 | +0.64 px | pass |

Raw frame: 50% of injected stars found at SNR 3.88, 148 of 887 Canon-confirmed stars found, s50 = 4.98 px.

\* The noise rows come from a separate run of the same evaluation code, with false alarms counted on the restored
inverted frame D(-Y), and are relative to the raw of that run (SNR 3.82, 163 of 859 stars). See
`research/noise_denoise/team_eval/README.md`.

## Layout

| Folder | Contents | Author |
|---|---|---|
| `research/downstream_eval/` | Evaluation protocol: star injection, DAOStarFinder, equal false alarms, E1-E3, guardrails; background and blur modules | Ke Liu |
| `research/noise_denoise/denoisers/` | Starlet denoisers, the Canon-target CNN and its training | Edward Wang |
| `research/noise_denoise/team_eval/` | The noise module plugged into the shared evaluation code, with its result tables | Edward Wang |
| `research/noise_low_light/` | Self-supervised low-light CNN pipeline | Junchi Feng |
| `docs/` | Project page (GitHub Pages); `python docs/build_page.py` rebuilds `index.html` | |

Each folder has its own README with the commands that produce its tables.

## Data

The frames were taken on 16 November 2026 at Anza-Borrego Desert State Park: iPhone 18 Pro Max ProRAW (1 s, ISO 16000)
and Canon EOS R5 II (2.5 s, ISO 100) triggered at the same time, with the Canon frames registered onto the phone pixel grid.
The RAW files are not in this repository. Scripts read the dataset location from environment variables
(`SKYBG_DATA`, `SYSEVAL_DNG`, `SYSEVAL_OUT`); see the folder READMEs.

## History

This repository first held the capture console used to collect the paired data (Mac app, iPhone app, alignment tools).
That code was removed from `main` once the dataset was complete; it remains in the git history before the commit
"Keep only the ECE 253 project".

## Reproduce

The reproduction package is in [`research/repro/`](research/repro/): code, dataset, uv environment, results.
