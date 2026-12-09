# Reproduce the results

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/) and about 8 GB of RAM (Windows, Linux or macOS).

**1. Code and environment**
```
git clone https://github.com/Edwardwang66/starfield-studio
cd starfield-studio/research/repro
uv sync
```

**2. Data.** Download the folder `photo_aligned` (4.1 GB) from
[Google Drive](https://drive.google.com/drive/folders/1mYs_Xn0nJ-ECDlnFETj7zL1E5dH-lglP) into `data/`,
so that `data/photo_aligned/run_results.json` exists. Details: [`data/README.md`](data/README.md).

**3. Run**
```
uv run reproduce.py check      # data and models in place?
uv run reproduce.py model      # download the GraXpert models
uv run reproduce.py smoke      # one frame, compared with our run
uv run reproduce.py all        # every experiment below
uv run reproduce.py compare    # your numbers against the report
```

| Command | Reproduces |
|---|---|
| `uv run reproduce.py chain` | Table 6 (restoration chains) |
| `uv run reproduce.py noise` | Table 3, noise rows |
| `uv run reproduce.py main` | Table 3, background and blur rows |
| `uv run reproduce.py background` | Table 4 (background accuracy) |
| `uv run reproduce.py blur-symmetric` | Sec. 6, deconvolution under the symmetric false-alarm rule |

Outputs go to `out/`, one log per step in `out/logs/`. Our results are in `results/`;
`uv run tools/check_report_numbers.py` checks them against the report.
