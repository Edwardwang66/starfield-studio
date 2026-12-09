"""Downstream evaluation of denoisers with the final paper's protocol (Sec. 5): E1 injected faint stars,
E2 real faint stars confirmed by Canon, E3 injected double stars; one DAOStarFinder at equal false alarms
(<= 1 per MP on the inverted frame, > 30 px from real stars); six fidelity guardrails.

Images are the luminance (mean of linear RGB) of the iPhone crops of star_pairs_v1, inside the valid mask.

  python protocol.py prepare            # per-frame injections + Canon truth (cached, deterministic)
  python protocol.py run <config> <split> [--workers 6]
  python protocol.py score <config> <split>
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import sep
import tifffile

ROOT = Path(__file__).resolve().parent
# Only the tuning reimplementation and the CNN need these two folders (not part of the reproduction commands):
# PKG: pair folders with input.tiff/target.tiff; NS: trained CNN checkpoints (runs/<name>/best.pt).
PKG = Path(os.environ.get('NOISE_PAIRS_DIR', ROOT.parents[2] / 'data' / 'star_pairs_v1' / 'pairs'))
NS = Path(os.environ.get('NOISE_STUDY_DIR', ROOT.parents[2] / 'data' / 'noise_study'))
CACHE = ROOT / 'cache'
RES = ROOT / 'results'
sys.path.insert(0, str(NS))

CLOUDY = {4100, 4106, 4125, 4126, 4137, 4138, 4141}
STRICT_OK = {4094, 4095, 4098, 4099, 4102, 4104, 4105, 4108, 4113, 4114, 4115, 4117, 4127, 4128, 4129, 4130, 4132,
             4134, 4136, 4139, 4140, 4144}  # Canon neither trailed nor soft
SNR_LEVELS = [2, 3, 4.5, 6.5, 10, 15]
SEPS = [3, 4, 5, 6, 7, 8, 10, 12]
TAU0 = 2.0
FA_PER_MP = 1.0


def frames(split):
    ids = sorted(p.name for p in PKG.iterdir() if (p / 'input.tiff').exists())
    lo, hi = {'dev': (4094, 4108), 'val': (4109, 4117), 'test': (4119, 4144)}[split]
    return [p for p in ids if lo <= int(p[4:8]) <= hi and int(p[4:8]) not in CLOUDY]


def e2_frame(pid):
    return int(pid[4:8]) in STRICT_OK


# ------------------------------------------------------------------ basic measurements
def pixel_noise(img, mask):
    d = np.diff(img, axis=1)[mask[:, 1:] & mask[:, :-1]]
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def gauss_kernel(fwhm, r=None):
    s = fwhm / 2.355
    r = r or int(np.ceil(3.5 * s))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    k = np.exp(-(xx ** 2 + yy ** 2) / (2 * s * s))
    return (k / k.sum()).astype(np.float32)


def background(img, mask):
    g = np.ascontiguousarray(img, np.float32)
    b0 = sep.Background(g, mask=~mask, bw=64, bh=64, fw=3, fh=3)
    sep.set_extract_pixstack(5_000_000)
    _, seg = sep.extract(g - b0.back(), 3.0 * b0.globalrms, mask=~mask, minarea=4, segmentation_map=True)
    star = cv2.dilate((seg > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    b = sep.Background(g, mask=(~mask) | star, bw=64, bh=64, fw=3, fh=3)
    return b.back().astype(np.float32), star, float(b.globalrms)


def matched_filter(img, bkg, mask, starmask):
    f = cv2.filter2D(img - bkg, -1, gauss_kernel(5.4), borderType=cv2.BORDER_REFLECT)
    v = f[mask & ~starmask]
    return f, float(1.4826 * np.median(np.abs(v - np.median(v))))


def stack_fwhm(img, bkg, xy, mask, r=12):
    """FWHM (geometric mean of an elliptical Gaussian fit) of the stacked, recentred stars."""
    from scipy.optimize import curve_fit
    h, w = img.shape
    acc, n = np.zeros((2 * r + 1, 2 * r + 1)), 0
    for x, y in xy:
        xi, yi = int(round(x)), int(round(y))
        if xi < r + 3 or yi < r + 3 or xi >= w - r - 3 or yi >= h - r - 3 or not mask[yi, xi]:
            continue
        st = (img - bkg)[yi - r:yi + r + 1, xi - r:xi + r + 1].astype(np.float64)
        st = st - np.median(np.concatenate([st[0], st[-1], st[:, 0], st[:, -1]]))
        if st.sum() <= 0:
            continue
        acc += st / st.sum(); n += 1
    if n < 5:
        return float('nan')
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    sel = (np.hypot(xx, yy) <= 9).ravel()

    def g(c, a, x0, y0, sx, sy, th, b):
        x, y = c
        ct, s_ = np.cos(th), np.sin(th)
        u, v = (x - x0) * ct + (y - y0) * s_, -(x - x0) * s_ + (y - y0) * ct
        return (a * np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2)) + b).ravel()[sel]
    try:
        q, _ = curve_fit(g, (xx, yy), acc.ravel()[sel], p0=[acc.max(), 0, 0, 2, 2, 0.1, 0], maxfev=20000)
        return float(2.355 * np.sqrt(abs(q[3] * q[4])))
    except Exception:
        return float('nan')


def detect(img, fwhm, sn, mask):
    """DAOStarFinder once at TAU0; returns x, y and the score in sigma_n units (threshold sweep = subset)."""
    from photutils.detection import DAOStarFinder
    t = DAOStarFinder(fwhm=fwhm, threshold=TAU0 * sn, min_separation=0)(img)
    if t is None or len(t) == 0:
        return np.zeros((0, 3), np.float32)
    x, y = np.asarray(t['x_centroid']), np.asarray(t['y_centroid'])
    s = TAU0 * 10 ** (-0.4 * np.asarray(t['daofind_mag']))
    ok = mask[np.clip(np.round(y).astype(int), 0, mask.shape[0] - 1), np.clip(np.round(x).astype(int), 0, mask.shape[1] - 1)]
    return np.column_stack([x[ok], y[ok], s[ok]]).astype(np.float32)


def apflux(img, xy, r=8.0):
    if len(xy) == 0:
        return np.zeros(0)
    return sep.sum_circle(np.ascontiguousarray(img, np.float32), xy[:, 0].astype(np.float64), xy[:, 1].astype(np.float64),
                          r, bkgann=(12.0, 18.0))[0]


# ------------------------------------------------------------------ preparation
def stamp_at(img, bkg, x, y, r=15):
    xi, yi = int(round(x)), int(round(y))
    st = (img - bkg)[yi - r - 2:yi + r + 3, xi - r - 2:xi + r + 3].astype(np.float64)
    M = np.float32([[1, 0, -(x - xi)], [0, 1, -(y - yi)]])
    st = cv2.warpAffine(st, M, st.shape[::-1], flags=cv2.INTER_CUBIC)[2:-2, 2:-2]
    st = st - np.median(np.concatenate([st[0], st[-1], st[:, 0], st[:, -1]]))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    taper = np.clip((r - np.hypot(xx, yy)) / 4.0, 0, 1)
    st = np.clip(st, 0, None) * taper
    return st / st.sum()


def place(canvas, stamp, x, y, flux):
    r = stamp.shape[0] // 2
    xi, yi = int(np.floor(x)), int(np.floor(y))
    M = np.float32([[1, 0, x - xi], [0, 1, y - yi]])
    s = cv2.warpAffine(stamp.astype(np.float32), M, stamp.shape[::-1], flags=cv2.INTER_CUBIC)
    s = np.clip(s, 0, None); s /= s.sum()
    canvas[yi - r:yi + r + 1, xi - r:xi + r + 1] += flux * s


def prepare(pid):
    out = CACHE / f'{pid}.npz'
    if out.exists():
        return pid
    d = PKG / pid
    Y = tifffile.imread(d / 'input.tiff').mean(2).astype(np.float32)
    m = cv2.imread(str(d / 'valid_mask.png'), 0) > 0
    m = cv2.erode(m.astype(np.uint8), np.ones((41, 41), np.uint8)) > 0
    sn = pixel_noise(Y, m)
    bkg, starmask, rms = background(Y, m)
    sep.set_extract_pixstack(5_000_000)
    src = sep.extract(np.ascontiguousarray(Y - bkg), 3.0 * rms, mask=~m, minarea=4)
    allxy = np.column_stack([src['x'], src['y']])
    f_mf, s_mf = matched_filter(Y, bkg, m, starmask)
    snr_src = f_mf[np.clip(src['y'].round().astype(int), 0, Y.shape[0] - 1), np.clip(src['x'].round().astype(int), 0, Y.shape[1] - 1)] / s_mf
    real = allxy[snr_src >= 5]
    # bright isolated stars (PSF stamps, guardrails); skip saturated / non-linear cores
    from scipy.spatial import cKDTree
    dnn, _ = cKDTree(allxy).query(allxy, k=2)
    core = np.array([(Y - bkg)[int(y) - 1:int(y) + 2, int(x) - 1:int(x) + 2].sum() for x, y in allxy]) / rms
    h, w = Y.shape
    inside = (allxy[:, 0] > 40) & (allxy[:, 1] > 40) & (allxy[:, 0] < w - 41) & (allxy[:, 1] < h - 41)
    bright = allxy[(snr_src >= 50) & (dnn[:, 1] > 25) & (core < 3000) & inside]
    vbright = allxy[(snr_src >= 50) & inside]
    stamps = np.array([stamp_at(Y, bkg, x, y) for x, y in bright])
    # injection plan (deterministic per frame)
    rng = np.random.default_rng(int(pid[4:8]))
    tree = cKDTree(allxy)
    placed = []

    def free_spot(minsep=32):
        for _ in range(20000):
            x, y = rng.uniform(40, w - 41), rng.uniform(40, h - 41)
            if not m[int(y), int(x)] or not m[int(y) - 20:int(y) + 21, int(x) - 20:int(x) + 21].all():
                continue
            if tree.query([x, y])[0] < 22:
                continue
            if placed and np.min(np.hypot(*(np.array(placed) - [x, y]).T)) < minsep:
                continue
            placed.append((x, y))
            return x, y
        raise RuntimeError('no free spot')
    btree = cKDTree(bright)

    def local_stamp(x, y):
        _, idx = btree.query([x, y], k=min(5, len(bright)))
        return stamps[np.atleast_1d(idx)].mean(0)

    kmf = gauss_kernel(5.4, 15)

    def flux_for(snr, st):
        return snr * s_mf / float((st * kmf).sum())
    inj = np.zeros_like(Y)
    e1 = []
    for snr in SNR_LEVELS:
        for _ in range(20):
            x, y = free_spot(); st = local_stamp(x, y); F = flux_for(snr, st); place(inj, st, x, y, F)
            e1.append((x, y, snr, F))
    pairs = []
    for s in SEPS:
        for j in range(10):
            ratio = 1.0 if j < 5 else 3.0
            x, y = free_spot(40); th = rng.uniform(0, np.pi)
            ux, uy = np.cos(th) * s / 2, np.sin(th) * s / 2
            st = local_stamp(x, y)
            F1 = flux_for(30, st); F2 = F1 / ratio
            place(inj, st, x - ux, y - uy, F1); place(inj, st, x + ux, y + uy, F2)
            pairs.append((x - ux, y - uy, x + ux, y + uy, s, ratio, F1, F2))
    ctrl = []
    for _ in range(40):
        x, y = free_spot(); st = local_stamp(x, y); F = flux_for(45, st); place(inj, st, x, y, F)
        ctrl.append((x, y, F))
    np.savez_compressed(out, inj=inj.astype(np.float32), mask=m, sn=sn, s_mf=s_mf, rms=rms, real=real, bright=bright,
                        vbright=vbright, e1=np.array(e1), pairs=np.array(pairs), ctrl=np.array(ctrl),
                        fwhm_raw=stack_fwhm(Y, bkg, bright, m))
    return pid


def canon_scores(pid):
    """DAOStarFinder on the un-denoised Canon (phone grid) and its negative; isolated-star truth later."""
    out = CACHE / f'{pid}_canon.npz'
    if out.exists():
        return pid
    d = PKG / pid
    C = tifffile.imread(d / 'target_noisy.tiff').mean(2).astype(np.float32)
    z = np.load(CACHE / f'{pid}.npz')
    m = z['mask']
    sc = pixel_noise(C, m)
    bkg, _, rms = background(C, m)
    src = sep.extract(np.ascontiguousarray(C - bkg), 5.0 * rms, mask=~m, minarea=4)
    xy = np.column_stack([src['x'], src['y']])
    fw = stack_fwhm(C, bkg, xy[np.argsort(-src['flux'])][:200], m)
    pos, neg = detect(C, fw, sc, m), detect(-C, fw, sc, m)
    np.savez_compressed(out, pos=pos, neg=neg, real=xy, fwhm=fw, sc=sc)
    return pid


# ------------------------------------------------------------------ denoisers
_MODELS = {}


def cnn_model(name):
    if name not in _MODELS:
        import torch
        from train_noise_cnn import DnCNN5
        net = DnCNN5(vst=True)
        net.load_state_dict(torch.load(NS / 'runs' / name / 'best.pt', map_location='cpu'))
        dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        _MODELS[name] = (net.to(dev).eval(), dev)
    return _MODELS[name]


def cnn_apply(img, mask, name):
    import torch
    from train_noise_cnn import sky_sigma
    net, dev = cnn_model(name)
    bkg, _, _ = background(img, mask)
    m0 = float(np.median(bkg[mask]))
    s0 = sky_sigma(img, mask)
    x = (img - m0) / s0
    with torch.no_grad():
        y = net(torch.from_numpy(np.ascontiguousarray(x, np.float32))[None, None].to(dev))[0, 0].float().cpu().numpy()
    return y * s0 + m0


def starlet_denoise(img, k=3.0, J=5):
    """Classical starlet (B3 a-trous) hard thresholding, symmetric |w| > k sigma_j, sigma_j measured per scale
    (MAD), so correlated ProRAW noise is handled scale by scale [Starck & Murtagh]."""
    import starlet as ST
    w, c = ST.starlet(img.astype(np.float64), J)
    out = c.copy()
    for j in range(J):
        v = w[j][::4, ::4]
        s = 1.4826 * np.median(np.abs(v - np.median(v)))
        kk = k + (1.0 if j == 0 else 0.0)
        out += np.where(np.abs(w[j]) > kk * s, w[j], 0.0)
    return out.astype(np.float32)


def starlet_white(img, k=3.0, J=5):
    """Textbook starlet hard thresholding: noise of scale j extrapolated from the finest scale with the B3
    white-noise ratios (Starck & Murtagh) -- the standard assumption that our correlated noise violates."""
    import starlet as ST
    w, c = ST.starlet(img.astype(np.float64), J)
    v = w[0][::4, ::4]
    s1 = 1.4826 * np.median(np.abs(v - np.median(v))) / ST.NOISE_RATIO[0]
    out = c.copy()
    for j in range(J):
        kk = k + (1.0 if j == 0 else 0.0)
        out += np.where(np.abs(w[j]) > kk * s1 * ST.NOISE_RATIO[j], w[j], 0.0)
    return out.astype(np.float32)


def flux_restore(img, D, mask, sigma, sn):
    """Put back the residual Y - D only around stars, as a smooth pedestal (flux-conserving there)."""
    R = img - D
    bkg, _, rms = background(D, mask)
    src = sep.extract(np.ascontiguousarray(D - bkg), 5.0 * sn, mask=~mask, minarea=4)
    M = np.zeros(img.shape, np.float32)
    for x, y in zip(src['x'], src['y']):
        cv2.circle(M, (int(round(x)), int(round(y))), 12, 1.0, -1)
    M = cv2.GaussianBlur(M, (0, 0), 3.0)
    return D + M * cv2.GaussianBlur(R, (0, 0), sigma)


def apply_method(cfg, img, mask, z):
    kind = cfg['kind']
    if kind == 'raw':
        return img
    if kind == 'gauss':
        return cv2.GaussianBlur(img, (0, 0), float(z['fwhm_raw']) / 2.355)
    if kind == 'starlet':
        return starlet_denoise(img, cfg.get('k', 3.0))
    if kind == 'starletw':
        return starlet_white(img, cfg.get('k', 3.0))
    if kind == 'cnn':
        return cnn_apply(img, mask, cfg['model'])
    if kind == 'cnn_flux':
        D = cnn_apply(img, mask, cfg['model'])
        return flux_restore(img, D, mask, cfg.get('sigma', 2.0), float(z['sn']))
    raise ValueError(kind)


def parse_cfg(name):
    """raw | gauss | starlet_k3 | cnn_s0 | cnnflux_s0_sig2"""
    p = name.split('_')
    if p[0] == 'raw':
        return {'kind': 'raw'}
    if p[0] == 'gauss':
        return {'kind': 'gauss'}
    if p[0] == 'starlet':
        return {'kind': 'starlet', 'k': float(p[1][1:])}
    if p[0] == 'starletw':
        return {'kind': 'starletw', 'k': float(p[1][1:])}
    if p[0] == 'cnn':
        return {'kind': 'cnn', 'model': f'paper_vst_{p[1]}'}
    if p[0] == 'cnnflux':
        return {'kind': 'cnn_flux', 'model': f'paper_vst_{p[1]}', 'sigma': float(p[2][3:])}
    raise ValueError(name)


# ------------------------------------------------------------------ per-frame run
def run_frame(args):
    name, pid = args
    out = RES / name / f'{pid}.npz'
    if out.exists():
        return pid, 0.0
    t0 = time.time()
    cfg = parse_cfg(name)
    z = np.load(CACHE / f'{pid}.npz')
    Y = tifffile.imread(PKG / pid / 'input.tiff').mean(2).astype(np.float32)
    m, sn = z['mask'], float(z['sn'])
    Yi = Y + z['inj']
    D, Di, Dn = apply_method(cfg, Y, m, z), apply_method(cfg, Yi, m, z), apply_method(cfg, -Y, m, z)
    bkg, _, _ = background(Y, m)
    fw = stack_fwhm(D, bkg, z['bright'], m)
    if not np.isfinite(fw):
        fw = float(z['fwhm_raw'])
    res = {'fwhm': fw, 'det_D': detect(D, fw, sn, m), 'det_Di': detect(Di, fw, sn, m),
           'det_negD': detect(-D, fw, sn, m), 'det_Dneg': detect(Dn, fw, sn, m)}
    # photometry for guardrails
    bright = z['bright']
    res['flux_bright'] = np.column_stack([apflux(Y, bright), apflux(D, bright)])
    e1, ctrl = z['e1'], z['ctrl']
    hi = np.vstack([e1[e1[:, 2] >= 10, :2], ctrl[:, :2]])
    res['flux_inj'] = np.column_stack([apflux(Yi, hi), apflux(Di, hi)])
    # median radial profile of bright stars (dark ring), normalised to the raw flux
    r_ = 18
    yy, xx = np.mgrid[-r_:r_ + 1, -r_:r_ + 1]
    rr = np.hypot(xx, yy)
    profs = []
    for (x, y), f in zip(bright, res['flux_bright'][:, 0]):
        xi, yi = int(round(x)), int(round(y))
        st = (D - bkg)[yi - r_:yi + r_ + 1, xi - r_:xi + r_ + 1]
        if st.shape != rr.shape or f <= 0:
            continue
        st = st - np.median(st[rr >= 16])
        profs.append([st[(rr >= a) & (rr < a + 1)].mean() / f for a in range(16)])
    res['profile'] = np.median(np.array(profs), axis=0) if profs else np.zeros(16)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, **res)
    return pid, round(time.time() - t0, 1)


# ------------------------------------------------------------------ scoring
def load_runs(name, pids):
    return {p: dict(np.load(RES / name / f'{p}.npz')) for p in pids}


def tau_for(runs, zs, key):
    """Lowest tau with pooled false detections <= 1 / MP (> 30 px from real stars)."""
    from scipy.spatial import cKDTree
    scores, area = [], 0.0
    for p, r in runs.items():
        det = r[key]
        real = zs[p]['real']
        if len(det) and len(real):
            far = cKDTree(real).query(det[:, :2])[0] > 30
            scores.append(det[far, 2])
        area += zs[p]['mask'].sum() / 1e6
    s = np.sort(np.concatenate(scores))[::-1] if scores else np.zeros(0)
    allowed = int(np.floor(FA_PER_MP * area))
    tau = float(s[allowed]) + 1e-6 if len(s) > allowed else TAU0
    return max(tau, TAU0), allowed, area


def found_mask(det, tau, pts, r=3.0):
    from scipy.spatial import cKDTree
    d = det[det[:, 2] >= tau]
    if len(d) == 0 or len(pts) == 0:
        return np.zeros(len(pts), bool)
    return cKDTree(d[:, :2]).query(pts)[0] <= r


def crossing(xs, fr, log=True):
    """x where the found fraction first crosses 0.5 (linear interpolation, in log x for SNR)."""
    xs = np.asarray(xs, float); fr = np.asarray(fr, float)
    xv = np.log(xs) if log else xs
    for i in range(1, len(xs)):
        if fr[i - 1] < 0.5 <= fr[i]:
            t = (0.5 - fr[i - 1]) / (fr[i] - fr[i - 1])
            v = xv[i - 1] + t * (xv[i] - xv[i - 1])
            return float(np.exp(v) if log else v)
    return float(xs[0]) if fr[0] >= 0.5 else float('nan')


def e1_counts(runs, zs, tau, pids):
    tot = {s: [0, 0] for s in SNR_LEVELS}
    per = {}
    for p in pids:
        e1 = zs[p]['e1']
        f = found_mask(runs[p]['det_Di'], tau, e1[:, :2])
        per[p] = {s: (int(f[e1[:, 2] == s].sum()), int((e1[:, 2] == s).sum())) for s in SNR_LEVELS}
    return per


def snr50(per, pids):
    fr = [sum(per[p][s][0] for p in pids) / max(1, sum(per[p][s][1] for p in pids)) for s in SNR_LEVELS]
    return crossing(SNR_LEVELS, fr, True), fr


def e3_counts(runs, zs, tau, pids):
    from scipy.spatial import cKDTree
    per = {}
    for p in pids:
        det = runs[p]['det_Di']
        d = det[det[:, 2] >= tau][:, :2]
        tree = cKDTree(d) if len(d) else None
        res = {s: [0, 0] for s in SEPS}
        for x1, y1, x2, y2, s, ratio, F1, F2 in zs[p]['pairs']:
            r = float(np.clip(0.4 * s, 1, 2))
            ok = False
            if tree is not None:
                i1 = tree.query_ball_point([x1, y1], r)
                i2 = tree.query_ball_point([x2, y2], r)
                ok = any(a != b for a in i1 for b in i2)
            res[int(s)][0] += int(ok); res[int(s)][1] += 1
        per[p] = res
    return per


def s50(per, pids):
    fr = [sum(per[p][s][0] for p in pids) / max(1, sum(per[p][s][1] for p in pids)) for s in SEPS]
    return crossing(SEPS, fr, False), fr


def canon_truth(pids):
    """Canon threshold at <= 1 false peak / MP on the inverted Canon; isolated truth stars with phone SNR."""
    from scipy.spatial import cKDTree
    cz = {p: dict(np.load(CACHE / f'{p}_canon.npz')) for p in pids}
    zs = {p: dict(np.load(CACHE / f'{p}.npz')) for p in pids}
    scores, area = [], 0.0
    for p in pids:
        neg, real = cz[p]['neg'], cz[p]['real']
        far = cKDTree(real).query(neg[:, :2])[0] > 30 if len(neg) else np.zeros(0, bool)
        scores.append(neg[far, 2]); area += zs[p]['mask'].sum() / 1e6
    s = np.sort(np.concatenate(scores))[::-1]
    allowed = int(np.floor(area))
    tau_c = float(s[allowed]) + 1e-6
    truth = {}
    for p in pids:
        pos = cz[p]['pos']; t = pos[pos[:, 2] >= tau_c][:, :2]
        dd, _ = cKDTree(t).query(t, k=2)
        t = t[dd[:, 1] > 10]
        Y = tifffile.imread(PKG / p / 'input.tiff').mean(2).astype(np.float32)
        m = zs[p]['mask']
        bkg, star, _ = background(Y, m)
        f, smf = matched_filter(Y, bkg, m, star)
        snr = f[np.clip(t[:, 1].round().astype(int), 0, Y.shape[0] - 1), np.clip(t[:, 0].round().astype(int), 0, Y.shape[1] - 1)] / smf
        truth[p] = (t, snr)
    return tau_c, truth


def guardrails(runs, raw, zs, tau, tau_raw, pids):
    from scipy.spatial import cKDTree
    fb = np.concatenate([r['flux_bright'] for r in (runs[p] for p in pids)])
    ok = (fb[:, 0] > 0)
    flux_bright = float(np.median(fb[ok, 1] / fb[ok, 0]))
    fi = np.concatenate([runs[p]['flux_inj'] for p in pids])
    ok = fi[:, 0] > 0
    flux_inj = float(np.median(fi[ok, 1] / fi[ok, 0]))

    def centroid_err(rr, t):
        errs = []
        for p in pids:
            det = rr[p]['det_Di']; d = det[det[:, 2] >= t][:, :2]
            pts = np.vstack([zs[p]['e1'][zs[p]['e1'][:, 2] == 15, :2], zs[p]['ctrl'][:, :2]])
            if len(d):
                dist = cKDTree(d).query(pts)[0]
                errs += list(dist[dist <= 3])
        return float(np.median(errs)) if errs else float('nan')

    def split_frac(rr, t):
        n = k = 0
        for p in pids:
            det = rr[p]['det_Di']; d = det[det[:, 2] >= t][:, :2]
            tree = cKDTree(d) if len(d) else None
            for x, y, F in zs[p]['ctrl']:
                n += 1
                if tree is not None and len(tree.query_ball_point([x, y], 4.0)) >= 2:
                    k += 1
        return k / max(n, 1)

    def fragments(rr, t):
        cnt = nst = 0
        for p in pids:
            det = rr[p]['det_D']; d = det[det[:, 2] >= t][:, :2]
            vb = zs[p]['vbright']
            if len(d) == 0 or len(vb) == 0:
                continue
            tree = cKDTree(d)
            for x, y in vb:
                idx = tree.query_ball_point([x, y], 20.0)
                cnt += sum(1 for i in idx if np.hypot(*(d[i] - [x, y])) > 5); nst += 1
        return cnt / max(nst, 1)
    prof = np.median(np.array([runs[p]['profile'] for p in pids]), axis=0)
    ring = float(prof[3:].min() / prof.max()) if prof.max() > 0 else 0.0
    ce = centroid_err(runs, tau) - centroid_err(raw, tau_raw)
    sp = (split_frac(runs, tau) - split_frac(raw, tau_raw)) * 100
    fr_raw = fragments(raw, tau_raw)
    frag = fragments(runs, tau) / fr_raw if fr_raw > 0 else 1.0
    checks = {'flux_bright': flux_bright, 'flux_injected': flux_inj, 'centroid_growth_px': ce, 'ring_depth': ring,
              'false_split_points': sp, 'fragments_x_raw': frag}
    fails = []
    if not 0.95 <= flux_bright <= 1.05: fails.append('flux')
    if abs(flux_inj - 1) > 0.05: fails.append('inj-flux')
    if ce > 0.5: fails.append('centroid')
    if ring < -0.05: fails.append('ring')
    if sp > 2: fails.append('splits')
    if frag > 1.5: fails.append('fragments')
    return checks, fails


def score(name, split, fa_key='det_Dneg', boot=1000, write=True):
    pids = frames(split)
    zs = {p: dict(np.load(CACHE / f'{p}.npz')) for p in pids}
    runs, raw = load_runs(name, pids), load_runs('raw', pids)
    tau, allowed, area = tau_for(runs, zs, fa_key)
    tau_r, _, _ = tau_for(raw, zs, fa_key)
    tau_paper, _, _ = tau_for(runs, zs, 'det_negD')
    e1m, e1r = e1_counts(runs, zs, tau, pids), e1_counts(raw, zs, tau_r, pids)
    e3m, e3r = e3_counts(runs, zs, tau, pids), e3_counts(raw, zs, tau_r, pids)
    sm, frm = snr50(e1m, pids); sr, frr = snr50(e1r, pids)
    pm, prm = s50(e3m, pids); pr, prr = s50(e3r, pids)
    rng = np.random.default_rng(0)
    bd, bs = [], []
    for _ in range(boot):
        b = list(rng.choice(pids, len(pids)))
        a1, _ = snr50(e1m, b); a0, _ = snr50(e1r, b)
        c1, _ = s50(e3m, b); c0, _ = s50(e3r, b)
        bd.append(2.5 * np.log10(a0 / a1)); bs.append(c0 - c1)
    per_frame = {p: {'dm': 2.5 * np.log10(snr50(e1r, [p])[0] / snr50(e1m, [p])[0]),
                     'ds': s50(e3r, [p])[0] - s50(e3m, [p])[0]} for p in pids}
    # E2
    e2p = [p for p in pids if e2_frame(p)]
    e2 = None
    if e2p:
        tau_c, truth = canon_truth(e2p)
        fm = fr = n = 0; per2 = {}
        for p in e2p:
            t, snr = truth[p]; sel = (snr >= 2) & (snr <= 10)
            a = found_mask(runs[p]['det_D'], tau, t[sel]); b = found_mask(raw[p]['det_D'], tau_r, t[sel])
            fm += int(a.sum()); fr += int(b.sum()); n += int(sel.sum()); per2[p] = (int(a.sum()), int(b.sum()))
        e2 = {'tau_canon': tau_c, 'n_truth_snr2_10': n, 'found': fm, 'found_raw': fr, 'delta': fm - fr, 'per_frame': per2,
              'frames_better': sum(1 for v in per2.values() if v[0] > v[1])}
    checks, fails = guardrails(runs, raw, zs, tau, tau_r, pids)
    out = {'config': name, 'split': split, 'frames': pids, 'fa_rule': fa_key, 'tau': tau, 'tau_raw': tau_r,
           'tau_paper_rule': tau_paper, 'fa_allowed': allowed, 'area_mp': area,
           'snr50': sm, 'snr50_raw': sr, 'dm': 2.5 * np.log10(sr / sm), 'dm_ci': [float(np.percentile(bd, 2.5)), float(np.percentile(bd, 97.5))],
           'e1_frac': frm, 'e1_frac_raw': frr, 's50': pm, 's50_raw': pr, 'ds50': pr - pm,
           'ds50_ci': [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], 'e3_frac': prm, 'e3_frac_raw': prr,
           'resolved6': prm[SEPS.index(6)], 'resolved6_raw': prr[SEPS.index(6)],
           'e2': e2, 'guardrails': checks, 'fails': fails, 'per_frame': per_frame,
           'fwhm': {p: float(runs[p]['fwhm']) for p in pids}}
    if write:
        (RES / f'score_{name}_{split}.json').write_text(json.dumps(out, indent=1, default=float))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd'); ap.add_argument('config', nargs='?'); ap.add_argument('split', nargs='?')
    ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args()
    CACHE.mkdir(exist_ok=True); RES.mkdir(exist_ok=True)
    if a.cmd == 'prepare':
        pids = frames('dev') + frames('val') + frames('test')
        with ProcessPoolExecutor(a.workers) as ex:
            for p in ex.map(prepare, pids):
                print('prepared', p, flush=True)
            for p in ex.map(canon_scores, [p for p in pids if e2_frame(p)]):
                print('canon', p, flush=True)
    elif a.cmd == 'run':
        pids = frames(a.split)
        with ProcessPoolExecutor(a.workers) as ex:
            for p, t in ex.map(run_frame, [(a.config, p) for p in pids]):
                print(a.config, p, t, flush=True)
    elif a.cmd == 'score':
        o = score(a.config, a.split)
        print(json.dumps({k: o[k] for k in ('config', 'split', 'tau', 'tau_raw', 'tau_paper_rule', 'snr50', 'snr50_raw', 'dm', 'dm_ci',
                                            's50', 's50_raw', 'ds50', 'ds50_ci', 'resolved6', 'fails', 'guardrails')}, default=float, indent=1))
        if o['e2']:
            print('E2', {k: o['e2'][k] for k in ('tau_canon', 'n_truth_snr2_10', 'found', 'found_raw', 'delta', 'frames_better')})


if __name__ == '__main__':
    main()
