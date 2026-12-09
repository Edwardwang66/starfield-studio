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
uv run reproduce.py check      # data 
uv run reproduce.py model      # download the GraXpert models
uv run reproduce.py smoke      # one frame, compared with our run
uv run reproduce.py all        # every experiment 
```
