"""Restoration modules. Every module: f(img HxWx3 float32 linear, ctx) -> same shape, same grid, no clipping.

ctx = {"origin": (x0, y0) of the crop on the full phone sensor, "pid": ..., "log": dict to write diagnostics}.
System order is B -> N -> I.  To plug in the teammate's denoiser, add it to N_METHODS (see README).
"""
import hashlib
from collections import OrderedDict

import numpy as np
import cv2
from scipy import fft as sfft

from .config import P, SENSOR_W, SENSOR_H
from .stars import lum, find_peaks, psf_star_list, stamps, build_psf, clean_psf, gauss_fwhm
from skybg.core import star_mask, bg_poly2, bg_poly2_tps, coarse_bkg
from skybg import gx


# ----------------------------------------------------------------------------- B: sky background

def b_none(img, ctx):
    return img


def b_poly2(img, ctx):
    """Conventional: quadratic surface on 12x12 star-masked cell medians, per channel."""
    mask = star_mask(lum(img))
    out = np.empty_like(img)
    for c in range(img.shape[2]):
        B = bg_poly2(img[..., c], mask)
        out[..., c] = img[..., c] - B + np.median(B)
    return out


def b_pr(img, ctx):
    """Quadratic + thin-plate-spline residual on 12x12 star-masked cell medians, per channel."""
    mask = star_mask(lum(img))
    out = np.empty_like(img)
    for c in range(img.shape[2]):
        B, s = bg_poly2_tps(img[..., c], mask)
        out[..., c] = img[..., c] - B + np.median(B)
    return out


def b_gx(img, ctx):
    """Frozen GraXpert BGE model 1.0.1 (official preprocessing, smoothing 0)."""
    B = gx.background(img)
    return img - B + np.median(B, axis=(0, 1)).astype(np.float32)


# ----------------------------------------------------------------------------- N: noise (teammate)

def n_none(img, ctx):
    return img


def n_gauss(img, ctx):
    """Plain Gaussian smoothing (mid-term control, sigma 2.4 px): no star protection."""
    return cv2.GaussianBlur(img, (0, 0), P.n_sigma)


def n_ssm(img, ctx):
    """Star-protected smoothing (mid-term method): S + G_sigma(Y - S), S = masked star layer of >= 5 sigma stars."""
    M, X, _ = _star_layer(img)
    S = M[..., None] * X
    return (S + cv2.GaussianBlur(img - S, (0, 0), P.n_sigma)).astype(np.float32)


def _atrous(a, j):
    """One B3-spline smoothing step of the starlet transform, holes 2**j, reflective borders."""
    s = 2 ** j
    h = (1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16)
    for axis in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[axis] = (2 * s, 2 * s)
        ap = np.pad(a, pad, mode="reflect")
        n = a.shape[axis]
        out = np.zeros_like(a)
        for k, w in enumerate(h):
            sl = [slice(None)] * a.ndim
            sl[axis] = slice(k * s, k * s + n)
            out += w * ap[tuple(sl)]
        a = out
    return a


def n_starlet(img, ctx):
    """Starlet (isotropic undecimated B3 wavelet) hard thresholding, Starck & Murtagh multiresolution support.
    Support = |w_j| > k_j * sigma_j on luminance (sigma_j = MAD per scale, so correlated noise is handled);
    every channel keeps its coefficients on that support plus the full coarse plane (sky)."""
    c = lum(img)
    supp = []
    for j in range(P.starlet_scales):
        c1 = _atrous(c, j)
        w = c - c1
        ws = w[::4, ::4]
        sig = 1.4826 * np.median(np.abs(ws - np.median(ws)))
        supp.append(np.abs(w) > P.starlet_k[j] * sig)
        c = c1
    out = np.empty_like(img)
    for ch in range(img.shape[2]):
        a = img[..., ch].astype(np.float32)
        rec = np.zeros_like(a)
        for j in range(P.starlet_scales):
            a1 = _atrous(a, j)
            rec += (a - a1) * supp[j]
            a = a1
        out[..., ch] = rec + a
    return out


# ----------------------------------------------------------------------------- I: optical blur

def _otf(psf, shape):
    a = np.zeros(shape, np.float64)
    h = psf.shape[0] // 2
    a[:psf.shape[0], :psf.shape[1]] = psf
    a = np.roll(a, (-h, -h), axis=(0, 1))
    return sfft.rfft2(a)


def wiener_gain(psf, shape, k=None, target=None):
    """G = (1 + k) H0 H* / (|H|^2 + k): moves the measured PSF H toward a Gaussian H0; DC gain = 1."""
    k = P.wiener_k if k is None else k
    target = target or P.target_fwhm
    H = _otf(psf, shape)
    fy = sfft.fftfreq(shape[0])[:, None]
    fx = sfft.rfftfreq(shape[1])[None, :]
    s = target / 2.3548
    H0 = np.exp(-2 * np.pi ** 2 * s ** 2 * (fx ** 2 + fy ** 2))
    return (1 + k) * H0 * np.conj(H) / (np.abs(H) ** 2 + k)


def _filter(S, G, shape):
    H, W, C = S.shape
    out = np.empty_like(S)
    for c in range(C):
        out[..., c] = sfft.irfft2(sfft.rfft2(S[..., c], shape) * G, shape)[:H, :W]
    return out


def _star_layer(img):
    """Feathered mask M around >= mask_snr stars (radius grows with SNR) and X = Y - local sky."""
    L = lum(img)
    pk = find_peaks(L, P.fwhm_phone, P.mask_snr)
    M = np.zeros(L.shape, np.float32)
    for x, y, s in zip(pk["x"], pk["y"], pk["snr"]):
        r = 12 if s < 50 else (18 if s < 500 else 25)
        cv2.circle(M, (int(round(x)), int(round(y))), r, 1.0, -1)
    M = np.clip(cv2.GaussianBlur(M, (0, 0), 2.0), 0, 1)
    sky = np.stack([coarse_bkg(img[..., c]) for c in range(img.shape[2])], -1)
    return M, img - sky, len(pk["x"])


def _smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def wiener(img, ctx, local=False, k=None, target=None):
    log = ctx.setdefault("log", {})
    L = lum(img)
    H, W = L.shape
    xs, ys, _ = psf_star_list(img)
    st, keep = stamps(L, xs, ys)
    if len(st) < 3:
        log["wiener_skipped"] = True
        return img
    xs, ys = xs[keep], ys[keep]
    p_glob = build_psf(st)
    M, X, n_mask = _star_layer(img)
    # "layer" (mid-term design): filter only the masked star layer S = M*X, output Y - S + W(S).
    # "blend": filter the whole sky-subtracted image, then use it only inside the mask: Y + M*(W(X) - X).
    S = M[..., None] * X if P.wiener_mode == "layer" else X
    shape = (sfft.next_fast_len(H + 64), sfft.next_fast_len(W + 64))
    log.update(psf_n=len(st), psf_fwhm=gauss_fwhm(p_glob), mask_stars=n_mask)
    if not local:
        WS = _filter(S, wiener_gain(p_glob, shape, k, target), shape)
    else:
        ox, oy = ctx["origin"]
        sx, sy = xs + ox, ys + oy                               # sensor coordinates
        mx, my = SENSOR_W / 2, SENSOR_H / 2
        gx_ = np.arange(W) + ox
        gy_ = np.arange(H) + oy
        wr = _smoothstep((gx_ - mx) / P.local_feather + 0.5)    # weight of the right half
        wb = _smoothstep((gy_ - my) / P.local_feather + 0.5)    # weight of the bottom half
        WS = np.zeros_like(S)
        quad = {}
        for qy in (0, 1):
            for qx in (0, 1):
                wy = wb if qy else 1 - wb
                wx = wr if qx else 1 - wr
                if wy.max() == 0 or wx.max() == 0:
                    continue
                sel = ((sx >= mx) == bool(qx)) & ((sy >= my) == bool(qy))
                n = int(sel.sum())
                if n >= P.local_min_stars:
                    w = n / (n + P.local_prior)
                    p = clean_psf(w * build_psf(st[sel]) + (1 - w) * p_glob)
                else:
                    w, p = 0.0, p_glob
                quad[f"q{qy}{qx}"] = dict(n=n, w=round(w, 3), fwhm=gauss_fwhm(p))
                Wq = (wy[:, None] * wx[None, :]).astype(np.float32)
                WS += Wq[..., None] * _filter(S, wiener_gain(p, shape, k, target), shape)
        log["quadrants"] = quad
    if P.wiener_mode == "layer":
        return (img - S + WS).astype(np.float32)
    return (img + M[..., None] * (WS - X)).astype(np.float32)


def i_none(img, ctx, *args):
    return img


def i_wglob(img, ctx, k=None, target=None):
    """Conventional: star-layer Wiener with the frame's own stacked PSF."""
    return wiener(img, ctx, local=False, k=k, target=target)


def i_wloc(img, ctx, k=None, target=None):
    """Mid-term 2x2 per-frame local PSF (superseded by wmap)."""
    return wiener(img, ctx, local=True, k=k, target=target)


def i_wmap(img, ctx, k=None, target=None):
    """Improved: same star-layer Wiener, PSF from the dev-pooled 4x3 sensor PSF map rescaled to this frame's FWHM.
    Zones are filtered on their own sub-image and blended with a smooth partition of unity."""
    from .psfmap import load_map, scaled, zone_weights_1d, geo_fwhm
    log = ctx.setdefault("log", {})
    M = load_map()
    L = lum(img)
    H, W = L.shape
    xs, ys, _ = psf_star_list(img)
    st, _ = stamps(L, xs, ys)
    if len(st) < 3:
        log["wiener_skipped"] = True
        return img
    s = geo_fwhm(build_psf(st)) / float(M["fwhm_glob"])
    mask, X, n_mask = _star_layer(img)
    S = mask[..., None] * X
    ox, oy = ctx["origin"]
    wx = zone_weights_1d(np.arange(W) + ox, SENSOR_W, P.psfmap_nx, P.psfmap_feather)
    wy = zone_weights_1d(np.arange(H) + oy, SENSOR_H, P.psfmap_ny, P.psfmap_feather)
    WS = np.zeros_like(S)
    used = []
    for j in range(P.psfmap_ny):
        rows = np.nonzero(wy[j] > 0)[0]
        if not len(rows):
            continue
        r0, r1 = max(rows.min() - 64, 0), min(rows.max() + 65, H)
        for i in range(P.psfmap_nx):
            cols = np.nonzero(wx[i] > 0)[0]
            if not len(cols):
                continue
            c0, c1 = max(cols.min() - 64, 0), min(cols.max() + 65, W)
            sub = S[r0:r1, c0:c1]
            shape = (sfft.next_fast_len(sub.shape[0] + 64), sfft.next_fast_len(sub.shape[1] + 64))
            p = scaled(M["psfs"][j, i], s)
            wgt = (wy[j][r0:r1, None] * wx[i][None, c0:c1])[..., None]
            WS[r0:r1, c0:c1] += wgt * _filter(sub, wiener_gain(p, shape, k, target), shape)
            used.append(f"{j}{i}")
    log.update(psf_scale=s, zones=used, mask_stars=n_mask)
    return (img - S + WS).astype(np.float32)


_GX_CACHE = OrderedDict()          # per-process: base and inj outputs of the current frame, shared by all variants


def _gxdec_cached(img, strength):
    from . import gxdec
    key = (hashlib.blake2b(np.ascontiguousarray(img[::5, ::5]).tobytes(), digest_size=16).hexdigest(),
           img.shape, strength)
    if key not in _GX_CACHE:
        L = lum(img)
        xs, ys, _ = psf_star_list(img)
        st, _ = stamps(L, xs, ys)
        fw = gauss_fwhm(build_psf(st)) if len(st) >= 3 else (P.fwhm_phone, P.fwhm_phone)
        psfsize = float(np.sqrt(fw[0] * fw[1]))
        _GX_CACHE[key] = (gxdec.deconvolve(np.clip(img, 0.0, 1.0), strength, psfsize), psfsize)
        while len(_GX_CACHE) > 2:
            _GX_CACHE.popitem(last=False)
    return _GX_CACHE[key]


def i_gxdec(img, ctx, strength=None):
    """AI: GraXpert stellar deconvolution 1.0.0 (frozen), psfsize = this frame's measured FWHM."""
    log = ctx.setdefault("log", {})
    strength = P.gxdec_strength if strength is None else strength
    D, psfsize = _gxdec_cached(img, strength)
    log.update(psfsize=psfsize, strength=strength)
    return D.copy()


def i_gxflux(img, ctx, sigma=2.0, strength=None):
    """Improved AI: GraXpert stellar deconvolution with its lost flux put back.
    GraXpert keeps a sharp core but drops ~2/3 of each star's flux (aperture flux 0.34 of the input on val/test).
    The missing part R = Y - D is added back low-passed: out = D + G_sigma * (Y - D). A Gaussian keeps the integral,
    so every star (and the sky) keeps its total flux, while the sharp core that separates close pairs stays."""
    log = ctx.setdefault("log", {})
    strength = P.gxdec_strength if strength is None else strength
    D, psfsize = _gxdec_cached(img, strength)
    R = img - D
    out = D + np.stack([cv2.GaussianBlur(R[..., c], (0, 0), sigma) for c in range(img.shape[2])], -1)
    log.update(psfsize=psfsize, strength=strength, sigma=sigma)
    return out.astype(np.float32)


def i_gxscale(img, ctx, s=6.0, strength=None):
    """Improved AI, variant 2: scale GraXpert's star layer by the local flux ratio (smoothed input star flux /
    smoothed output star flux, inside the star mask), so each star keeps the deconvolved shape and the input flux."""
    log = ctx.setdefault("log", {})
    strength = P.gxdec_strength if strength is None else strength
    D, psfsize = _gxdec_cached(img, strength)
    M, XY, _ = _star_layer(img)
    skyD = np.stack([coarse_bkg(D[..., c]) for c in range(D.shape[2])], -1)
    XD = D - skyD
    out = D.copy()
    for c in range(img.shape[2]):
        num = cv2.GaussianBlur(M * XY[..., c], (0, 0), s)
        den = cv2.GaussianBlur(M * XD[..., c], (0, 0), s)
        ratio = np.clip(np.where(den > 1e-6, num / np.maximum(den, 1e-6), 1.0), 0.5, 5.0)
        out[..., c] = D[..., c] + M * (ratio - 1.0) * XD[..., c]
    log.update(psfsize=psfsize, strength=strength, s=s)
    return out.astype(np.float32)


B_METHODS = {"none": b_none, "poly2": b_poly2, "gx": b_gx, "pr": b_pr}
N_METHODS = {"none": n_none, "gauss": n_gauss, "ssm": n_ssm, "starlet": n_starlet}
I_METHODS = {"none": i_none, "wglob": i_wglob, "wloc": i_wloc, "wmap": i_wmap, "gxdec": i_gxdec,
             "gxflux": i_gxflux, "gxscale": i_gxscale}


def get_I(name):
    """'wmap' or a variant: 'wmap@k@target' / 'wglob@k@target' (Wiener), 'gxdec@strength',
    'gxflux@sigma' (GraXpert + flux put back, low-pass sigma px), 'gxscale@s' (GraXpert star layer rescaled)."""
    base, *vals = name.split("@")
    fn = I_METHODS[base]
    args = [float(v) for v in vals]
    return lambda img, ctx: fn(img, ctx, *args)
