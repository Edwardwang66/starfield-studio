"""Residual noise CNN per the proposal (Sec. 3.3): 5 conv layers, 3x3 kernels, 32 hidden channels,
masked L2 loss (eq. 3). Linear luminance on the iPhone grid; each frame is normalised by its own
sky level and sky-noise sigma (phone data only), so inference needs no Canon information.

Split (time blocks, same as the midterm deck): train IMG_4094-4114, validation IMG_4115/4117,
held-out test IMG_4119+ (never used here except for writing predictions after selection).

  python train_noise_cnn.py --target target_lum --seed 0
"""
import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import tifffile
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
VAL = ['IMG_4115', 'IMG_4117']


SPLIT = {'mode': 'midterm'}


def split_of(pid):
    if SPLIT['mode'] == 'paper':  # final paper: dev 4094-4108, val 4109-4117, test 4119-4144
        n = int(pid[4:8])
        return 'train' if n <= 4108 else ('val' if n <= 4117 else 'test')
    n = int(pid[4:8])
    if n >= 4119:
        return 'test'
    return 'val' if pid[:8] in VAL else 'train'


def sky_sigma(img, mask):
    """Robust fine-scale noise sigma on star-free pixels (12-px detrend, as in the deck)."""
    d = img - cv2.blur(img, (25, 25))
    v = d[mask]
    v = v[np.abs(v - np.median(v)) < 5 * 1.4826 * np.median(np.abs(v - np.median(v)))]
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def load(pid, target):
    d = ROOT / 'pairs' / pid
    x = tifffile.imread(d / 'input_lum.tiff').astype(np.float32)
    y = tifffile.imread(d / f'{target}.tiff').astype(np.float32)
    sky = tifffile.imread(d / 'sky_phone.tiff').astype(np.float32)
    m = cv2.imread(str(d / 'mask.png'), 0) > 0
    m0 = float(np.median(sky[m]))
    s0 = sky_sigma(x, m)
    return (x - m0) / s0, (y - m0) / s0, m.astype(np.float32), {'m0': m0, 's0': s0}


class DnCNN5(nn.Module):
    """5 conv layers, 3x3, 32 channels, residual. With vst=True the same network runs on the
    variance-stabilised image u = asinh(y / 3) (y in sky-sigma units) and the output is mapped back
    with 3 sinh(.), like the Anscombe transform used for photon-limited denoising."""
    def __init__(self, ch=32, vst=False):
        super().__init__()
        self.vst = vst
        L = [nn.Conv2d(1, ch, 3, padding=1), nn.ReLU(True)]
        for _ in range(3):
            L += [nn.Conv2d(ch, ch, 3, padding=1), nn.ReLU(True)]
        L += [nn.Conv2d(ch, 1, 3, padding=1)]
        self.body = nn.Sequential(*L)

    def forward(self, x):
        if self.vst:
            u = torch.asinh(x / 3.0)
            return 3.0 * torch.sinh(u - self.body(u))
        return x - self.body(x)  # residual learning: predict the noise, subtract it


LOSS = {'space': 'linear'}


def masked_mse(p, y, m):
    """Masked L2 (eq. 3). With --loss asinh the same L2 is taken on asinh(v / 3) (v in sky-sigma units):
    linear within a few sigma of the sky, logarithmic on bright stars, so the brightest pixels (where
    ProRAW is non-linear) cannot dominate the loss."""
    if LOSS['space'] == 'asinh':
        p, y = torch.asinh(p / 3.0), torch.asinh(y / 3.0)
    return ((p - y) ** 2 * m).sum() / m.sum().clamp_min(1)


def patches(data, n, P, rng):
    xs, ys, ms = [], [], []
    w = np.array([d[2].sum() for d in data]); w = w / w.sum()
    while len(xs) < n:
        k = rng.choice(len(data), p=w)
        x, y, m, _ = data[k]
        i, j = rng.integers(0, x.shape[0] - P), rng.integers(0, x.shape[1] - P)
        mm = m[i:i + P, j:j + P]
        if mm.mean() < 0.95:
            continue
        r, f = rng.integers(4), rng.random() < 0.5
        a = [np.rot90(t[i:i + P, j:j + P], r) for t in (x, y, m)]
        if f:
            a = [t[:, ::-1] for t in a]
        xs.append(a[0]); ys.append(a[1]); ms.append(a[2])
    to = lambda L: torch.from_numpy(np.ascontiguousarray(np.stack(L)[:, None]))
    return to(xs), to(ys), to(ms)


@torch.no_grad()
def full_image(model, x, dev):
    t = torch.from_numpy(x)[None, None].to(dev)
    return model(t)[0, 0].float().cpu().numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', default='target_lum')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--epochs', type=int, default=40)
    ap.add_argument('--steps', type=int, default=150)
    ap.add_argument('--batch', type=int, default=32)
    ap.add_argument('--patch', type=int, default=96)
    ap.add_argument('--loss', default='linear', choices=['linear', 'asinh'])
    ap.add_argument('--name', default=None)
    ap.add_argument('--vst', action='store_true')
    ap.add_argument('--split', default='midterm', choices=['midterm', 'paper'])
    a = ap.parse_args()
    SPLIT['mode'] = a.split
    LOSS['space'] = a.loss
    torch.manual_seed(a.seed); rng = np.random.default_rng(a.seed)
    dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    pids = sorted(p.name for p in (ROOT / 'pairs').iterdir() if (p / 'info.json').exists())
    tr = [load(p, a.target) for p in pids if split_of(p) == 'train']
    # validation always against the unbiased target (MSE vs a noisy unbiased target ranks models
    # the same as MSE vs the clean signal, up to a constant)
    va = [load(p, 'target_lum') for p in pids if split_of(p) == 'val']
    model = DnCNN5(vst=a.vst).to(dev)
    opt = torch.optim.Adam(model.parameters(), 1e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs * a.steps)
    out = ROOT / 'runs' / (a.name or f'{a.target}_s{a.seed}')
    out.mkdir(parents=True, exist_ok=True)
    log, best = [], (float('inf'), -1)
    v_id = np.mean([masked_mse(torch.tensor(x), torch.tensor(y), torch.tensor(m)).item() for x, y, m, _ in va])
    for ep in range(1, a.epochs + 1):
        t0, run = time.time(), 0.0
        model.train()
        for _ in range(a.steps):
            x, y, m = (t.to(dev) for t in patches(tr, a.batch, a.patch, rng))
            loss = masked_mse(model(x), y, m)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            run += loss.item()
        model.eval()
        v = np.mean([masked_mse(torch.tensor(full_image(model, x, dev)), torch.tensor(y), torch.tensor(m)).item()
                     for x, y, m, _ in va])
        log.append({'epoch': ep, 'train_mse': run / a.steps, 'val_mse': float(v)})
        if v < best[0]:
            best = (float(v), ep)
            torch.save(model.state_dict(), out / 'best.pt')
        print(f'ep {ep:3d} train {run / a.steps:.4f} val {v:.4f} (identity {v_id:.4f}) {time.time() - t0:.1f}s', flush=True)
    # predictions with the validation-selected checkpoint, for every pair (incl. held-out)
    model.load_state_dict(torch.load(out / 'best.pt', map_location=dev)); model.eval()
    pred = out / 'pred'; pred.mkdir(exist_ok=True)
    for p in pids:
        x, y, m, nrm = load(p, 'target_lum')
        z = full_image(model, x, dev) * nrm['s0'] + nrm['m0']
        tifffile.imwrite(pred / f'{p}.tiff', z.astype(np.float32), compression='zlib')
    (out / 'log.json').write_text(json.dumps({'args': vars(a), 'best_val_mse': best[0], 'best_epoch': best[1],
                                              'val_identity_mse': float(v_id), 'log': log}, indent=2))
    print(f'best val {best[0]:.4f} at epoch {best[1]} (identity {v_id:.4f})')


if __name__ == '__main__':
    main()
