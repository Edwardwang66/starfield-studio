"""Public-dataset check of the background methods: experiment B's gradient-injection test on AstroSmartphoneDataset.

Data: Parisot, AstroSmartphoneDataset v1.0.0, Zenodo 10.5281/zenodo.14933725, CC BY-NC 4.0 (Google Pixel 4a / 6 /
8a / 8 Pro night-sky JPEGs). We use the 50 test captures frozen in E:/ece253/benchmark/external_manifest.csv
(seed 253, filters: moon/planet close-ups, sky < 50 %, near duplicates), already linearised by inverse sRGB and
resized to 1008 x 756 (E:/ece253/work/ext_lin/*.npz, scripts/05_external.py).

Test (same as E:/ece253/repro/run_B.py): per image, add a known smooth gradient G (5 families x 6 draws, peak-to-peak
20-80 % of the image's sky level), estimate the background before and after, and score how well the estimated
change recovers G:  err = std(dB - G) / std(G) in %, offset removed, on every 4th pixel of the whole frame. The star
mask is computed once on the original image. Methods and parameters are those of the paper, unchanged; run once.

Set BG_PUBLIC_BENCH to the folder holding benchmark/external_manifest.csv and work/ext_lin/*.npz, then
  uv run python research/downstream_eval/analysis/bg_public.py      -> out/public_bg/cases.csv, summary.json
"""
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("SKYBG_ORT_THREADS", "1")
REPO = Path(__file__).resolve().parents[3]
REPRO = REPO / "research" / "background"
sys.path.insert(0, str(REPRO))
import numpy as np
import pandas as pd

from skybg import gx, sim
from skybg.core import bg_poly2, bg_poly2_tps, lum, star_mask

BENCH = Path(os.environ.get("BG_PUBLIC_BENCH", REPO / "data" / "public_bench"))
OUT = Path(os.environ.get("SYSEVAL_OUT", REPO / "out")) / "public_bg"
PER_FAMILY = 6
SUB = (slice(None, None, 4), slice(None, None, 4))
NAMES = {"poly2": "poly2", "graxpert": "GraXpert BGE", "poly2_tps": "P+R"}


def estimates(L, mask):
    return {"poly2": bg_poly2(L, mask), "poly2_tps": bg_poly2_tps(L, mask)[0], "graxpert": gx.background(L)}


def run_image(args):
    k, key, device = args
    t0 = time.time()
    L = lum(np.load(BENCH / "work" / "ext_lin" / f"{key}.npz")["img"])
    H, W = L.shape
    mask = star_mask(L)
    level = float(np.median(L[~mask]))
    base = estimates(L, mask)
    rng = np.random.default_rng(7000 + k)
    rows = []
    for fam in sim.FAMILIES:
        for r in range(PER_FAMILY):
            amp = rng.uniform(0.2, 0.8)
            s = sim.shape(fam, H, W, rng)
            G = (level * amp * (s - s.mean())).astype(np.float32)
            after = estimates(L + G, mask)
            g = G[SUB]
            sg = float(g.std())
            for m in base:
                d = (after[m] - base[m])[SUB] - g
                rows.append(dict(key=key, device=device, family=fam, draw=r, amp=amp, method=m, level=level,
                                 err=100 * float(d.std()) / sg))
    return rows, key, time.time() - t0


def boot_ci(df, m, n=1000, seed=0):
    """95 % bootstrap interval of the median error, resampling images."""
    per = {k: g.err.values for k, g in df[df.method == m].groupby("key")}
    keys = list(per)
    rng = np.random.default_rng(seed)
    meds = [np.median(np.concatenate([per[keys[i]] for i in rng.integers(0, len(keys), len(keys))])) for _ in range(n)]
    return [float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    man = pd.read_csv(BENCH / "benchmark" / "external_manifest.csv")
    test = man[man.split == "test"].sort_values("key").reset_index(drop=True)
    jobs = [(k, r.key, r.device) for k, r in test.iterrows()]
    rows = []
    with ProcessPoolExecutor(int(os.environ.get("PB_WORKERS", 6))) as ex:
        for rr, key, dt in ex.map(run_image, jobs):
            rows += rr
            print(f"{key} done ({dt:.0f}s)", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "cases.csv", index=False)
    summ = {}
    for m in NAMES:
        e = df[df.method == m].err
        summ[NAMES[m]] = dict(median=float(e.median()), ci95=boot_ci(df, m),
                              by_family={f: float(g.err.median()) for f, g in df[df.method == m].groupby("family")},
                              by_device={d: float(g.err.median()) for d, g in df[df.method == m].groupby("device")})
    wins = df.pivot_table(index=["key", "family", "draw"], columns="method", values="err")
    summ["P+R best share"] = float((wins.idxmin(axis=1) == "poly2_tps").mean())
    summ["n_images"] = int(df.key.nunique())
    summ["n_cases_per_method"] = int(len(wins))
    summ["devices"] = test.device.value_counts().to_dict()
    json.dump(summ, open(OUT / "summary.json", "w"), indent=1)
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
