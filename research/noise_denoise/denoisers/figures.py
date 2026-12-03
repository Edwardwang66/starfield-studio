"""Paper figures for the noise section (self-explanatory: labels, better-direction, legends)."""
import json
import sys
from pathlib import Path

import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.ticker
import matplotlib.pyplot as plt
import numpy as np
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as P
import starlet as ST

OUT = Path('figs'); OUT.mkdir(parents=True, exist_ok=True)
NAVY, GREY, BLUE, GOLD, TEAL, PURPLE, RED = '#192E39', '#8A949B', '#4C78A8', '#D9A521', '#12695A', '#5B5EA6', '#C2553D'
plt.rcParams.update({'font.family': 'Arial', 'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': '#E6E4DE', 'grid.linewidth': 0.7, 'axes.edgecolor': '#7A8790'})
METHODS = [('raw', 'Raw', GREY, ['raw']), ('conv', 'Starlet, white noise (conv.)', BLUE, ['starletw_k5']),
           ('ai', 'Residual CNN (AI, 3 seeds)', GOLD, ['cnn_s0', 'cnn_s1', 'cnn_s2']),
           ('mod', 'Starlet, per-scale noise (ours)', TEAL, ['starlet_k4']),
           ('flux', 'CNN + flux restore (suppl.)', PURPLE, ['cnnflux_s0_sig2', 'cnnflux_s1_sig2', 'cnnflux_s2_sig2'])]
PIDS = P.frames('test')
S = {n: json.loads((P.RES / f'score_{n}_test.json').read_text()) for _, _, _, ns in METHODS for n in ns}


def noise_by_scale():
    """Measured starlet noise per scale divided by the white-noise prediction from scale 1."""
    ratios = []
    for pid in PIDS:
        z = np.load(P.CACHE / f'{pid}.npz')
        Y = tifffile.imread(P.PKG / pid / 'input.tiff').mean(2).astype(np.float32); m = z['mask']
        bkg, star, _ = P.background(Y, m)
        w, _ = ST.starlet((Y - bkg).astype(np.float64), 5)
        free = (m & ~star)
        sig = [1.4826 * np.median(np.abs(wj[free][::7] - np.median(wj[free][::7]))) for wj in w]
        pred = [sig[0] / ST.NOISE_RATIO[0] * ST.NOISE_RATIO[j] for j in range(5)]
        ratios.append([s / p for s, p in zip(sig, pred)])
    r = np.array(ratios)[:, :4]
    fig, ax = plt.subplots(figsize=(3.3, 2.3), dpi=300)
    scales = np.arange(1, 5); widths = [1, 2, 4, 8]
    ax.bar(scales, r.mean(0), color=TEAL, width=0.6)
    ax.errorbar(scales, r.mean(0), yerr=[r.mean(0) - r.min(0), r.max(0) - r.mean(0)], fmt='none', ecolor=NAVY, capsize=2, lw=0.8)
    ax.axhline(1, color=NAVY, ls='--', lw=0.9)
    ax.text(1.45, 2.3, 'dashed: white noise (scale 1 by construction)', ha='left', fontsize=6.3, color=NAVY)
    for x, v in zip(scales, r.mean(0)):
        ax.text(x + 0.33, v, f'{v:.1f}×', ha='left', va='center', fontsize=7, color=NAVY)
    ax.set_xlim(0.4, 4.9)
    ax.set_xticks(scales); ax.set_xticklabels([f'{j}\n(~{w} px)' for j, w in zip(scales, widths)])
    ax.set_xlabel('starlet scale (structure size)'); ax.set_ylabel('measured noise ÷\nwhite-noise prediction')
    ax.set_title('Noise far above white at star scale', fontsize=9, color=NAVY, fontweight='bold')
    fig.tight_layout(); fig.savefig(OUT / 'noise_by_scale.png'); plt.close(fig)
    return r.mean(0).tolist()


def recovery_and_frames():
    fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.5), dpi=300, gridspec_kw={'width_ratios': [1.15, 1]})
    ax = axs[0]
    for key, lab, col, ns in METHODS:
        fr = np.mean([S[n]['e1_frac'] for n in ns], axis=0)
        ax.plot(P.SNR_LEVELS, 100 * fr, 'o-', color=col, lw=1.6, ms=3.5, label=lab, ls='--' if key == 'flux' else '-')
    ax.axhline(50, color=NAVY, lw=0.7, ls=':')
    ax.set_xscale('log')
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticks(P.SNR_LEVELS); ax.set_xticklabels([f'{s:g}' for s in P.SNR_LEVELS])
    ax.set_xlabel('injected star SNR'); ax.set_ylabel('injected stars found (%)')
    ax.set_title('E1 recovery at equal false alarms (left = deeper)', fontsize=8.5, color=NAVY, fontweight='bold')
    ax.legend(frameon=False, fontsize=6.3, loc='upper left')
    ax = axs[1]
    rng = np.random.default_rng(0)
    for i, (key, lab, col, ns) in enumerate(METHODS[1:]):
        per = np.array([np.mean([S[n]['per_frame'][p]['dm'] for n in ns]) for p in PIDS])
        ax.scatter(i + rng.uniform(-0.15, 0.15, len(per)), per, s=9, color=col, alpha=0.7, lw=0)
        ax.plot([i - 0.3, i + 0.3], [np.median(per)] * 2, color=col, lw=2.5)
    ax.axhline(0, color=NAVY, lw=0.8)
    ax.set_xticks(range(4)); ax.set_xticklabels(['conv.', 'AI', 'ours', 'CNN+flux'], fontsize=7.5)
    ax.set_ylabel('depth gain Δm per frame (mag)')
    ax.set_title('Gain over raw on each test frame (higher = better)', fontsize=8.5, color=NAVY, fontweight='bold')
    fig.tight_layout(); fig.savefig(OUT / 'recovery_and_frames.png'); plt.close(fig)


def mechanism():
    mech = json.loads((P.RES / 'mechanism_test.json').read_text())
    keys = [('starletw_k5', 'conv.', BLUE), ('cnn_s0', 'AI', GOLD), ('starlet_k4', 'ours', TEAL), ('cnnflux_s0_sig2', 'CNN+flux', PURPLE)]
    fig, ax = plt.subplots(figsize=(3.3, 2.4), dpi=300)
    x = np.arange(len(keys)); w = 0.36
    t = [mech[k]['tau_over_raw'] for k, _, _ in keys]; s = [mech[k]['star_score_ratio']['4.5'] for k, _, _ in keys]
    ax.bar(x - w / 2, t, w, color='#B9C2C8', label='threshold at equal false alarms')
    ax.bar(x + w / 2, s, w, color=[c for _, _, c in keys], label='score of an SNR 4.5 star')
    for i in range(len(keys)):
        ax.text(x[i] - w / 2, t[i] + 0.03, f'{t[i]:.2f}', ha='center', fontsize=6.5); ax.text(x[i] + w / 2, s[i] + 0.03, f'{s[i]:.2f}', ha='center', fontsize=6.5)
    ax.axhline(1, color=NAVY, ls='--', lw=0.8); ax.text(-0.45, 1.03, 'raw = 1', fontsize=6.5, ha='left', color=NAVY)
    ax.set_xticks(x); ax.set_xticklabels([l for _, l, _ in keys]); ax.set_ylabel('relative to raw'); ax.set_ylim(0, 1.6)
    ax.set_title('Denoising lowers the threshold more than the stars', fontsize=7.8, color=NAVY, fontweight='bold')
    ax.legend(frameon=False, fontsize=6.3, loc='upper center')
    fig.tight_layout(); fig.savefig(OUT / 'mechanism.png'); plt.close(fig)


def crops(pid='IMG_4120__463A7477'):
    """Injected faint stars (SNR 3, 4.5, 6.5) after each method; green = found, red = missed at that method's threshold."""
    z = dict(np.load(P.CACHE / f'{pid}.npz'))
    Y = tifffile.imread(P.PKG / pid / 'input.tiff').mean(2).astype(np.float32); m = z['mask']
    Yi = Y + z['inj']
    cols = [('raw', 'Raw'), ('starletw_k5', 'conv.'), ('cnn_s0', 'AI'), ('starlet_k4', 'ours')]
    e1 = z['e1']
    from scipy.spatial import cKDTree
    dvb = cKDTree(z['vbright']).query(e1[:, :2])[0]
    pick = []
    for snr in (3, 4.5, 6.5):
        idx = np.where((e1[:, 2] == snr) & (dvb > 80))[0][:2]; pick += list(idx)
    R = 14
    fig, axs = plt.subplots(len(pick), len(cols), figsize=(3.4, 0.86 * len(pick)), dpi=300)
    for c, (name, lab) in enumerate(cols):
        D = P.apply_method(P.parse_cfg(name), Yi, m, z)
        r = dict(np.load(P.RES / name / f'{pid}.npz')); tau = S[name]['tau'] if name in S else json.loads((P.RES / f'score_{name}_test.json').read_text())['tau']
        f = P.found_mask(r['det_Di'], tau, e1[:, :2])
        for rr, i in enumerate(pick):
            x, y = e1[i, :2]; xi, yi = int(round(x)), int(round(y))
            crop = Yi[yi - R:yi + R, xi - R:xi + R]
            lo, hi = np.percentile(crop, [5, 99.5])
            ax = axs[rr, c]
            ax.imshow(np.clip((D[yi - R:yi + R, xi - R:xi + R] - lo) / (hi - lo), 0, 1), cmap='gray', interpolation='nearest')
            ax.add_patch(plt.Circle((x - xi + R, y - yi + R), 4.5, fill=False, color='#3CB371' if f[i] else '#E0453A', lw=1.0))
            ax.set_xticks([]); ax.set_yticks([]); ax.grid(False)
            if rr == 0:
                ax.set_title(lab, fontsize=7.5, color=NAVY)
            if c == 0:
                ax.set_ylabel(f'SNR {e1[i, 2]:g}', fontsize=7)
    fig.suptitle('Injected faint stars: green found, red missed', fontsize=7.5, color=NAVY, y=0.995)
    fig.tight_layout(pad=0.2); fig.savefig(OUT / 'crops.png'); plt.close(fig)


if __name__ == '__main__':
    print('noise ratios by scale', [round(v, 2) for v in noise_by_scale()])
    recovery_and_frames(); mechanism(); crops()
    print('saved to', OUT)
