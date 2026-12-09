# analysis/

Scripts behind single numbers, tables and figures of the report. Run them from `research/repro/downstream_eval`
with `uv run python analysis/<script>.py` after the run they read (see the main README).

| Script | What it gives |
|---|---|
| `canon_truth.py` | Canon truth catalogue for E2 (`out/canon/`; `reproduce.py canon`) |
| `canon_eval.py` | E2 for the background and blur rows of Table 3 (run by `reproduce.py main`) |
| `tutorial_threshold.py` | tutorial-threshold column of Table 3 (run by `reproduce.py main`; noise rows: `team_eval/tutorial_n.py`) |
| `run_fixed_kernel.py`, `score_fixed_kernel.py` | Table 5, detector kernel fixed at 5.4 px (after `reproduce.py main`) |
| `gxflux_missed.py` | Sec. 5.3: the moderately bright stars gxflux misses |
| `make_curves.py`, `make_figures.py`, `export_assets.py` | report figures from saved runs |
| `bg_examples.py` | Fig. 9 rows A and B: background estimates where the truth is known |
| `bg_public.py` | Table 4, public phone images (AstroSmartphoneDataset; `BG_PUBLIC_BENCH`) |
| `ablate_anchor.py`, `ablate_v1exact.py` | Sec. 6: the first protocol version against the current one (`V1` at the top: catalogues of that version) |
| `paper_figs.py`, `paper_figs2.py`, `make_drawio.py` | image panels and the pipeline diagram of the report (output paths at the top of each script) |
| `dblr_val_summary.csv`, `deblur_improved_rule.md` | Table 2 (tuning on the validation split) and the note on the selection rule |
