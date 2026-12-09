"""Three single-column figures added after the review (all from saved results, nothing re-run):

fig_thresholds.png    per test frame, the detection threshold in sigma_n units under the two threshold rules, for
                      the raw frame and after each background method (main: one equal-false-alarm threshold for all
                      frames; tutorial: k x the frame's global sigma-clipped std, k set by the same false-alarm budget)
fig_per_frame.png     per test frame, the gain over raw: (a) depth dm (E1, main threshold) for all six methods,
                      (b) separation ds50 (E3) for the three deblurring methods
fig_bg_families.png   background error by gradient family in the three accuracy tests: A simulated skies (repro A),
                      B gradients injected into our phone frames (repro B), P gradients injected into public phone
                      images (out/public_bg)

usage: uv run python analysis/paper_figs2.py  -> E:/253_project/final_report_icassp/figures/, paper_figs2.json
"""
import json
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report as R
from syseval.config import OUT, SPLITS

DST = Path(r"E:\253_project\final_report_icassp\figures")
REPRO = Path(r"E:\ece253\repro\out")
GRAY, BLUE, ORANGE, GREEN = "#5f5e5a", "#2a78d6", "#eb6834", "#1baf7a"
plt.rcParams.update({"font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5,
                     "ytick.labelsize": 6.5, "legend.fontsize": 6.2, "axes.spines.top": False,
                     "axes.spines.right": False})
info = {}


def thresholds():
    run = R.Run("test", SPLITS["test"])
    run.suffix = "_a"
    raw = "none+none"
    cfgs = {"none+none": ("Raw", GRAY, "o"), "poly2+none": ("poly2", BLUE, "s"),
            "gx+none": ("GraXpert BGE", ORANGE, "D"), "pr+none": ("P+R", GREEN, "^")}
    tut = pd.read_csv(OUT / "runs" / "test" / "tutorial_threshold.csv").set_index("cfg")
    main = {c: R.eq_threshold(run, c, raw) for c in cfgs}
    g2n = {c: np.array([float(run.cat(f, c, "base").g2n.iloc[0]) for f in run.frames]) for c in cfgs}
    t_tut = {c: float(tut.loc[c, "k"]) * g2n[c] for c in cfgs}
    order = np.argsort(t_tut[raw])
    x = np.arange(len(order))
    fig, ax = plt.subplots(figsize=(3.35, 2.05))
    for c, (lab, col, mk) in cfgs.items():
        ax.plot(x, t_tut[c][order], marker=mk, ms=3.6, lw=0.9, color=col, label=f"{lab}, tutorial",
                ls="--" if c == raw else "-", alpha=0.95)
    for c in (raw, "pr+none"):
        lab, col, _ = cfgs[c]
        ax.axhline(main[c], color=col, lw=1.3, ls=":", zorder=0, label=f"{lab}, main ({main[c]:.1f}$\\sigma_n$)")
    ax.set_xticks(x)
    ax.set_xticklabels([run.frames[i][4:] for i in order], rotation=60)
    ax.set_xlabel("test frame (sorted by the raw tutorial threshold)")
    ax.set_ylabel(r"detection threshold ($\sigma_n$)")
    ax.grid(axis="y", color="#e6e5e0", lw=0.6)
    ax.legend(loc="upper left", frameon=False, ncol=2, columnspacing=0.8, handlelength=1.8)
    ax.set_ylim(5.5, 16.8)
    fig.tight_layout(pad=0.3)
    fig.savefig(DST / "fig_thresholds.png", dpi=300)
    plt.close(fig)
    info["thresholds"] = {cfgs[c][0]: dict(main=main[c], tut_min=float(t_tut[c].min()), tut_max=float(t_tut[c].max()),
                                           k=float(tut.loc[c, "k"]), g2n_median=float(np.median(g2n[c])))
                          for c in cfgs}


def per_frame():
    a = pd.read_csv(OUT / "runs" / "test" / "per_frame.csv")
    b = pd.read_csv(OUT / "runs" / "dblr_test" / "per_frame.csv")
    rows = [("poly2", a, "poly2+none", BLUE), ("GraXpert BGE", a, "gx+none", ORANGE), ("P+R", a, "pr+none", GREEN),
            ("Wiener", b, "none+wglob", BLUE), ("GraXpert", b, "none+gxdec", ORANGE), ("gxflux", b, "none+gxflux@2", GREEN)]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(3.35, 2.0), gridspec_kw=dict(width_ratios=[2, 1.05]))
    rng = np.random.default_rng(0)
    info["per_frame"] = {}
    for k, (lab, df, c, col) in enumerate(rows):
        v = df[df.cfg == c].dmag.values
        ax1.scatter(k + rng.uniform(-0.17, 0.17, len(v)), v, s=7, color=col, alpha=0.75, lw=0)
        ax1.plot([k - 0.28, k + 0.28], [np.median(v)] * 2, color="k", lw=1.1)
        info["per_frame"][lab] = dict(dmag_median=float(np.median(v)), better=int((v > 0).sum()), worse=int((v < 0).sum()))
        if k >= 3:
            w = df[df.cfg == c].ds50.values
            j = k - 3
            ax2.scatter(j + rng.uniform(-0.17, 0.17, len(w)), w, s=7, color=col, alpha=0.75, lw=0)
            ax2.plot([j - 0.28, j + 0.28], [np.median(w)] * 2, color="k", lw=1.1)
            info["per_frame"][lab].update(ds50_median=float(np.median(w)), ds50_better=int((w > 0).sum()))
    for ax in (ax1, ax2):
        ax.axhline(0, color=GRAY, lw=0.7)
        ax.grid(axis="y", color="#e6e5e0", lw=0.6)
    ax1.axvline(2.5, color="#c4c4be", lw=0.7)
    ax1.set_xticks(range(6))
    ax1.set_xticklabels([r[0] for r in rows], rotation=40, ha="right")
    ax1.text(1, ax1.get_ylim()[1], "background", ha="center", va="bottom", fontsize=6.5)
    ax1.text(4, ax1.get_ylim()[1], "blur", ha="center", va="bottom", fontsize=6.5)
    ax1.set_ylabel(r"$\Delta m$ per frame (mag)")
    ax1.set_title(r"(a) E1: $\Delta m$", pad=9)
    ax2.set_xticks(range(3))
    ax2.set_xticklabels([r[0] for r in rows[3:]], rotation=40, ha="right")
    ax2.set_ylabel(r"$\Delta s_{50}$ per frame (px)")
    ax2.set_title(r"(b) E3: $\Delta s_{50}$", pad=9)
    fig.tight_layout(pad=0.3, w_pad=0.6)
    fig.savefig(DST / "fig_per_frame.png", dpi=300)
    plt.close(fig)


def families():
    A = pd.read_csv(REPRO / "A_cases.csv").rename(columns={"bg_err_rel": "err"})
    B = pd.read_csv(REPRO / "B_cases.csv")
    Pb = pd.read_csv(OUT / "public_bg" / "cases.csv")
    fams = ["linear", "bowl", "horizon", "dome", "grf"]
    flab = ["linear", "bowl", "horizon", "dome", "random"]
    meths = [("poly2", "poly2", BLUE), ("graxpert", "GraXpert BGE", ORANGE), ("poly2_tps", "P+R", GREEN)]
    tests = [("A: simulated", A), ("B: our phone", B), ("P: public phones", Pb)]
    fig, axes = plt.subplots(1, 3, figsize=(3.35, 1.95), sharey=True)
    info["families"] = {}
    for ax, (title, df) in zip(axes, tests):
        med = df[df.method.isin([m for m, _, _ in meths])].groupby(["family", "method"]).err.median()
        info["families"][title] = {f"{f}/{m}": float(med[f, m]) for f in fams for m, _, _ in meths}
        x = np.arange(len(fams))
        for j, (m, lab, col) in enumerate(meths):
            ax.bar(x + (j - 1) * 0.27, [med[f, m] for f in fams], width=0.27, color=col, label=lab)
        ax.set_yscale("log")
        ax.set_xticks(x)
        ax.set_xticklabels(flab, rotation=55, ha="right", fontsize=5.8, rotation_mode="anchor")
        ax.set_title(title, fontsize=6.6)
        ax.grid(axis="y", color="#e6e5e0", lw=0.6, which="major")
        ax.set_axisbelow(True)
    axes[0].set_ylabel("background error (%)")
    axes[0].set_ylim(0.2, 120)
    axes[0].set_yticks([0.3, 1, 3, 10, 30, 100])
    axes[0].set_yticklabels(["0.3", "1", "3", "10", "30", "100"])
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, frameon=False, handlelength=1.0, columnspacing=1.0)
    fig.tight_layout(pad=0.3, w_pad=0.3, rect=(0, 0, 1, 0.9))
    fig.savefig(DST / "fig_bg_families.png", dpi=300)
    plt.close(fig)


def star_profiles():
    """Fig. 10 (b, c) as two separate panels, so the paper sets their (b)/(c) labels in its own font like (a).
    Data: out/assets/deblur/star_profiles.csv, star_enclosed_flux.csv (analysis/export_assets.py)."""
    sp = pd.read_csv(OUT / "assets" / "deblur" / "star_profiles.csv")
    se = pd.read_csv(OUT / "assets" / "deblur" / "star_enclosed_flux.csv")
    col = {"Raw": GRAY, "Wiener": BLUE, "GraXpert deconv.": ORANGE, "gxflux": GREEN}
    lab = {"Raw": "Raw", "Wiener": "Wiener", "GraXpert deconv.": "GraXpert", "gxflux": "gxflux"}
    for name, df, ycol, ylab in (("fig_profile_b.png", sp, "profile", "brightness"),
                                 ("fig_profile_c.png", se, "enclosed_flux", "enclosed flux")):
        fig, ax = plt.subplots(figsize=(2.75, 1.22 if ycol == "profile" else 1.34))
        for m in col:
            d = df[df.method == m]
            kw = dict(color=col[m], lw=1.4, ls="--" if m == "Raw" else "-", label=lab[m])
            if ycol == "profile":
                kw.update(marker="o", ms=2.4)
            ax.plot(d.radius_px, d[ycol], **kw)
        if ycol == "enclosed_flux":
            ax.axhline(1.0, color="#c3c2b7", lw=0.8, zorder=0)
            ax.set_ylim(0, 1.1)
            ax.legend(loc="lower right", frameon=False, ncol=2, columnspacing=0.9, handlelength=1.6)
        ax.set_xlim(0, 12.3)
        if ycol == "enclosed_flux":
            ax.set_xlabel("radius (px)", labelpad=1)
        ax.set_ylabel(ylab)
        ax.grid(color="#e6e5e0", lw=0.6)
        fig.tight_layout(pad=0.25)
        fig.savefig(DST / name, dpi=300)
        plt.close(fig)
    info["star_profiles"] = dict(n_stars=int(sp.n_stars.iloc[0]),
                                 enclosed_at_12px={m: float(se[(se.method == m)].enclosed_flux.iloc[-1]) for m in col})


def alignment():
    """Phone and Canon alignment. (a) Test frame 4120, the 220 px window with the most matched stars near the centre of the Canon footprint: the phone
    crop and the Canon frame warped onto the phone grid, with the matched stars circled at the same pixels on both.
    (b) Per pair, the RMS residual on stars left out of the fit, for the 29 frames we use (dataset manifest).
    Data: the paired dataset (input.tiff, target.tiff, alignment.json, manifest.csv)."""
    import tifffile
    from syseval.config import DATA
    pair = next(DATA.glob("IMG_4120__*"))
    a = json.load(open(pair / "alignment.json", encoding="utf-8"))
    ox, oy = a["crop_xywh_on_phone_grid"][:2]
    vx, vy, vw, vh = a["all_valid_rect_xywh_on_phone_grid"]
    # rule fixed beforehand: the 220 px window with the most matched stars whose centre lies within 500 px of the
    # centre of the Canon footprint (sharpest Canon optics), inside the fully valid rectangle
    cx, cy, cw, ch = a["crop_xywh_on_phone_grid"]
    fx, fy = cx + cw / 2, cy + ch / 2
    W = 220
    ms = pd.read_csv(pair / "matched_stars.csv")
    best = None
    for x0 in range(vx, vx + vw - W + 1, 10):
        for y0 in range(vy, vy + vh - W + 1, 10):
            if np.hypot(x0 + W / 2 - fx, y0 + W / 2 - fy) > 500:
                continue
            n = int(((ms.phone_x >= x0) & (ms.phone_x < x0 + W) & (ms.phone_y >= y0) & (ms.phone_y < y0 + W)).sum())
            if best is None or n > best[0]:
                best = (n, x0, y0)
    _, x0, y0 = best
    sl = (slice(y0 - oy, y0 - oy + W), slice(x0 - ox, x0 - ox + W))
    P = tifffile.imread(pair / "input.tiff")[sl].mean(-1)
    C = tifffile.imread(pair / "target.tiff")[sl].mean(-1)          # denoised Canon, for display only

    def stretch(L, lo_p):
        lo, hi = np.percentile(L, [lo_p, 99.9])
        return np.clip(np.arcsinh(10 * np.clip((L - lo) / (hi - lo), 0, None)) / np.arcsinh(10), 0, 1)

    inw = (ms.phone_x >= x0) & (ms.phone_x < x0 + W) & (ms.phone_y >= y0) & (ms.phone_y < y0 + W)
    sx, sy = ms.phone_x[inw].values - x0, ms.phone_y[inw].values - y0
    m = pd.read_csv(DATA / "manifest.csv")
    m["fid"] = m.pair_id.str[:8]
    split_of = {f: k for k in ("dev", "val", "test") for f in SPLITS[k]}
    m = m[m.fid.isin(split_of)].sort_values("fid")
    colors = {"dev": "#9b9a94", "val": "#c98500", "test": "#2a78d6"}
    fig = plt.figure(figsize=(3.35, 1.5))
    axp = fig.add_axes([0.005, 0.10, 0.285, 0.74])
    axc = fig.add_axes([0.300, 0.10, 0.285, 0.74])
    ax2 = fig.add_axes([0.715, 0.17, 0.28, 0.62])
    for ax, img, title in ((axp, stretch(P, 50), "phone"), (axc, stretch(C, 50), "Canon on phone grid")):
        ax.imshow(img, cmap="gray", interpolation="nearest")
        ax.scatter(sx, sy, s=60, facecolors="none", edgecolors="#f5b700", linewidths=0.8)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, fontsize=6.5, pad=2)
    x = np.arange(len(m))
    for k, col in colors.items():
        sel = (m.fid.map(split_of) == k).values
        ax2.bar(x[sel], m.pair_holdout_rms_px.values[sel], width=0.75, color=col, label=k)
    ax2.axhline(float(m.pair_holdout_rms_px.median()), color="k", lw=0.9, ls="--")
    ax2.set_xticks([])
    ax2.set_xlabel("frames", labelpad=2)
    ax2.set_ylabel("residual (px)", labelpad=1)
    ax2.set_ylim(0, 2.0)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.45, 1.33), ncol=3, frameon=False, handlelength=0.9,
               columnspacing=0.6, handletextpad=0.3, fontsize=5.8)
    ax2.grid(axis="y", color="#e6e5e0", lw=0.6)
    fig.savefig(DST / "fig_align.png", dpi=300)
    plt.close(fig)
    info["alignment"] = dict(window_xy_on_phone_grid=[int(x0), int(y0)], window_px=W, matched_in_window=int(inw.sum()),
                             n_frames=int(len(m)),
                             holdout_median=float(m.pair_holdout_rms_px.median()),
                             holdout_range=[float(m.pair_holdout_rms_px.min()), float(m.pair_holdout_rms_px.max())],
                             stars_median=float(m.stars_matched.median()),
                             stars_range=[int(m.stars_matched.min()), int(m.stars_matched.max())],
                             dt_abs_median=float(m.capture_dt_seconds_canon_minus_phone.abs().median()),
                             dt_abs_max=float(m.capture_dt_seconds_canon_minus_phone.abs().max()),
                             pair_4120=dict(stars=a["stars_matched"], holdout_rms=a["pair_holdout_rms_px"],
                                            dt=a["capture_dt_seconds_canon_minus_phone"], scale=a["canon_to_phone_scale"]))


if __name__ == "__main__":
    thresholds()
    per_frame()
    families()
    star_profiles()
    alignment()
    json.dump(info, open(DST / "paper_figs2.json", "w"), indent=1)
    print(json.dumps(info, indent=1))
