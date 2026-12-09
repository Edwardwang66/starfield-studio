"""Noise-section figures from the team-pipeline run (noise72, symmetric false-alarm rule)."""
import glob
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'denoisers'))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'downstream_eval'))
from syseval.config import DATA, OUT as SYS_OUT
import protocol as MP
import starlet as ST

RUN = SYS_OUT / 'runs' / 'noise72'
OUT = SYS_OUT / 'figs'; OUT.mkdir(parents=True, exist_ok=True)
NAVY, GREY, BLUE, GOLD, TEAL, PURPLE = '#192E39', '#8A949B', '#4C78A8', '#D9A521', '#12695A', '#5B5EA6'
plt.rcParams.update({'font.family': 'Arial', 'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': '#E6E4DE', 'grid.linewidth': 0.7, 'axes.edgecolor': '#7A8790'})
SEEDS = lambda p: [f'none+{p}_s{i}' for i in range(3)]
METHODS = [('raw', 'Raw', GREY, ['none+none']),
           ('conv', 'Starlet, white noise (conv.)', BLUE, ['none+starletw_k5']),
           ('ai', 'Residual CNN (AI, 3 seeds)', GOLD, SEEDS('cnn')),
           ('mod', 'Starlet, per-scale noise (ours)', TEAL, ['none+starlet_k4']),
           ('flux', 'CNN + flux restore (suppl.)', PURPLE, [f'none+cnnflux_s{i}_sig2' for i in range(3)])]
FRAMES = sorted(p.name for p in (RUN / 'frames').iterdir())
SNR = [2, 3, 4.5, 6.5, 10, 15]


def noise_by_scale():
    meta = {e['pair_id'][:8]: e for e in json.load(open(DATA / 'run_results.json', encoding='utf-8'))}
    ratios = []
    for f in FRAMES:
        Y = tifffile.imread(DATA / meta[f]['pair_id'] / 'input.tiff').mean(2).astype(np.float32)
        m = np.ones(Y.shape, bool)
        bkg, star, _ = MP.background(Y, m)
        w, _ = ST.starlet((Y - bkg).astype(np.float64), 5)
        free = ~star
        sig = [1.4826 * np.median(np.abs(wj[free][::7] - np.median(wj[free][::7]))) for wj in w]
        ratios.append([sig[j] / (sig[0] / ST.NOISE_RATIO[0] * ST.NOISE_RATIO[j]) for j in range(5)])
    r = np.array(ratios)[:, :4]
    fig, ax = plt.subplots(figsize=(3.3, 2.3), dpi=300)
    sc = np.arange(1, 5)
    ax.bar(sc, r.mean(0), color=TEAL, width=0.6)
    ax.errorbar(sc, r.mean(0), yerr=[r.mean(0) - r.min(0), r.max(0) - r.mean(0)], fmt='none', ecolor=NAVY, capsize=2, lw=0.8)
    ax.axhline(1, color=NAVY, ls='--', lw=0.9)
    ax.text(1.45, 2.3, 'dashed: white noise (scale 1 by construction)', ha='left', fontsize=6.3, color=NAVY)
    for x, v in zip(sc, r.mean(0)):
        ax.text(x + 0.33, v, f'{v:.1f}×', ha='left', va='center', fontsize=7, color=NAVY)
    ax.set_xlim(0.4, 4.9)
    ax.set_xticks(sc); ax.set_xticklabels([f'{j}\n(~{w} px)' for j, w in zip(sc, [1, 2, 4, 8])])
    ax.set_xlabel('starlet scale (structure size)'); ax.set_ylabel('measured noise ÷\nwhite-noise prediction')
    ax.set_title('Noise far above white at star scale', fontsize=9, color=NAVY, fontweight='bold')
    fig.tight_layout(); fig.savefig(OUT / 'noise_by_scale.png'); plt.close(fig)
    return r.mean(0).round(1).tolist(), r.min(0).round(1).tolist(), r.max(0).round(1).tolist()


def recovery_and_frames():
    rec = pd.read_csv(RUN / 't1_recovery_negsym.csv')
    pf = pd.read_csv(RUN / 'per_frame_negsym.csv')
    fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.5), dpi=300, gridspec_kw={'width_ratios': [1.15, 1]})
    ax = axs[0]
    for key, lab, col, cs in METHODS:
        fr = np.mean([rec[rec.cfg == c].sort_values('snr').recovery.values for c in cs], axis=0)
        ax.plot(SNR, 100 * fr, 'o-', color=col, lw=1.6, ms=3.5, label=lab, ls='--' if key == 'flux' else '-')
    ax.axhline(50, color=NAVY, lw=0.7, ls=':')
    ax.set_xscale('log'); ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticks(SNR); ax.set_xticklabels([f'{s:g}' for s in SNR])
    ax.set_xlabel('injected star SNR'); ax.set_ylabel('injected stars found (%)')
    ax.set_title('E1 recovery at equal false alarms (left = deeper)', fontsize=8.5, color=NAVY, fontweight='bold')
    ax.legend(frameon=False, fontsize=6.3, loc='lower right')
    ax = axs[1]
    rng = np.random.default_rng(0)
    for i, (key, lab, col, cs) in enumerate(METHODS[1:]):
        per = pf[pf.cfg.isin(cs)].groupby('fid').dmag.mean().values
        ax.scatter(i + rng.uniform(-0.15, 0.15, len(per)), per, s=9, color=col, alpha=0.7, lw=0)
        ax.plot([i - 0.3, i + 0.3], [np.median(per)] * 2, color=col, lw=2.5)
    ax.axhline(0, color=NAVY, lw=0.8)
    ax.set_xticks(range(4)); ax.set_xticklabels(['conv.', 'AI', 'ours', 'CNN+flux'], fontsize=7.5)
    ax.set_ylabel('depth gain Δm per frame (mag)')
    ax.set_title('Gain over raw on each test frame (higher = better)', fontsize=8.5, color=NAVY, fontweight='bold')
    fig.tight_layout(); fig.savefig(OUT / 'recovery_and_frames.png'); plt.close(fig)


def e2_flux():
    p = RUN / 'e2_negsym_main.csv'
    if not p.exists():  # older runs used a Chinese mode name
        p = RUN / 'e2_negsym_\u6b63\u5f0f\u9608\u503c.csv'
    e = pd.read_csv(p)
    bins = ['2-4', '4-6', '6-10', '10-20']
    rows = []
    for f in FRAMES:
        S = pd.read_csv(RUN / 'frames' / f / 'injections.csv'); S = S[S.kind == 'single'].reset_index(drop=True)
        fx = pd.read_csv(RUN / 'frames' / f / 'inj_flux.csv')
        for c in fx.columns:
            rows.append(pd.DataFrame(dict(cfg=c, snr=S.snr, r=fx[c] / fx['none+none'])))
    fl = pd.concat(rows)
    fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.9), dpi=300)
    ax = axs[0]
    w = 0.16
    for i, (key, lab, col, cs) in enumerate(METHODS):
        g = e[e.cfg.isin(cs) & e.bin.isin(bins)].groupby(['cfg', 'bin'])[['k', 'n']].sum()
        v = [np.mean([g.loc[(c, b)].k / g.loc[(c, b)].n for c in cs]) for b in bins]
        ax.bar(np.arange(4) + (i - 2) * w, 100 * np.array(v), w, color=col, label=lab)
    ax.set_xticks(range(4)); ax.set_xticklabels(bins)
    ax.set_xlabel('phone SNR of the Canon-confirmed star'); ax.set_ylabel('real stars found (%)')
    ax.set_title('E2 real faint stars (higher = better)', fontsize=8.5, color=NAVY, fontweight='bold')
    ax.set_ylim(0, 100)
    ax = axs[1]
    for key, lab, col, cs in METHODS[1:]:
        v = np.mean([fl[fl.cfg == c].groupby('snr').r.median().reindex(SNR).values for c in cs], axis=0)
        ax.plot(SNR, v, 'o-', color=col, lw=1.6, ms=3.5, label=lab, ls='--' if key == 'flux' else '-')
    ax.axhspan(0.95, 1.05, color='#D8EDE6', lw=0, zorder=0)
    ax.text(2.05, 1.16, 'guardrail band ±5%', ha='left', fontsize=6.3, color=TEAL)
    ax.axhline(1, color=NAVY, lw=0.8)
    ax.set_xscale('log'); ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticks(SNR); ax.set_xticklabels([f'{s:g}' for s in SNR])
    ax.set_xlabel('injected star SNR'); ax.set_ylabel('flux kept (output ÷ raw)')
    ax.text(14.5, 0.02, 'colours as in the legend', ha='right', fontsize=6.3, color=NAVY)
    ax.set_title('Flux of injected stars (1 = unchanged)', fontsize=8.5, color=NAVY, fontweight='bold')
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=5, frameon=False, fontsize=6.5)
    fig.tight_layout(rect=(0, 0.07, 1, 1)); fig.savefig(OUT / 'e2_flux.png'); plt.close(fig)


def budget_curve(slide=False):
    """Real stars found and depth gain at every false-alarm budget (roc_n.py), symmetric rule."""
    T = pd.read_csv(RUN / 'roc_negsym.csv')
    fs = 1.25 if slide else 1.0
    if slide:
        fig, axs = plt.subplots(1, 2, figsize=(9.2, 3.75), dpi=300, gridspec_kw={'width_ratios': [1.75, 1]})
    else:
        fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.9), dpi=300, gridspec_kw={'width_ratios': [1.2, 1]})
    ax = axs[0]
    cur = {}
    for key, lab, col, cs in METHODS[:4]:
        g = T[T.cfg.isin(cs)].pivot(index='budget', columns='cfg', values='found')
        cur[key] = g.mean(axis=1)
        if len(cs) > 1:
            ax.fill_between(g.index, g.min(axis=1), g.max(axis=1), color=col, alpha=0.22, lw=0)
        ax.plot(g.index, g.mean(axis=1), '-', color=col, lw=2.2 if key == 'mod' else 1.6, label=lab, zorder=3 if key == 'mod' else 2)
    ax.axvline(1, color=NAVY, lw=0.8, ls='--')
    ax.text(1.06, 588, 'budget used\nin the paper', fontsize=6.3 * fs, color=NAVY, va='top')
    raw, mod = cur['raw'], cur['mod']
    k_raw, k_mod = raw.loc[1.0], mod.loc[1.0]
    b_mod = mod.index[(mod >= k_raw).values][0]          # budget at which ours reaches raw's stars
    b_raw = raw.index[(raw >= k_mod).values][0]          # budget at which raw reaches ours' stars
    for y, x0, x1, xt, yt, ha, txt in [(k_raw, b_mod, 1.0, 1.12, k_raw - 62, 'left', f'same {k_raw:.0f} stars:\nours {b_mod:.2f}, raw 1 per MP'),
                                       (k_mod, 1.0, b_raw, 0.93, k_mod + 38, 'right', f'same {k_mod:.0f} stars:\nours 1, raw {b_raw:.0f} per MP')]:
        ax.annotate('', xy=(x1, y), xytext=(x0, y), arrowprops=dict(arrowstyle='<->', color=NAVY, lw=0.9))
        ax.text(xt, yt, txt, fontsize=6.3 * fs, color=NAVY, ha=ha, va='center', zorder=6)
    ax.plot([b_mod, 1.0], [k_raw, k_raw], 'o', color=NAVY, ms=3); ax.plot([1.0, b_raw], [k_mod, k_mod], 'o', color=NAVY, ms=3)
    ax.set_xscale('log'); ax.set_xlim(0.1, 30); ax.set_ylim(0, 600)
    ax.set_xticks([0.1, 0.3, 1, 3, 10, 30]); ax.set_xticklabels(['0.1', '0.3', '1', '3', '10', '30'])
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xlabel('false alarms allowed (per megapixel)  →  looser threshold', fontsize=9 * fs)
    ax.set_ylabel('real faint stars found (of 859)', fontsize=9 * fs)
    ax.tick_params(labelsize=8.5 * fs)
    ax.set_title('Real faint stars found at every false-alarm budget (higher = better)', fontsize=8.5 * fs, color=NAVY, fontweight='bold')
    if slide:
        # second panel: the Canon check that uses no inverted frame (purity_n.py), our four methods
        Q = pd.read_csv(RUN / 'purity_topn.csv'); Q = Q[Q.n_per_mp == 50].set_index('cfg').supported * 100
        bx = axs[1]
        names = ['Raw', 'Starlet\n(conv.)', 'CNN\n(AI)', 'Ours']
        for i, (key, lab, col, cs) in enumerate(METHODS[:4]):
            v = Q.reindex(cs)
            bx.bar(i, v.mean(), 0.62, color=col)
            if len(cs) > 1:
                bx.plot([i, i], [v.min(), v.max()], color=NAVY, lw=1.2)
            bx.text(i, v.max() + 2, f'{v.mean():.0f}%', ha='center', fontsize=9 * fs, color=NAVY, fontweight='bold')
        bx.axhline(5, color=NAVY, lw=0.9, ls='--'); bx.set_xlabel('dashed line: 5% expected by chance', fontsize=7 * fs, color=NAVY)
        bx.set_xticks(range(4)); bx.set_xticklabels(names, fontsize=8 * fs); bx.set_ylim(0, 100); bx.grid(axis='x', visible=False)
        bx.tick_params(axis='y', labelsize=8.5 * fs)
        bx.set_ylabel('detections with Canon light\nat the same spot (%)', fontsize=9 * fs)
        bx.set_title('Check without the inverted frame:\n50 strongest detections per MP', fontsize=8.5 * fs, color=NAVY, fontweight='bold')
        fig.legend(*ax.get_legend_handles_labels(), loc='lower center', ncol=4, frameon=False, fontsize=7 * fs)
        fig.tight_layout(rect=(0, 0.07, 1, 1), w_pad=2.0); (OUT / 'slides').mkdir(exist_ok=True)
        fig.savefig(OUT / 'slides' / 'budget_curve.png', facecolor='white'); plt.close(fig)
        return
    ax = axs[1]
    for key, lab, col, cs in METHODS[1:4]:
        g = T[T.cfg.isin(cs)].pivot(index='budget', columns='cfg', values='dmag')
        if len(cs) == 1:
            q = T[T.cfg == cs[0]].set_index('budget')
            ax.fill_between(q.index, q.dmag_lo, q.dmag_hi, color=col, alpha=0.18, lw=0)
        else:
            ax.fill_between(g.index, g.min(axis=1), g.max(axis=1), color=col, alpha=0.22, lw=0)
        ax.plot(g.index, g.mean(axis=1), '-', color=col, lw=2.2 if key == 'mod' else 1.6)
    ax.axhline(0, color=GREY, lw=1.6); ax.text(0.11, 0.012, 'raw', fontsize=6.5, color='#5B6770')
    ax.axvline(1, color=NAVY, lw=0.8, ls='--')
    ax.set_xscale('log'); ax.set_xlim(0.1, 30); ax.set_ylim(-0.45, 0.3)
    ax.set_xticks([0.1, 0.3, 1, 3, 10, 30]); ax.set_xticklabels(['0.1', '0.3', '1', '3', '10', '30'])
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xlabel('false alarms allowed (per megapixel)'); ax.set_ylabel('depth gain over raw (mag)')
    ax.set_title('Injected stars: depth gain (higher = deeper)', fontsize=8.5, color=NAVY, fontweight='bold')
    ax.text(29, -0.43, 'bands: 95% interval (starlets), seed range (CNN)', ha='right', fontsize=6, color=NAVY)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=4, frameon=False, fontsize=6.5)
    fig.tight_layout(rect=(0, 0.07, 1, 1)); fig.savefig(OUT / 'budget_curve.png'); plt.close(fig)


if __name__ == '__main__':
    print('noise ratios by scale (mean, min, max):', noise_by_scale())
    recovery_and_frames(); e2_flux(); budget_curve(); budget_curve(slide=True)
    print('saved to', OUT)
