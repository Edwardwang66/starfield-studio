"""Report figure: downstream curves on the 12 test frames.
(a) T1 recovered fraction vs injected SNR, background methods, main threshold (equal false alarms, sigma_n).
(b) the same with the tutorial threshold (k x global std, same false-alarm budget).
(c) T2 resolved fraction vs pair separation, deblurring methods, main threshold.
Colour = role, the same in every panel: raw = grey dashed, conventional = blue, AI = orange, modified = aqua.
Error bars: +-1 sigma binomial, N = injected stars per bin before exclusions (240 singles, 120 pairs).

usage: uv run python analysis/make_curves.py   -> out/figures/fig_curves.png
"""
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
STYLE = {"raw": dict(color="#5f5e5a", ls="--", marker="", lw=1.4),
         "conv": dict(color="#2a78d6", ls="-", marker="o", lw=1.6),
         "ai": dict(color="#eb6834", ls="-", marker="s", lw=1.6),
         "mod": dict(color="#1baf7a", ls="-", marker="^", lw=1.6)}
B = [("none+none", "raw", "Raw"), ("poly2+none", "conv", "poly2 (conventional)"),
     ("gx+none", "ai", "GraXpert BGE (AI)"), ("pr+none", "mod", "P+R (modified)")]
I = [("none+none", "raw", "Raw"), ("none+wglob", "conv", "Wiener (conventional)"),
     ("none+gxdec", "ai", "GraXpert deconv. (AI)"), ("none+gxflux@2", "mod", "gxflux (modified)")]


def curve(ax, x, y, n, role, label):
    y = np.asarray(y, float)
    err = np.sqrt(np.clip(y * (1 - y), 0, None) / n)
    st = STYLE[role]
    ax.errorbar(x, y, yerr=err, color=st["color"], ls=st["ls"], marker=st["marker"], lw=st["lw"], ms=4.5,
                mfc="white", mew=1.2, capsize=0, elinewidth=0.8, label=label)


def style(ax, title, xlabel):
    ax.set_title(title, fontsize=8.5, loc="left")
    ax.set_xlabel(xlabel, fontsize=8)
    ax.set_ylim(-0.03, 1.03)
    ax.axhline(0.5, color="#c3c2b7", lw=0.8, zorder=0)
    ax.grid(True, color="#e6e5e0", lw=0.6)
    ax.tick_params(labelsize=7.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def main():
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, axs = plt.subplots(1, 3, figsize=(7.2, 2.7), sharey=True)
    t1 = pd.read_csv(OUT / "runs" / "test" / "t1_recovery.csv")
    snr = sorted(t1.snr.unique())
    for cfg, role, lab in B:
        r = t1[t1.cfg == cfg].sort_values("snr")
        curve(axs[0], r.snr, r.recovery, 240, role, lab)
    tut = pd.read_csv(OUT / "runs" / "test" / "tutorial_threshold_B.csv").set_index("cfg")
    for cfg, role, lab in B:
        curve(axs[1], snr, [tut.loc[cfg, f"rec_{v:g}"] for v in snr], 240, role, lab)
    t2 = pd.read_csv(OUT / "runs" / "dblr_test" / "t2_resolution.csv")
    t2 = t2[t2.ratio == "all"]
    for cfg, role, lab in I:
        r = t2[t2.cfg == cfg].sort_values("sep")
        curve(axs[2], r.sep, r.resolved, 120, role, lab)
    for ax in axs[:2]:
        ax.set_xscale("log")
        ax.set_xticks(snr)
        ax.set_xticklabels([f"{v:g}" for v in snr])
        ax.minorticks_off()
    style(axs[0], "(a) Background, main threshold", "injected star SNR")
    style(axs[1], "(b) Background, tutorial threshold", "injected star SNR")
    style(axs[2], "(c) Blur, main threshold", "pair separation (px)")
    axs[0].set_ylabel("fraction found / resolved", fontsize=8)
    axs[1].legend(fontsize=6.5, frameon=False, loc="lower right")
    axs[2].legend(fontsize=6.5, frameon=False, loc="lower right")
    fig.tight_layout(w_pad=0.8)
    (OUT / "figures").mkdir(exist_ok=True)
    fig.savefig(OUT / "figures" / "fig_curves.png", dpi=300)
    print("saved", OUT / "figures" / "fig_curves.png")


if __name__ == "__main__":
    main()
