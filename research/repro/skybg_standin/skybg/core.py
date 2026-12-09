"""Fallback for skybg.core, used only when the original package is missing.
coarse_bkg, mad_sigma, star_mask, grid_stat: from team_eval/skybg_stub.
bg_poly2, bg_poly2_tps: re-implemented from the experiment plan (may differ slightly from the paper).
"""
import os

import cv2
import numpy as np
from scipy import ndimage as ndi
from scipy.interpolate import RBFInterpolator

BLOCK = int(os.environ.get("SKYBG_STUB_BLOCK", "72"))
NGRID = 12
FALLBACK = True


def mad_sigma(x):
    x = np.asarray(x, np.float64).ravel()
    x = x[np.isfinite(x)]
    return float(1.4826 * np.median(np.abs(x - np.median(x))))


def coarse_bkg(L, block=BLOCK):
    L = np.asarray(L, np.float32)
    H, W = L.shape
    ny, nx = int(np.ceil(H / block)), int(np.ceil(W / block))
    g = np.zeros((ny, nx), np.float32)
    for i in range(ny):
        for j in range(nx):
            c = L[i * block:(i + 1) * block, j * block:(j + 1) * block].ravel()
            m, s = np.median(c), 1.4826 * np.median(np.abs(c - np.median(c))) + 1e-12
            for _ in range(3):
                c = c[np.abs(c - m) < 3 * s]
                if c.size < 16:
                    break
                m, s = np.median(c), 1.4826 * np.median(np.abs(c - np.median(c))) + 1e-12
            g[i, j] = m
    g = ndi.median_filter(g, size=3, mode="nearest")
    return cv2.resize(g, (nx * block, ny * block), interpolation=cv2.INTER_CUBIC)[:H, :W]


def star_mask(L, deep=False):
    R = L - coarse_bkg(L)
    F = cv2.GaussianBlur(R, (0, 0), 2.3)
    m = F > (2.0 if deep else 3.0) * mad_sigma(F[::3, ::3])
    return ndi.binary_dilation(m, iterations=6 if deep else 4)


def grid_stat(L, mask, n):
    H, W = L.shape
    v = np.full((n, n), np.nan)
    for i in range(n):
        for j in range(n):
            sl = (slice(i * H // n, (i + 1) * H // n), slice(j * W // n, (j + 1) * W // n))
            c = L[sl][~mask[sl]]
            if c.size > 50:
                v[i, j] = np.median(c)
    return v, None, None


# poly2 and P+R
def _cells(img, mask, n=NGRID):
    """Cell centres in [-1, 1] and star-masked cell medians."""
    H, W = img.shape
    v, _, _ = grid_stat(img, mask, n)
    cy = (np.arange(n) + 0.5) / n * 2 - 1
    cx = (np.arange(n) + 0.5) / n * 2 - 1
    Y, X = np.meshgrid(cy, cx, indexing="ij")
    ok = np.isfinite(v)
    return X[ok], Y[ok], v[ok]


def _design(x, y):
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)


def _full_coords(H, W):
    y = (np.arange(H) + 0.5) / H * 2 - 1
    x = (np.arange(W) + 0.5) / W * 2 - 1
    return x, y


def _poly_fit(x, y, v):
    coef, *_ = np.linalg.lstsq(_design(x, y), v, rcond=None)
    return coef


def _poly_eval(coef, H, W):
    x, y = _full_coords(H, W)
    X, Y = np.meshgrid(x, y)
    return (_design(X.ravel(), Y.ravel()) @ coef).reshape(H, W).astype(np.float32)


def bg_poly2(img, mask):
    """Quadratic surface on 12x12 star-masked cell medians."""
    H, W = img.shape
    x, y, v = _cells(img, mask)
    return _poly_eval(_poly_fit(x, y, v), H, W)


def _tps_cv(pts, r, smooths, k=5, seed=253):
    """Thin-plate spline smoothing by k-fold CV."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(r))
    folds = np.array_split(idx, k)
    best, best_s = np.inf, smooths[0]
    for s in smooths:
        err = 0.0
        for f in folds:
            tr = np.setdiff1d(idx, f)
            try:
                m = RBFInterpolator(pts[tr], r[tr], kernel="thin_plate_spline", smoothing=s)
                err += float(np.sum((m(pts[f]) - r[f]) ** 2))
            except np.linalg.LinAlgError:
                err = np.inf
                break
        if err < best:
            best, best_s = err, s
    return best_s


def bg_poly2_tps(img, mask):
    """P+R: quadratic + thin-plate spline on the cell residuals. Returns (background, smoothing)."""
    H, W = img.shape
    x, y, v = _cells(img, mask)
    coef = _poly_fit(x, y, v)
    r = v - _design(x, y) @ coef
    sd = float(np.std(r)) or 1.0
    pts = np.stack([x, y], -1)
    s = _tps_cv(pts, r / sd, np.logspace(-3, 2, 11))
    tps = RBFInterpolator(pts, r / sd, kernel="thin_plate_spline", smoothing=s)
    gh, gw = 96, max(8, int(round(96 * W / H)))  # coarse grid, then upsample
    gx_, gy_ = _full_coords(gh, gw)
    GX, GY = np.meshgrid(gx_, gy_)
    R = tps(np.stack([GX.ravel(), GY.ravel()], -1)).reshape(gh, gw) * sd
    R = cv2.resize(R.astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    return (_poly_eval(coef, H, W) + R).astype(np.float32), float(s)
