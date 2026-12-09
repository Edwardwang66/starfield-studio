"""Real-frame check of the 'sky brightness variation' (Figure 2 style) and a held-out version.
For every phone frame (luminance):
  train  : the 144 cells used for fitting (12 x 12, same star mask)  -> amplitude (max-min)/level, RMS
  offset : 11 x 11 cells shifted by half a cell (never used for fitting)
  grid24 : 24 x 24 cells
  loo    : leave-one-cell-out prediction RMS (poly2, poly2_tps only)
Also writes figure 2 (same crop, same stretch, star inset) for one frame."""
import os, sys, json
os.environ.setdefault("SKYBG_ORT_THREADS", "2")
import numpy as np, pandas as pd, tifffile
from concurrent.futures import ProcessPoolExecutor

from skybg.config import OUT, DATA, pairs_with
from skybg import gx
from skybg.core import lum, star_mask, grid_stat, cells, bg_poly2, bg_poly2_tps, loo_residuals, amp_pct, rms_pct

FIG_PAIR = os.environ.get("FIG_PAIR", "IMG_4121__463A7478")


def all_methods(L, mask, mask_deep):
    out = {"none": np.full_like(L, float(np.median(L[~mask])))}
    out["poly2"] = bg_poly2(L, mask)
    out["poly2_tps"], _ = bg_poly2_tps(L, mask)
    out["graxpert"] = gx.background(L)
    out["v:poly2_tps_deepmask"], _ = bg_poly2_tps(L, mask_deep)
    out["v:graxpert_maskmed"] = gx.background(L, shrink="maskmed", mask=mask_deep)
    out["v:graxpert_maskmed+poly2"] = out["v:graxpert_maskmed"] + bg_poly2(L - out["v:graxpert_maskmed"], mask_deep)
    return out


def offset_cells(Y, mask):
    H, W = Y.shape
    hy, hx = H / 24, W / 24
    y0, y1, x0, x1 = int(hy), int(H - hy), int(hx), int(W - hx)
    v, _, _ = grid_stat(Y[y0:y1, x0:x1], mask[y0:y1, x0:x1], 11)
    return v


def run_frame(pid):
    L = lum(tifffile.imread(DATA / pid / "input.tiff"))
    H, W = L.shape
    mask = star_mask(L); mask_deep = star_mask(L, deep=True)
    level = float(np.median(L[~mask]))
    Bs = all_methods(L, mask, mask_deep)
    v12, CY, CX = cells(L, mask)
    rows = []
    for m, B in Bs.items():
        Y = L - B + float(B.mean())
        tr, _, _ = grid_stat(Y, mask, 12)
        off = offset_cells(Y, mask)
        g24, _, _ = grid_stat(Y, mask, 24)
        r = dict(pair=pid, method=m, level=level,
                 train_amp=amp_pct(tr, level), train_rms=rms_pct(tr, level),
                 offset_amp=amp_pct(off, level), offset_rms=rms_pct(off, level),
                 grid24_amp=amp_pct(g24, level), grid24_rms=rms_pct(g24, level))
        if m in ("poly2", "poly2_tps"):
            r["loo_rms"] = rms_pct(loo_residuals(v12, CY, CX, H, W, m), level)
        rows.append(r)
    return rows


def figure(pid):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    L = lum(tifffile.imread(DATA / pid / "input.tiff"))
    H, W = L.shape
    mask = star_mask(L)
    level = float(np.median(L[~mask]))
    Bs = {"Raw": np.full_like(L, level), "poly2": bg_poly2(L, mask),
          "P+R (poly2 + TPS)": bg_poly2_tps(L, mask)[0], "GraXpert": gx.background(L)}
    stats = {r["method"]: r for r in run_frame(pid)}
    key = {"Raw": "none", "poly2": "poly2", "P+R (poly2 + TPS)": "poly2_tps", "GraXpert": "graxpert"}
    # brightest isolated star in the central crop for the inset
    cy0, cx0 = H // 2, W // 2; hs = min(H, W) // 2 - 50
    crop = (slice(cy0 - hs, cy0 + hs), slice(cx0 - hs, cx0 + hs))
    sub = L[crop].copy(); sub[:40] = sub[-40:] = 0; sub[:, :40] = sub[:, -40:] = 0
    sy, sx = np.unravel_index(np.argmax(cv_blur(sub)), sub.shape)
    fig, axs = plt.subplots(1, 4, figsize=(16, 4.6))
    lo, hi = level * 0.55, level * 1.45
    for ax, (name, B) in zip(axs, Bs.items()):
        Y = (L - B + float(B.mean()))[crop]
        ax.imshow(np.clip((Y - lo) / (hi - lo), 0, 1), cmap="gray", interpolation="nearest")
        s = stats[key[name]]
        ax.set_title(f"{name}\nfit cells {s['train_amp']:.2f}%   offset cells {s['offset_amp']:.2f}%", fontsize=10)
        ax.set_xticks([]); ax.set_yticks([])
        ins = ax.inset_axes([0.62, 0.62, 0.36, 0.36])
        st = Y[max(0, sy - 20):sy + 20, max(0, sx - 20):sx + 20]
        ins.imshow(np.arcsinh((st - np.median(Y)) / (0.05 * level)), cmap="gray")
        ins.set_xticks([]); ins.set_yticks([])
    fig.suptitle(f"{pid}  same crop, same stretch; % = (max - min) of 12x12 cell levels / sky level", fontsize=11)
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    fig.savefig(OUT / "fig2_repro.png", dpi=130)


def cv_blur(a):
    import cv2
    return cv2.GaussianBlur(a, (0, 0), 2)


if __name__ == "__main__":
    if "--fig-only" in sys.argv:
        figure(FIG_PAIR); sys.exit(0)
    frames = pairs_with("input.tiff")
    rows = []
    with ProcessPoolExecutor(int(os.environ.get("R_WORKERS", 4))) as ex:
        for rr in ex.map(run_frame, frames):
            rows += rr
            print(rr[0]["pair"], "done", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "R_frames.csv", index=False)
    cols = ["train_amp", "offset_amp", "grid24_amp", "train_rms", "offset_rms", "grid24_rms", "loo_rms"]
    summ = df.groupby("method")[cols].median()
    print(summ.round(2).to_string())
    json.dump(dict(n_frames=len(frames), median=summ.round(4).to_dict()), open(OUT / "R_summary.json", "w"), indent=1)
    figure(FIG_PAIR)
