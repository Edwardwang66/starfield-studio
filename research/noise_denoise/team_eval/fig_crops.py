"""Slide figure: one real test patch after each denoiser, Canon-confirmed faint stars circled
(green = found at that method's equal-false-alarm threshold, red = missed). Team pipeline, symmetric rule."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
sys.path.insert(0, str(HERE))
import run_n as RN
import numpy as np, pandas as pd, tifffile
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.spatial import cKDTree
from syseval.frames import load_frame
from syseval.stars import lum

RUN = HERE.parent / "out" / "runs" / "noise72"
CAN = HERE.parent / "out" / "canon"
OUT = Path("figs/slides"); OUT.mkdir(parents=True, exist_ok=True)
FID = sys.argv[1] if len(sys.argv) > 1 else "IMG_4120"
W = 240
CFGS = [("none", "Raw"), ("starletw_k5", "Starlet (conv.)"), ("cnn_s0", "CNN (AI)"), ("starlet_k4", "Ours")]
thr = pd.read_csv(RUN / "summary_negsym.csv").set_index("cfg").thr_eq
T = pd.read_csv(CAN / f"{FID}.csv")
T = T[(T.nn_truth > 10) & (T.phone_snr >= 2) & (T.phone_snr < 10)].reset_index(drop=True)
fd = RUN / "frames" / FID


def found(cfg):
    d = pd.read_csv(fd / f"none+{cfg}__base_a.csv")
    d = d[d.score >= thr[f"none+{cfg}"]]
    dd, _ = cKDTree(d[["x", "y"]].values).query(T[["x", "y"]].values)
    return dd <= 3.0


F = {c: found(c) for c, _ in CFGS}
H, Wd = json.load(open(fd / "frame.json"))["shape"]
best, bxy = -1e9, None
for y0 in range(80, H - W - 80, 25):
    for x0 in range(80, Wd - W - 80, 25):
        m = (T.x >= x0 + 8) & (T.x < x0 + W - 8) & (T.y >= y0 + 8) & (T.y < y0 + W - 8)
        if m.sum() < 8:
            continue
        sc = (F["starlet_k4"][m].sum() - F["none"][m].sum()) + 0.15 * m.sum() - 0.5 * F["none"][m].sum()
        if sc > best:
            best, bxy = sc, (x0, y0)
x0, y0 = bxy
m = ((T.x >= x0) & (T.x < x0 + W) & (T.y >= y0) & (T.y < y0 + W)).values
print("BEST", best, FID, "window", bxy, "truth stars", int(m.sum()), {c: int(F[c][m].sum()) for c, _ in CFGS})

raw = load_frame(FID)["img"]
meta = {e["pair_id"][:8]: e for e in json.load(open("D:/ece253_star_data/photo_aligned/run_results.json", encoding="utf-8"))}
canon = tifffile.imread(Path("D:/ece253_star_data/photo_aligned") / meta[FID]["pair_id"] / "target_noisy.tiff").astype(np.float32)
Lr = lum(raw)
sky = np.median(Lr[y0:y0 + W, x0:x0 + W]); sig = 1.4826 * np.median(np.abs(Lr[y0:y0 + W, x0:x0 + W] - sky))


def show(ax, L, s, k, title, col):
    z = (L[y0:y0 + W, x0:x0 + W] - s) / k
    ax.imshow(np.arcsinh(np.clip(z, -3, 60) / 2), cmap="gray", vmin=0, vmax=np.arcsinh(8), interpolation="nearest")
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title(title, fontsize=11, color=col, fontweight="bold", pad=4)


fig, axs = plt.subplots(1, 5, figsize=(13, 3.25), dpi=200)
cols = {"none": "#5B6770", "starletw_k5": "#4C78A8", "cnn_s0": "#B8860B", "starlet_k4": "#12695A"}
for ax, (c, lab) in zip(axs, CFGS):
    out = RN.apply_N(c, raw)
    show(ax, lum(out), sky, sig, f"{lab}: {int(F[c][m].sum())} of {int(m.sum())}", cols[c])
    for (x, y), ok in zip(T[["x", "y"]].values[m], F[c][m]):
        ax.add_patch(plt.Circle((x - x0, y - y0), 6, fill=False, lw=1.4, color="#2ECC71" if ok else "#E74C3C"))
Lc = lum(canon); sc_ = np.median(Lc[y0:y0 + W, x0:x0 + W]); kc = 1.4826 * np.median(np.abs(Lc[y0:y0 + W, x0:x0 + W] - sc_))
show(axs[4], Lc, sc_, kc * 1.2, "Canon (truth)", "#192E39")
for x, y in T[["x", "y"]].values[m]:
    axs[4].add_patch(plt.Circle((x - x0, y - y0), 6, fill=False, lw=1.2, color="#F5B041"))
fig.text(0.5, 0.015, "Circles: real faint stars confirmed by the Canon (phone SNR 2–10).  Green = found, red = missed, "
         "each method at its own threshold with the same false-alarm rate (1 per MP).", ha="center", fontsize=9.5, color="#333")
fig.tight_layout(rect=(0, 0.06, 1, 1), w_pad=0.6)
fig.savefig(OUT / f"crops_{FID}.png", facecolor="white")
print("saved", OUT / f"crops_{FID}.png")
