"""Figure materials for writing: full-resolution images, crops and the data behind them, plus redrawn figures.

Test frame IMG_4120 (phone input.tiff, Canon target.tiff). Everything is written to out/assets/:

background/   per method: full-frame luminance as 16-bit PNG (linear, one scale for all methods) and as an 8-bit
              display PNG (one asinh stretch for all), the estimated background model (Y - output) as 8-bit PNG and
              as a 1/4-size float .npy, and row/column sky profiles (CSV).
deblur/       crops (a real pair confirmed by Canon, injected pairs at 4/5/6 px, a bright star) for raw, Wiener,
              GraXpert deconvolution, gxflux and Canon: 16-bit linear PNG + 8x nearest-neighbour display PNG;
              median radial profile and enclosed flux of bright stars per method (CSV).
fig_*_v2.png  redrawn figures at 300 dpi (English labels).
assets.json   scales and stretches used, crop positions.

usage: uv run python analysis/export_assets.py
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import tifffile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syseval.config import DATA, OUT, P
from syseval.frames import load_frame, _meta
from syseval.inject import make_injection
from syseval.modules import B_METHODS, get_I
from syseval.stars import lum, psf_star_list

FID = "IMG_4120"
A = OUT / "assets"
COL = {"Raw": "#5f5e5a", "poly2": "#2a78d6", "GraXpert BGE": "#eb6834", "P+R": "#1baf7a",
       "Wiener": "#2a78d6", "GraXpert deconv.": "#eb6834", "gxflux": "#1baf7a"}


def asinh(L, lo, hi):
    x = np.clip((L - lo) / (hi - lo), 0, None)
    return np.clip(np.arcsinh(10 * x) / np.arcsinh(10), 0, 1)


def save16(path, L, lo, hi):
    cv2.imwrite(str(path), np.round(np.clip((L - lo) / (hi - lo), 0, 1) * 65535).astype(np.uint16))


def save8(path, D, up=1):
    im = np.round(D * 255).astype(np.uint8)
    if up > 1:
        im = cv2.resize(im, None, fx=up, fy=up, interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(str(path), im)


def star_profiles(Ls, xs, ys, h=15):
    """Median radial profile and enclosed flux of bright isolated stars, normalised by each star's raw flux (r <= 12)."""
    yy, xx = np.mgrid[-h:h + 1, -h:h + 1]
    rr = np.hypot(yy, xx)
    ann, ap = (rr >= 12) & (rr <= 15), rr <= 12
    redges = np.arange(0, 13, 1.0)                 # 1 px rings: every ring holds pixel centres
    renc = np.arange(0.5, 12.5, 0.5)
    raw = Ls["Raw"]
    out = {k: [] for k in Ls}
    for x, y in zip(xs, ys):
        ix, iy = int(round(x)), int(round(y))
        if iy - h < 0 or ix - h < 0 or iy + h >= raw.shape[0] or ix + h >= raw.shape[1]:
            continue
        cut = {k: L[iy - h:iy + h + 1, ix - h:ix + h + 1] for k, L in Ls.items()}
        c0 = cut["Raw"] - np.median(cut["Raw"][ann])
        f0 = c0[ap].sum()
        if f0 <= 0:
            continue
        for k, c in cut.items():
            c = (c - np.median(c[ann])) / f0
            prof = [c[(rr >= a) & (rr < b)].mean() for a, b in zip(redges[:-1], redges[1:])]
            enc = [c[rr <= r].sum() for r in renc]
            out[k].append((prof, enc))
    rows, rows_e = [], []
    for k, v in out.items():
        prof = np.median([p for p, _ in v], 0)
        enc = np.median([e for _, e in v], 0)
        for r, p in zip(redges[:-1] + 0.5, prof):
            rows.append(dict(method=k, radius_px=r, profile=p, n_stars=len(v)))
        for r, e in zip(renc, enc):
            rows_e.append(dict(method=k, radius_px=r, enclosed_flux=e, n_stars=len(v)))
    return pd.DataFrame(rows), pd.DataFrame(rows_e)


def main():
    (A / "background").mkdir(parents=True, exist_ok=True)
    (A / "deblur").mkdir(parents=True, exist_ok=True)
    fr = load_frame(FID)
    raw = fr["img"]
    ctx = {"origin": fr["origin"], "fid": FID}
    inj, tab = make_injection(raw, P.seed + int(FID[4:8]))     # the same injections as the runs
    can = lum(tifffile.imread(DATA / _meta()[FID]["pair_id"] / "target.tiff").astype(np.float32))
    info = {"frame": FID}

    # ---------------- background
    Bout = {"Raw": raw}
    for k, name in (("poly2", "poly2"), ("gx", "GraXpert BGE"), ("pr", "P+R")):
        Bout[name] = B_METHODS[k](raw, dict(ctx))
    Lr = lum(raw)
    lo16, hi16 = float(np.percentile(Lr, 0.1)), float(np.percentile(Lr, 99.99))
    lo, hi = float(np.percentile(Lr[::4, ::4], 1)), float(np.percentile(Lr[::4, ::4], 99.7))
    info["background"] = dict(png16_scale=[lo16, hi16], display_stretch=[lo, hi])
    prof_rows, models = [], {}
    for name, im in Bout.items():
        L = lum(im)
        tag = name.replace(" ", "_").replace("+", "p")
        save16(A / "background" / f"{tag}_lum16.png", L, lo16, hi16)
        save8(A / "background" / f"{tag}_display.png", asinh(L, lo, hi))
        if name != "Raw":
            M = Lr - L                                         # background model minus its median
            models[name] = M
            np.save(A / "background" / f"{tag}_model_quarter.npy", cv2.resize(M, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA))
        # sky profiles: median over the middle third of rows / columns (stars barely move a median)
        H, W = L.shape
        for axis, label in ((0, "x"), (1, "y")):
            band = L[H // 3:2 * H // 3, :] if axis == 0 else L[:, W // 3:2 * W // 3]
            med = np.median(band, axis=axis)
            pos = np.arange(len(med))
            k = 25
            med = np.convolve(med, np.ones(k) / k, mode="same")
            for p_, v in zip(pos[k:-k:5], med[k:-k:5]):
                prof_rows.append(dict(method=name, axis=label, position_px=int(p_), sky=float(v)))
    prof = pd.DataFrame(prof_rows)
    prof.to_csv(A / "background" / "sky_profiles.csv", index=False)
    vmax = max(np.percentile(np.abs(m), 99.5) for m in models.values())
    for name, M in models.items():
        tag = name.replace(" ", "_").replace("+", "p")
        rgb = plt.get_cmap("RdBu_r")(np.clip(M / vmax / 2 + 0.5, 0, 1))[..., :3]
        cv2.imwrite(str(A / "background" / f"{tag}_model.png"), (rgb[..., ::-1] * 255).astype(np.uint8))
    info["background"]["model_colour_range"] = [-vmax, vmax]

    # redrawn background figure: frames + sky profiles
    fig = plt.figure(figsize=(7.2, 4.6))
    gs = fig.add_gridspec(2, 4, height_ratios=[1.25, 1])
    for i, (name, im) in enumerate(Bout.items()):
        ax = fig.add_subplot(gs[0, i])
        ax.imshow(asinh(lum(im)[::3, ::3], lo, hi), cmap="gray", vmin=0, vmax=1)
        ax.set_title(name, fontsize=8)
        ax.axis("off")
    for j, axis in enumerate(("x", "y")):
        ax = fig.add_subplot(gs[1, 2 * j:2 * j + 2])
        for name in Bout:
            d = prof[(prof.method == name) & (prof.axis == axis)]
            ax.plot(d.position_px, d.sky / np.median(d.sky), color=COL[name], lw=1.5,
                    ls="--" if name == "Raw" else "-", label=name)
        ax.set_xlabel(f"{axis} position (px)", fontsize=8)
        ax.set_ylabel("sky / median", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.grid(color="#e6e5e0", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        if j == 1:
            ax.legend(fontsize=6.5, frameon=False)
    fig.tight_layout()
    fig.savefig(A / "fig_background_v2.png", dpi=300)
    plt.close(fig)

    # ---------------- deblurring
    meth = [("Raw", None), ("Wiener", "wglob"), ("GraXpert deconv.", "gxdec"), ("gxflux", "gxflux@2")]
    base = {n: (raw if k is None else get_I(k)(raw, dict(ctx))) for n, k in meth}
    injd = {n: (inj if k is None else get_I(k)(inj, dict(ctx))) for n, k in meth}
    Lb = {n: lum(v) for n, v in base.items()}
    Li = {n: lum(v) for n, v in injd.items()}
    fj = json.load(open(OUT / "figures" / "figures.json"))
    crops = [dict(name="real_pair", src="base", cx=fj["crop_center"][0], cy=fj["crop_center"][1], h=30, canon=True)]
    pairs = tab[(tab.kind == "pair") & (tab.ratio == 1.0)]
    for sep in (4.0, 5.0, 6.0):
        site = pairs[pairs.sep == sep].site.iloc[0]
        q = pairs[pairs.site == site]
        crops.append(dict(name=f"injected_pair_{int(sep)}px", src="inj", cx=int(round(q.x.mean())), cy=int(round(q.y.mean())), h=14, canon=False,
                          truth=[(float(r.x), float(r.y), float(r.flux)) for r in q.itertuples()]))
    xs, ys, _ = psf_star_list(raw)
    # bright isolated star that lies well inside the Canon footprint and near its optical centre
    fy_, fx_ = np.nonzero(can != 0)
    c0 = np.array([fx_.mean(), fy_.mean()])
    order = np.argsort(np.hypot(xs - c0[0], ys - c0[1]))
    k = next(int(j) for j in order
             if (can[int(ys[j]) - 20:int(ys[j]) + 21, int(xs[j]) - 20:int(xs[j]) + 21] != 0).all())
    crops.append(dict(name="bright_star", src="base", cx=int(round(xs[k])), cy=int(round(ys[k])), h=14, canon=True))
    info["deblur_crops"] = crops
    for c in crops:
        Ls = Lb if c["src"] == "base" else Li
        sl = (slice(c["cy"] - c["h"], c["cy"] + c["h"]), slice(c["cx"] - c["h"], c["cx"] + c["h"]))
        r = Ls["Raw"][sl]
        lo_, hi_ = float(np.median(r)), float(np.percentile(r, 99.8))
        a16 = min(float(L[sl].min()) for L in Ls.values())
        b16 = max(float(L[sl].max()) for L in Ls.values())
        c.update(display_stretch=[lo_, hi_], png16_scale=[a16, b16])
        for n, L in Ls.items():
            tag = n.replace(" ", "_").replace(".", "")
            save16(A / "deblur" / f"{c['name']}__{tag}_lum16.png", L[sl], a16, b16)
            save8(A / "deblur" / f"{c['name']}__{tag}_display_x8.png", asinh(L[sl], lo_, hi_), up=8)
        if c["canon"]:
            C = can[sl]
            save8(A / "deblur" / f"{c['name']}__Canon_display_x8.png", asinh(C, np.median(C), np.percentile(C, 99.8)), up=8)
        if c.get("truth"):
            # reference for injected pairs: the true positions and fluxes rendered with a 2.5 px FWHM Gaussian (Canon-like)
            yy, xx = np.mgrid[c["cy"] - c["h"]:c["cy"] + c["h"], c["cx"] - c["h"]:c["cx"] + c["h"]].astype(float)
            s_ = 2.5 / 2.3548
            T = sum(f / (2 * np.pi * s_ ** 2) * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s_ ** 2)) for x, y, f in c["truth"])
            save8(A / "deblur" / f"{c['name']}__Truth_display_x8.png", asinh(T, 0.0, float(np.percentile(T, 99.8))), up=8)
    sp, se = star_profiles(Lb, xs, ys)
    sp.to_csv(A / "deblur" / "star_profiles.csv", index=False)
    se.to_csv(A / "deblur" / "star_enclosed_flux.csv", index=False)

    # redrawn deblurring figure: rows = examples, columns = methods (+ Canon where available)
    names = [m for m, _ in meth] + ["Canon"]
    fig, axs = plt.subplots(len(crops), 5, figsize=(7.2, 1.5 * len(crops) + 0.3))
    for i, c in enumerate(crops):
        Ls = Lb if c["src"] == "base" else Li
        sl = (slice(c["cy"] - c["h"], c["cy"] + c["h"]), slice(c["cx"] - c["h"], c["cx"] + c["h"]))
        lo_, hi_ = c["display_stretch"]
        for j, n in enumerate(names):
            ax = axs[i, j]
            ax.axis("off")
            if n == "Canon":
                if c["canon"]:
                    C = can[sl]
                    ax.imshow(asinh(C, np.median(C), np.percentile(C, 99.8)), cmap="gray", interpolation="nearest")
                continue
            ax.imshow(asinh(Ls[n][sl], lo_, hi_), cmap="gray", vmin=0, vmax=1, interpolation="nearest")
            if i == 0:
                ax.set_title(n, fontsize=8)
        label = {"real_pair": "real pair", "bright_star": "bright star"}.get(c["name"], c["name"].replace("injected_pair_", "injected ").replace("px", " px"))
        axs[i, 0].text(-0.08, 0.5, label, transform=axs[i, 0].transAxes, rotation=90, va="center", ha="right", fontsize=7.5)
    axs[0, 4].set_title("Canon", fontsize=8)
    fig.tight_layout()
    fig.savefig(A / "fig_deblur_v2.png", dpi=300)
    plt.close(fig)

    # star profile figure: radial profile and enclosed flux
    # drawn at its print size in the paper (about 3.6 in wide), so fonts print at 7-8 pt
    fig, axs = plt.subplots(2, 1, figsize=(3.6, 4.1), sharex=True)
    for n in Lb:
        d, e = sp[sp.method == n], se[se.method == n]
        kw = dict(color=COL[n], lw=1.6, ls="--" if n == "Raw" else "-", label=n)
        axs[0].plot(d.radius_px, d.profile, marker="o", ms=3, **kw)
        axs[1].plot(e.radius_px, e.enclosed_flux, **kw)
    axs[0].set_ylabel("brightness / raw flux", fontsize=8)
    axs[0].set_title(f"(b) median profile of {int(sp.n_stars.iloc[0])} bright stars", fontsize=8.5, loc="left")
    axs[1].set_xlabel("radius (px)", fontsize=8)
    axs[1].set_ylabel("enclosed flux / raw flux", fontsize=8)
    axs[1].set_title("(c) enclosed flux", fontsize=8.5, loc="left")
    axs[1].axhline(1.0, color="#c3c2b7", lw=0.8)
    for ax in axs:
        ax.tick_params(labelsize=7.5)
        ax.grid(color="#e6e5e0", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axs[0].legend(fontsize=7, frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(A / "fig_star_profiles_v2.png", dpi=300)
    plt.close(fig)
    json.dump(info, open(A / "assets.json", "w"), indent=1, default=float)
    print("assets written to", A)


if __name__ == "__main__":
    main()
