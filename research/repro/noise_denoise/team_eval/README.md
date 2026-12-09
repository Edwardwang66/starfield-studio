# Noise module in the team's evaluation code

The noise numbers of the paper come from Ke Liu's evaluation code (`downstream_eval`, first taken from
branch `KeLiu`, commit `d5be7a0`). That code is used unchanged; the files here only add the noise module N and the
symmetric false-alarm rule. From `research/repro/`, `uv run reproduce.py noise` runs the commands below.

## What is here

| File | Role |
|---|---|
| `run_n.py` | Their `run.py` per-frame work with B = none, I = none and N plugged in; config name `none+<N>`. Also writes the `negsym` catalogue: DAOStarFinder on N(−Y), with scores rescaled to the σn of N(Y). |
| `report_n.py` | Their `report.py`, unchanged. Options: `--fa negsym` for the symmetric false-alarm rule; `--border 64` drops inverted-frame peaks within 64 px of the crop edge (sensitivity check only). |
| `e2_n.py` | Their `analysis/canon_eval.py` functions (E2, Canon-confirmed stars) applied to the noise configs. |
| `tutorial_n.py` | Their `analysis/tutorial_threshold.py`, unchanged (E1 at k × each image's global std, same budget). `--fa negsym` compares N(−Y) peaks with k × the global std of N(Y). Raw: SNR50 4.65 (paper 4.63). |
| `diag_fa.py` | Where the false peaks that set the threshold sit: crop border, or outside the Canon footprint. |
| `roc_n.py` | The same catalogues at every false-alarm budget from 0.1 to 30 per MP (their `eq_threshold`, `t1_counts`, `t1_real` with the budget varied): depth and real stars found at each budget, and the budget each method needs for the same stars. Writes `roc_negsym.csv`, `roc_equal_negsym.csv`. |
| `purity_n.py` | Canon check with no inverted frame: Canon signal at the position of each phone detection, compared with random positions. Writes `purity.csv`, `purity_topn.csv`. |
| `fig_crops.py` | Slide figure: one test patch after each denoiser, Canon-confirmed faint stars circled. |
| `figures_team.py` | Fig. 12–15 of the noise section, and `figs/slides/budget_curve.png`. |
| `../../skybg_standin/` | Stand-in for the background package `skybg` (`../../background/skybg`), written before that package was available here: `coarse_bkg` (72 px star-clipped block medians), `mad_sigma`, aperture `measure`, and P+R. The scripts here select it. |
| `../../results/noise/`, `../../results/blur_symmetric/` | Reference outputs of the runs `noise72` and `gx72`: `summary*.csv`, `REPORT*.md`, recovery and resolution tables, E2 CSVs. Files ending `_negsym` use the symmetric rule (main); files without it use the paper rule. |

## Reproducing the paper's raw row

The grid size of `coarse_bkg` sets the SNR scale (σ_mf), and with it SNR50: 64 px gives 4.12, 72 px gives 3.82, 128 px gives 3.27. A 72 px grid reproduces the paper's raw row:

| raw | stand-in | paper |
|---|---|---|
| SNR50 | 3.82 | 3.88 |
| s50 | 4.98 px | 4.98 px |
| 6 px resolved | 82% | 83% |
| E2 | 163 / 859 | 148 / 887 |

The Wiener row reproduces too:

| Wiener | stand-in | paper |
|---|---|---|
| Δm | −0.04 | −0.06 |
| Δs50 | −0.02 px | −0.04 px |
| 6 px resolved | 85% | 88% |
| Guardrails | fails fragments | fails fragments |

## Run

From `research/repro/` (`uv run reproduce.py noise` does the same without the CNN rows):

```
cd noise_denoise/team_eval
uv run python run_n.py --split test --N none,starletw_k5,starlet_k4,cnn_s0,cnn_s1,cnn_s2,cnnflux_s0_sig2,cnnflux_s1_sig2,cnnflux_s2_sig2,gauss --run noise72 --workers 3
uv run python report_n.py --run noise72 --split test --fa negsym
uv run python e2_n.py --run noise72 --fa negsym
uv run python tutorial_n.py --run noise72 --split test --fa negsym --cfgs none+none,none+starletw_k5,none+starlet_k4,none+cnn_s0,none+cnn_s1,none+cnn_s2,none+cnnflux_s0_sig2,none+cnnflux_s1_sig2,none+cnnflux_s2_sig2,none+gauss --out <run>/tutorial_threshold_negsym.csv
uv run python roc_n.py --run noise72 --fa negsym
uv run python purity_n.py --canon          # once: Canon catalogue and SNR maps -> out/canon_full
uv run python purity_n.py --run noise72
uv run python figures_team.py
```

The dataset path defaults to `data/photo_aligned` in `research/repro/` (set `SKYBG_DATA`), outputs go to `out/` there (set `SYSEVAL_OUT`). The `cnn*` configurations need PyTorch and the trained checkpoints (`NOISE_STUDY_DIR`). The denoisers come from `../denoisers/protocol.py`, with settings frozen in `frozen_config.json`.

## For the team

1. **False alarms on −D(Y) assume the method is odd in sign.** Under that rule the three CNN seeds run at 8–28 false peaks per MP instead of 1.
2. **The same holds for GraXpert deconvolution** (`run_i.py`, run `gx72`, results in `results/gx72/`). GraXpert takes only positive images, so the inverted frame is the frame mirrored about its sky, Y⁻ = max(2B − Y, B − 5σ) per channel, and GraXpert runs on it with the psfsize measured on Y. For Wiener this gives the same gain as −D(Y) (−0.05 vs −0.06 mag), which is the check of the construction.

   | 12 test frames | −D(Y) (paper rule) | D(Y⁻) (symmetric) |
   |---|---|---|
   | GraXpert Δm | +0.29 [0.21, 0.37] (paper +0.24) | −0.03 [−0.10, 0.04] |
   | GraXpert E2 | +86 | −63 |
   | gxflux Δm | +0.22 [0.16, 0.31] (paper +0.19) | −0.04 [−0.13, 0.03] |
   | gxflux E2 | +40 | −81 |
   | false peaks per MP on D(Y⁻) at the paper-rule threshold | GraXpert 8.8, gxflux 4.8 (raw 0.5) | ≤ 1 by construction |
   | Δs50 | +0.61 / +0.64 px | +0.58 / +0.64 px |

   The model is the official deconv-stellar 1.0.0 (fetched by the GraXpert 3.1.0rc2 CLI). Its SHA-256 is the same as in `frozen/sha256_2026-11-20.txt`, and `syseval/gxdec.py` matches the official CLI output to 3×10⁻⁷ on a 512 px crop. The close-pair gain survives; the faint-star gain does not.
3. **About half of the raw false peaks lie within 64 px of the crop edge**, which is about 10% of the area. Dropping them lowers the raw threshold from 8.26σn to 7.61σn but changes no conclusion (`*_b64` files).
4. **The budget of 1 per MP does not decide the noise result** (`roc_n.py`, symmetric rule).

   | Canon stars found (of 859) at budget | 0.3 | 1 | 3 | 10 per MP |
   |---|---|---|---|---|
   | Raw | 86 | 163 | 262 | 329 |
   | Starlet, white noise | 60 | 143 | 225 | 293 |
   | CNN (3 seeds) | 147–200 | 283–297 | 389–401 | 468–507 |
   | Starlet, per scale (ours) | 197 | 380 | 461 | 479 |
   | Ours, Δm on injected stars | +0.11 | +0.13 | +0.09 | +0.02 |

   For the 163 stars raw finds at 1 per MP, our starlet needs 0.26 false peaks per MP; raw needs 24 per MP for our 380. Our starlet levels off near 480 stars, and from 10 per MP the CNN finds as many or more.
5. **The Canon cannot label a phone detection false** (`purity_n.py`). It is shallower than the phone near the phone threshold: 86% of raw's detections at its threshold (more than 30 px from bright stars, 8 frames, 27.9 MP) have no Canon catalogue star, yet the Canon frame averaged over them shows +2.31 ± 0.12 σ per detection, against +0.03 ± 0.03 at inverted-frame peaks. So they are mostly real, and E2 measures stars found, not false detections.
6. **A check that uses no inverted frame agrees with the symmetric rule.** A detection is "supported" if the Canon signal at its position is above the 95th percentile of random positions (5% by chance). Supported share of the strongest N detections per MP, same region:

   | | N = 25 | 50 | 100 |
   |---|---|---|---|
   | Raw | 58% | 54% | 46% |
   | Starlet, white noise | 59% | 54% | 46% |
   | CNN (3 seeds) | 76–80% | 69–70% | 56–58% |
   | Starlet, per scale (ours) | 82% | 74% | 58% |
   | Wiener | 53% | 49% | 42% |
   | GraXpert | 57% | 49% | 45% |
   | gxflux | 53% | 50% | 43% |

   Our starlet and the CNN put more real stars among their strongest detections than raw; the CNN no more than our starlet; GraXpert and gxflux none. The −D(Y) rule says the opposite for the CNN (+0.30 to +0.45 mag and 290 to 397 more stars, against our +0.13 mag and +217) and for GraXpert (+0.29 mag, +86 stars). Limits: the share is a lower bound on the real fraction, pooled over 8 frames, and it measures how real the strongest detections are, not depth or resolution (a PSF-scale Gaussian also reaches 81% / 71% / 59%).
7. **Code hashes.** In `frozen/sha256_2026-11-20.txt` only `frames.py` and `inject.py` match this commit; the other files were edited after freezing.
