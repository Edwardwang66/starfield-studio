"""Experiment B: gradient injection on the real iPhone frames (luminance).
For each frame, add a known gradient G (5 families x 6 random draws, p-p 20-80 % of the frame's sky level),
estimate the background before and after, and score how well (B_after - B_before) recovers G:
    err = std(dB - G) / std(G)   (% ; offset removed)
The star mask is computed once on the original frame and reused (G is smooth; the mask threshold is local)."""
import os, sys, json, time
os.environ.setdefault("SKYBG_ORT_THREADS", "1")
import numpy as np, pandas as pd, tifffile
from concurrent.futures import ProcessPoolExecutor

from skybg.config import OUT, DATA, pairs_with
from skybg import sim, gx
from skybg.core import lum, star_mask, bg_poly2, bg_poly2_tps

PER_FAMILY = int(os.environ.get("B_PER_FAMILY", 6))


def estimate_all(L, mask, mask_deep):
    out = {}
    out["poly2"] = bg_poly2(L, mask)
    out["poly2_tps"], _ = bg_poly2_tps(L, mask)
    out["graxpert"] = gx.background(L)
    out["v:poly2_tps_deepmask"], _ = bg_poly2_tps(L, mask_deep)
    out["v:graxpert_area"] = gx.background(L, shrink="area")
    out["v:graxpert_maskmed"] = gx.background(L, shrink="maskmed", mask=mask_deep)
    out["v:graxpert_maskmed+poly2"] = out["v:graxpert_maskmed"] + bg_poly2(L - out["v:graxpert_maskmed"], mask_deep)
    return out


def run_frame(args):
    k, pid = args
    t0 = time.time()
    L = lum(tifffile.imread(DATA / pid / "input.tiff"))
    H, W = L.shape
    mask = star_mask(L); mask_deep = star_mask(L, deep=True)
    level = float(np.median(L[~mask]))
    base = estimate_all(L, mask, mask_deep)
    rng = np.random.default_rng(5000 + k)
    sub = (slice(None, None, 4), slice(None, None, 4))
    rows = []
    for fam in sim.FAMILIES:
        for r in range(PER_FAMILY):
            amp = rng.uniform(0.2, 0.8)
            s = sim.shape(fam, H, W, rng)
            G = (level * amp * (s - s.mean())).astype(np.float32)
            after = estimate_all(L + G, mask, mask_deep)
            g = G[sub]; sg = float(g.std())
            for m in base:
                d = (after[m] - base[m])[sub] - g
                rows.append(dict(pair=pid, family=fam, draw=r, amp=amp, method=m, level=level,
                                 err=100 * float(d.std()) / sg, err_sky=100 * float(d.std()) / level))
    return rows, pid, time.time() - t0


if __name__ == "__main__":
    frames = pairs_with("input.tiff")
    rows = []
    with ProcessPoolExecutor(int(os.environ.get("B_WORKERS", 6))) as ex:
        for rr, pid, dt in ex.map(run_frame, list(enumerate(frames))):
            rows += rr
            print(f"B {pid} done ({dt:.0f}s)", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "B_cases.csv", index=False)
    summ = df.groupby("method")[["err", "err_sky"]].median()
    fam = df.pivot_table(index="method", columns="family", values="err", aggfunc="median")
    print(f"{df.groupby('method').size().iloc[0]} cases per method on {len(frames)} frames")
    print(summ.round(3).to_string()); print(fam.round(2).to_string())
    json.dump(dict(n_frames=len(frames), n_cases=int(df.groupby('method').size().iloc[0]),
                   median=summ.round(4).to_dict(), mean=df.groupby("method")[["err", "err_sky"]].mean().round(4).to_dict(),
                   by_family_err=fam.round(3).to_dict()), open(OUT / "B_summary.json", "w"), indent=1)
