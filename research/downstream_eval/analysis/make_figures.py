"""Comparison figures for the report (test frame IMG_4120, which has the phone input.tiff and both Canon images).

fig_background.png  raw phone vs poly2 / GraXpert BGE / P+R, whole frame, one display stretch for all panels.
fig_deblur.png      one crop: raw phone, Wiener, GraXpert deconvolution, gxflux (same stretch), and Canon.
fig_canon_pairs.png Canon "close pairs" used for the real-pair check: phone raw vs Canon (undenoised, denoised).

usage: uv run python analysis/make_figures.py   -> out/figures/
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syseval.config import DATA, OUT
from syseval.frames import load_frame, _meta
from syseval.modules import B_METHODS, get_I
from syseval.stars import lum

FID = "IMG_4120"
EN = "--en" in sys.argv          # English labels for the report; files get an _en suffix
SUF = "_en" if EN else ""
FIG = OUT / "figures"
plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"], "axes.unicode_minus": False})


def stretch(L, lo, hi):
    """asinh display stretch with fixed black/white points (same numbers for every panel that is compared)."""
    x = np.clip((L - lo) / (hi - lo), 0, None)
    return np.clip(np.arcsinh(10 * x) / np.arcsinh(10), 0, 1)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    fr = load_frame(FID)
    raw = fr["img"]
    ctx = {"origin": fr["origin"], "fid": FID}
    pid = _meta()[FID]["pair_id"]
    can = lum(tifffile.imread(DATA / pid / "target.tiff").astype(np.float32))
    can_n = lum(tifffile.imread(DATA / pid / "target_noisy.tiff").astype(np.float32))

    # ---------------- background
    outs = {("Raw" if EN else "原图"): raw}
    for k, name in ((("poly2", "poly2 (conventional)"), ("gx", "GraXpert BGE (AI)"), ("pr", "P+R (modified)")) if EN else
                    (("poly2", "poly2（传统）"), ("gx", "GraXpert BGE（AI）"), ("pr", "P+R（改进）"))):
        outs[name] = B_METHODS[k](raw, dict(ctx))
    Lr = lum(raw)[::4, ::4]
    lo, hi = np.percentile(Lr, 1), np.percentile(Lr, 99.7)
    fig, axs = plt.subplots(1, 4, figsize=(16, 4.6))
    flat = {}
    for ax, (name, im) in zip(axs, outs.items()):
        L = lum(im)[::4, ::4]
        ax.imshow(stretch(L, lo, hi), cmap="gray", vmin=0, vmax=1)
        ax.set_title(name, fontsize=12)
        ax.axis("off")
    fig.suptitle(f"Test frame {FID[4:]} before and after background removal (one display stretch for all panels)" if EN else
                 f"{FID[4:]}（测试帧）去背景前后，四幅图用同一显示拉伸", fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / f"fig_background{SUF}.png", dpi=130)
    plt.close(fig)

    # ---------------- deblurring crop: densest patch of moderately bright Canon truth stars
    T = pd.read_csv(OUT / "canon" / f"{FID}.csv")
    T = T[(T.phone_snr > 8) & (T.phone_snr < 300)]
    xy = T[["x", "y"]].values
    fy, fx = np.nonzero(can != 0)                      # Canon stars are compact only near its optical centre:
    c0 = np.array([fx.mean(), fy.mean()])             # take the crop within 350 px of the footprint centre
    n = np.array([len(v) for v in cKDTree(xy).query_ball_point(xy, 45)])
    n[np.hypot(*(xy - c0).T) > 350] = -1
    cx, cy = xy[np.argmax(n)].astype(int)
    h = 60
    sl = (slice(cy - h, cy + h), slice(cx - h, cx + h))
    dbl = {("Phone raw" if EN else "手机原图"): raw}
    for k, name in ((("wglob", "Wiener (conventional)"), ("gxdec", "GraXpert deconv. (AI)"), ("gxflux@2", "gxflux (modified)")) if EN else
                    (("wglob", "Wiener（传统）"), ("gxdec", "GraXpert 反卷积（AI）"), ("gxflux@2", "gxflux（改进）"))):
        dbl[name] = get_I(k)(raw, dict(ctx))
    Lc = lum(raw)[sl]
    lo, hi = np.median(Lc), np.percentile(Lc, 99.8)
    fig, axs = plt.subplots(1, 5, figsize=(17, 3.9))
    for ax, (name, im) in zip(axs, dbl.items()):
        ax.imshow(stretch(lum(im)[sl], lo, hi), cmap="gray", vmin=0, vmax=1, interpolation="nearest")
        ax.set_title(name, fontsize=12)
        ax.axis("off")
    C = can[sl]
    axs[4].imshow(stretch(C, np.median(C), np.percentile(C, 99.8)), cmap="gray", vmin=0, vmax=1, interpolation="nearest")
    axs[4].set_title("Canon (reference, on phone grid)" if EN else "Canon（参考，已重采样到手机网格）", fontsize=12)
    axs[4].axis("off")
    fig.suptitle(f"Test frame {FID[4:]}, one {2 * h} x {2 * h} px region; the first four panels share one display stretch" if EN else
                 f"{FID[4:]} 同一块 {2 * h}×{2 * h} px 天区；前四幅用同一显示拉伸（GraXpert 反卷积变暗 = 亮度丢失）", fontsize=12)
    fig.tight_layout()
    fig.savefig(FIG / f"fig_deblur{SUF}.png", dpi=130)
    plt.close(fig)

    # ---------------- Canon "pairs": why the real-pair check is not usable
    A = pd.read_csv(OUT / "canon" / f"{FID}.csv")
    axy = A[["x", "y"]].values
    tr = cKDTree(axy)
    cand = []
    for i, j in tr.query_pairs(8.01):
        s = np.hypot(*(axy[i] - axy[j]))
        lo_, hi_ = sorted((A.canon_score[i], A.canon_score[j]))
        if s >= 4 and hi_ / lo_ <= 3 and lo_ >= 12 and len(tr.query_ball_point((axy[i] + axy[j]) / 2, 12)) == 2:
            cand.append((s, i, j))
    cand = sorted(cand)[-3:]
    if cand:
        fig, axs = plt.subplots(len(cand), 3, figsize=(9, 3 * len(cand)), squeeze=False)
        for r, (s, i, j) in enumerate(cand):
            mx, my = ((axy[i] + axy[j]) / 2).astype(int)
            w = 16
            ss = (slice(my - w, my + w), slice(mx - w, mx + w))
            names = ("Phone raw", "Canon, undenoised", "Canon, denoised") if EN else ("手机原图", "Canon 未去噪", "Canon 去噪")
            for c, (name, L) in enumerate(zip(names, (lum(raw), can_n, can))):
                P_ = L[ss]
                axs[r, c].imshow(stretch(P_, np.median(P_), np.percentile(P_, 99.9)), cmap="gray", interpolation="nearest")
                axs[r, c].plot(axy[[i, j], 0] - (mx - w), axy[[i, j], 1] - (my - w), "o", mfc="none", mec="tab:red", ms=9)
                axs[r, c].set_title((f"{name} (separation {s:.1f} px)" if EN else f"{name}（相距 {s:.1f} px）") if c == 0 else name, fontsize=10)
                axs[r, c].axis("off")
        fig.suptitle('A Canon "close pair" (red circles: the two Canon detections)' if EN else "Canon 星表里的近距\"双星\"（红圈 = Canon 的两个检出）", fontsize=12)
        fig.tight_layout()
        fig.savefig(FIG / f"fig_canon_pairs{SUF}.png", dpi=130)
        plt.close(fig)
    json.dump(dict(frame=FID, crop_center=[int(cx), int(cy)], crop=2 * h, pairs=[[float(s), int(i), int(j)] for s, i, j in cand]),
              open(FIG / "figures.json", "w"), indent=1)
    print("figures written to", FIG)


if __name__ == "__main__":
    main()
