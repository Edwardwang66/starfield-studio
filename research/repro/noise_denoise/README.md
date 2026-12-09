# Sensor noise (Edward Wang)

| Folder | Contents |
|---|---|
| `denoisers/` | `starlet.py`: the two starlet denoisers (white-noise model, and noise measured per scale). `noise_targets.py`, `train_noise_cnn.py`: Canon targets and training of the residual CNN. `protocol.py`, `frozen_config.json`: the settings frozen on the validation frames. |
| `team_eval/` | The noise module plugged into `../downstream_eval` (used unchanged), the symmetric false-alarm rule, the budget sweep, the Canon check, figures and result tables. Start with `team_eval/README.md`. |

Outputs are written to `out/` in `research/repro/` (ignored by git); the dataset is read from
`data/photo_aligned` (set `SKYBG_DATA` to change it). The reference result tables are in `../results/noise`
and `../results/blur_symmetric`. Run the experiments with `uv run reproduce.py noise` from `research/repro/`.
