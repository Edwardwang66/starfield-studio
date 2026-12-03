"""Noise-CNN targets per the proposal (Sec. 4.3): Canon star layer, brightness-calibrated to the
phone, PSF-matched to the phone, plus the phone's own smooth sky estimate.

  T = B_phone + K * ((L_canon - B_canon) / gain)

L = linear luminance (mean of RGB) on the iPhone grid. K is a per-pair matching kernel from the
stacked Canon PSF to the stacked phone PSF (regularised Fourier ratio, unit sum) [Photutils PSF
matching]. Writes <out>/<pair_id>/{input_lum.tiff, target_lum.tiff, mask.png, info.json, kernel.png}.

Usage: python noise_targets.py <package_root> <out_dir>
"""
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import sep
import tifffile
from scipy.signal import fftconvolve

R = 15  # PSF stamp half-size


def sky(img, mask):
    """Smooth sky: star-masked SEP background (64 px mesh, 3x3 median filter)."""
    g = np.ascontiguousarray(img, np.float32)
    b0 = sep.Background(g, mask=~mask, bw=64, bh=64, fw=3, fh=3)
    sep.set_extract_pixstack(5_000_000)
    obj, seg = sep.extract(g - b0.back(), 3.0 * b0.globalrms, mask=~mask, minarea=4, segmentation_map=True)
    star = cv2.dilate((seg > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    b = sep.Background(g, mask=(~mask) | star, bw=64, bh=64, fw=3, fh=3)
    return b.back().astype(np.float32), star, float(b.globalrms)


def stack_psf(img, xy, mask, r=R, nmax=150):
    """Mean of flux-normalised stamps at given positions (sub-pixel shifted to the centre)."""
    h, w = img.shape
    acc, n = np.zeros((2 * r + 1, 2 * r + 1)), 0
    for x, y in xy[:nmax * 3]:
        xi, yi = int(round(x)), int(round(y))
        if xi < r + 3 or yi < r + 3 or xi >= w - r - 3 or yi >= h - r - 3 or not mask[yi, xi]:
            continue
        st = img[yi - r - 2:yi + r + 3, xi - r - 2:xi + r + 3].astype(np.float64)
        # recentre on this image's own centroid (registration scatter must not widen the PSF)
        c = st[r + 2 - 4:r + 2 + 5, r + 2 - 4:r + 2 + 5]
        c = np.clip(c - np.median(st), 0, None)
        if c.sum() <= 0:
            continue
        yy4, xx4 = np.mgrid[-4:5, -4:5]
        dx, dy = (c * xx4).sum() / c.sum(), (c * yy4).sum() / c.sum()
        M = np.float32([[1, 0, -dx], [0, 1, -dy]])
        st = cv2.warpAffine(st, M, st.shape[::-1], flags=cv2.INTER_CUBIC)[2:-2, 2:-2]
        st = st - np.median(np.concatenate([st[0], st[-1], st[:, 0], st[:, -1]]))
        f = st[r - 6:r + 7, r - 6:r + 7].sum()
        if f <= 0:
            continue
        acc += st / f
        n += 1
        if n >= nmax:
            break
    return acc / max(n, 1), n


def taper(p, r=R, inner=10):
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    rr = np.hypot(xx, yy)
    w = np.clip((r - rr) / (r - inner), 0, 1)
    w = 0.5 - 0.5 * np.cos(np.pi * w)
    q = np.clip(p, 0, None) * w
    return q / q.sum()


def matching_kernel(src, dst, eps=3e-3):
    """K with src * K ~= dst (regularised Wiener ratio, low-pass window), unit sum."""
    S, D = np.fft.fft2(np.fft.ifftshift(src)), np.fft.fft2(np.fft.ifftshift(dst))
    K = D * np.conj(S) / (np.abs(S) ** 2 + eps * np.abs(S).max() ** 2)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(src.shape[1]), np.fft.fftfreq(src.shape[0])))
    K *= np.clip(1 - (f / 0.35) ** 2, 0, 1)  # suppress noise-dominated high frequencies
    k = np.real(np.fft.fftshift(np.fft.ifft2(K)))
    k = np.clip(k, 0, None)
    return k / k.sum()


def response_curve(f_canon, f_phone, psf, v0):
    """iPhone ProRAW is not linear in starlight. Fit F_phone = A * F_canon^beta on isolated stars
    (aperture fluxes, binned by the low-noise Canon flux, so phone noise does not bias the fit), then
    convert to the pixel curve g(v) = a * v^beta with a = A / sum(p_i^beta) (p = unit-sum matched PSF),
    linear through 0 below v0 (~ sky noise) so faint/sky pixels and their noise stay unbiased."""
    ok = (f_canon > 0) & (f_phone > 0)
    fc, fp = f_canon[ok], f_phone[ok]
    nb = max(6, min(12, len(fc) // 12))
    edges = np.quantile(np.log10(fc), np.linspace(0, 1, nb + 1))
    idx = np.clip(np.digitize(np.log10(fc), edges[1:-1]), 0, nb - 1)
    bc = np.array([np.median(fc[idx == i]) for i in range(nb)])
    bp = np.array([np.median(fp[idx == i]) for i in range(nb)])
    beta, logA = np.polyfit(np.log10(bc), np.log10(bp), 1)
    beta = float(np.clip(beta, 0.6, 1.6))
    logA = float(np.median(np.log10(bp) - beta * np.log10(bc)))
    p = np.clip(psf / psf.sum(), 0, None)
    a = 10 ** logA / float((p[p > 0] ** beta).sum())
    lin = a * v0 ** beta / v0

    def g(v):
        v = np.asarray(v, np.float64)
        out = lin * v
        hi = v > v0
        out[hi] = a * v[hi] ** beta
        return out.astype(np.float32)
    return g, {'beta': beta, 'A': 10 ** logA, 'a_pixel': a, 'v0': v0, 'n_stars': int(ok.sum()),
               'bins_canon_flux': bc.tolist(), 'bins_phone_flux': bp.tolist()}


def star_flow(phone, canon_clean, xy, shape, bw=6.0):
    """Per-star registration refinement: displacement field that moves each Canon star onto its
    iPhone counterpart (windowed centroids on both, |d| < 3 px), Gaussian-weighted around each star and
    fading to zero in empty sky. ProRAW's multi-frame merge displaces stars individually by ~1 px."""
    g1, g2 = np.ascontiguousarray(phone, np.float32), np.ascontiguousarray(canon_clean, np.float32)
    x1, y1, f1 = sep.winpos(g1, xy[:, 0], xy[:, 1], np.full(len(xy), 2.2))
    x2, y2, f2 = sep.winpos(g2, xy[:, 0], xy[:, 1], np.full(len(xy), 2.2))
    d = np.column_stack([x1 - x2, y1 - y2])
    ok = (f1 == 0) & (f2 == 0) & np.isfinite(d).all(1) & (np.hypot(*d.T) < 3.0)
    P, d = np.column_stack([x2, y2])[ok], d[ok]  # anchor at the Canon star position
    h, w = shape
    num = np.zeros((2, h, w), np.float32); den = np.zeros((h, w), np.float32)
    r = int(3 * bw)
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    for (px_, py_), (dx, dy) in zip(P, d):
        xi, yi = int(round(px_)), int(round(py_))
        if xi < r or yi < r or xi >= w - r or yi >= h - r:
            continue
        k = np.exp(-((xx + xi - px_) ** 2 + (yy + yi - py_) ** 2) / (2 * bw * bw)).astype(np.float32)
        den[yi - r:yi + r + 1, xi - r:xi + r + 1] += k
        num[0, yi - r:yi + r + 1, xi - r:xi + r + 1] += k * dx
        num[1, yi - r:yi + r + 1, xi - r:xi + r + 1] += k * dy
    fx, fy = num[0] / (den + 0.05), num[1] / (den + 0.05)   # -> 0 far from stars
    return fx, fy, {'stars_used': int(ok.sum()), 'median_offset_px': float(np.median(np.hypot(*d.T))) if len(d) else None}


def warp_by(img, fx, fy):
    """T_aligned(p) = T(p - flow(p)): moves Canon structures by +flow."""
    h, w = img.shape
    gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)
    return cv2.remap(img.astype(np.float32), gx - fx, gy - fy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def gauss_cov(p):
    """Covariance of an elliptical 2-D Gaussian fitted to the PSF core."""
    from scipy.optimize import curve_fit
    r = p.shape[0] // 2
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    sel = (np.hypot(xx, yy) <= 8).ravel()

    def g(c, a, x0, y0, sx, sy, th, b):
        x, y = c
        ct, st_ = np.cos(th), np.sin(th)
        u, v = (x - x0) * ct + (y - y0) * st_, -(x - x0) * st_ + (y - y0) * ct
        return (a * np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2)) + b).ravel()[sel]
    q, _ = curve_fit(g, (xx, yy), p.ravel()[sel], p0=[p.max(), 0, 0, 2, 2, 0.1, 0], maxfev=20000)
    Rm = np.array([[np.cos(q[5]), -np.sin(q[5])], [np.sin(q[5]), np.cos(q[5])]])
    return Rm @ np.diag([q[3] ** 2, q[4] ** 2]) @ Rm.T


def gauss_kernel(cov, r=12):
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    P = np.linalg.inv(cov)
    k = np.exp(-0.5 * (P[0, 0] * xx ** 2 + 2 * P[0, 1] * xx * yy + P[1, 1] * yy ** 2))
    return k / k.sum()


def fwhm(p):
    """FWHM of an elliptical 2-D Gaussian fit (geometric mean of the axes), as in the deck."""
    from scipy.optimize import curve_fit
    r = p.shape[0] // 2
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]

    def g(c, a, x0, y0, sx, sy, th, b):
        x, y = c
        ct, st_ = np.cos(th), np.sin(th)
        u, v = (x - x0) * ct + (y - y0) * st_, -(x - x0) * st_ + (y - y0) * ct
        return (a * np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2)) + b).ravel()
    sel = np.hypot(xx, yy) <= 8
    try:
        popt, _ = curve_fit(lambda c, *q: g(c, *q)[sel.ravel()], (xx, yy), p.ravel()[sel.ravel()],
                            p0=[p.max(), 0, 0, 2, 2, 0, 0], maxfev=20000)
        return float(2.355 * np.sqrt(abs(popt[3] * popt[4])))
    except Exception:
        return float('nan')


def main(pkg, out):
    pkg, out = Path(pkg), Path(out)
    rows = list(csv.DictReader(open(pkg / 'manifest.csv', encoding='utf-8')))
    rows = [r for r in rows if r['qa_flag'] == 'ok']
    for r in rows:
        d, o = pkg / 'pairs' / r['pair_id'], out / r['pair_id']
        o.mkdir(parents=True, exist_ok=True)
        meta = json.loads((d / 'meta.json').read_text(encoding='utf-8'))
        x0, y0 = meta['alignment']['crop_xywh_on_phone_grid'][:2]
        Lp = tifffile.imread(d / 'input.tiff').mean(2).astype(np.float32)
        Lc = tifffile.imread(d / 'target.tiff').mean(2).astype(np.float32)
        m = cv2.imread(str(d / 'valid_mask.png'), 0) > 0
        m = cv2.erode(m.astype(np.uint8), np.ones((31, 31), np.uint8)) > 0  # keep away from mask edges
        Bp, starp, rms_p = sky(Lp, m)
        Bc, _, _ = sky(Lc, m)
        gain = float(r['gain_target_over_input'])
        C = (Lc - Bc) / gain
        xy = np.loadtxt(d / 'matched_stars.csv', delimiter=',', skiprows=1)[:, 2:4] - [x0, y0]
        # bright, isolated matched stars for the PSFs
        from scipy.spatial import cKDTree
        dist, _ = cKDTree(xy).query(xy, k=2)
        iso = dist[:, 1] > 25
        fl = sep.sum_circle(np.ascontiguousarray(Lp - Bp), xy[:, 0], xy[:, 1], 5.0)[0]
        order = np.argsort(-fl)
        sel = [i for i in order if iso[i]]
        Pp, n_p = stack_psf(Lp - Bp, xy[sel], m)
        Pc, n_c = stack_psf(C, xy[sel], m)
        Pp, Pc = taper(Pp), taper(Pc)
        # elliptical Gaussian matching kernel: Sigma_k = Sigma_phone - Sigma_canon (PSD-clipped)
        Ck = gauss_cov(Pp) - gauss_cov(Pc)
        ev, V = np.linalg.eigh(Ck)
        Ck = V @ np.diag(np.clip(ev, 0.05, None)) @ V.T
        # scale the kernel so the matched Canon PSF has exactly the phone FWHM (bisection on s)
        target_fw = fwhm(Pp)
        lo, hi = 0.05, 1.5
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            Pt = fftconvolve(Pc, gauss_kernel(mid * Ck + 1e-3 * np.eye(2)), mode='same')
            if fwhm(Pt / Pt.sum()) > target_fw:
                hi = mid
            else:
                lo = mid
        K = gauss_kernel(0.5 * (lo + hi) * Ck + 1e-3 * np.eye(2))
        Pm = fftconvolve(Pc, K, mode='same'); Pm /= Pm.sum()
        resid = float(np.abs(Pm - Pp).sum() / np.abs(Pp).sum())
        # primary target: unbiased (un-denoised) Canon, PSF-matched. Its residual noise is independent
        # of the phone noise, so the L2 loss still estimates the clean signal (Noise2Noise argument).
        Ln = tifffile.imread(d / 'target_noisy.tiff').mean(2).astype(np.float32)
        Bn, _, _ = sky(Ln, m)
        Sn = fftconvolve((Ln - Bn) / gain, K, mode='same').astype(np.float32)
        Sc = fftconvolve(C, K, mode='same').astype(np.float32)
        T_gain = Bp + Sn
        T_gain[~m] = 0
        tifffile.imwrite(o / 'target_lum_gain.tiff', T_gain, compression='zlib')
        # aperture photometry of isolated stars for the photometric calibration below

        iso_xy = xy[sel]
        f_c = sep.sum_circle(np.ascontiguousarray(Sc), iso_xy[:, 0], iso_xy[:, 1], 8.0, bkgann=(12.0, 18.0))[0]
        f_p = sep.sum_circle(np.ascontiguousarray(Lp - Bp), iso_xy[:, 0], iso_xy[:, 1], 8.0, bkgann=(12.0, 18.0))[0]
        # photometric calibration on bright, high-SNR stars (top third by Canon flux), where ProRAW's own
        # noise reduction does not remove flux; the Canon stays linear, so the target restores the faint-star
        # flux that ProRAW suppresses
        f_n = sep.sum_circle(np.ascontiguousarray(Sn), iso_xy[:, 0], iso_xy[:, 1], 8.0, bkgann=(12.0, 18.0))[0]
        okf = (f_c > 0) & (f_p > 0) & (f_n > 0)
        br = okf & (f_c >= np.quantile(f_c[okf], 2 / 3))   # rank by the low-noise Canon flux
        corr = float(np.median(f_p[br] / f_n[br]))        # calibrate the unbiased signal actually used
        # per-star registration refinement of the target (labels only)
        fx, fy, flow_info = star_flow(Lp - Bp, Sc, xy, Lp.shape)
        Sn = warp_by(Sn, fx, fy)
        Sc = warp_by(Sc, fx, fy)
        T = Bp + corr * Sn
        g, resp = response_curve(f_c, f_p, Pm, v0=rms_p)  # diagnostic only (power-law fit of the response)
        resp['bright_star_gain_correction'] = corr
        T[~m] = 0
        # variant: starlet-denoised Canon (cleaner, but keeps soft glows around bright stars)
        Tc = Bp + fftconvolve(C, K, mode='same').astype(np.float32)
        Tc[~m] = 0
        Tc = Bp + corr * Sc   # starlet variant, same calibration and refinement
        Tc[~m] = 0
        tifffile.imwrite(o / 'target_lum_starlet.tiff', Tc.astype(np.float32), compression='zlib')
        # exclude the brightest stars from loss and scoring: ProRAW's response breaks for cores above
        # ~3000 sigma (target/input core ratio falls to ~0.2), the proposal's saturation rule
        g0 = np.ascontiguousarray(Lp - Bp, np.float32)
        objs = sep.extract(g0, 5.0 * rms_p, mask=~m, minarea=4)
        core = np.array([g0[max(0, int(o_['y']) - 1):int(o_['y']) + 2, max(0, int(o_['x']) - 1):int(o_['x']) + 2].sum()
                         for o_ in objs]) / rms_p
        excl = np.zeros(m.shape, np.uint8)
        for o_, c_ in zip(objs, core):
            if c_ > 3000:
                cv2.circle(excl, (int(round(o_['x'])), int(round(o_['y']))), 15, 1, -1)
        m = m & (excl == 0)
        T[excl > 0] = 0; Tc[excl > 0] = 0
        tifffile.imwrite(o / 'target_lum_starlet.tiff', Tc.astype(np.float32), compression='zlib')
        tifffile.imwrite(o / 'input_lum.tiff', Lp, compression='zlib')
        tifffile.imwrite(o / 'target_lum.tiff', T.astype(np.float32), compression='zlib')
        tifffile.imwrite(o / 'sky_phone.tiff', Bp, compression='zlib')
        cv2.imwrite(str(o / 'mask.png'), m.astype(np.uint8) * 255)
        vis = lambda p: cv2.resize((np.clip(p / p.max(), 0, 1) ** 0.5 * 255).astype(np.uint8), None, fx=6, fy=6,
                                   interpolation=cv2.INTER_NEAREST)
        cv2.imwrite(str(o / 'psf_phone_canon_matched.png'), np.hstack([vis(Pp), vis(Pc), vis(Pm)]))
        info = {'pair_id': r['pair_id'], 'split': r['split'], 'gain': gain, 'psf_stars': [n_p, n_c],
                'fwhm_phone': fwhm(Pp), 'fwhm_canon': fwhm(Pc), 'fwhm_matched': fwhm(Pm),
                'kernel_fwhm': fwhm(K), 'psf_match_l1_resid': resid, 'phone_sky_rms': rms_p,
                'sky_median': float(np.median(Bp[m])), 'response': resp, 'star_flow': flow_info,
                'bright_stars_excluded': int((core > 3000).sum())}
        (o / 'info.json').write_text(json.dumps(info, indent=2))
        print(f"{r['pair_id']}  corr {resp['bright_star_gain_correction']:.2f} beta {resp['beta']:.2f}  FWHM phone {info['fwhm_phone']:.2f}  canon {info['fwhm_canon']:.2f}  "
              f"matched {info['fwhm_matched']:.2f}  L1 resid {resid:.3f}  stars {n_p}", flush=True)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
