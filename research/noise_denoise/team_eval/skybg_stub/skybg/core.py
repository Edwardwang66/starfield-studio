"""Minimal stand-in for the teammates' skybg.core (not in their repo). Only what B=none, I=none, N=* needs.
coarse_bkg: star-clipped 72 px block medians, 3x3 median-filtered, bicubic upsample. mad_sigma: 1.4826 MAD."""
import numpy as np
import cv2
from scipy import ndimage as ndi

import os
BLOCK = int(os.environ.get("SKYBG_STUB_BLOCK", "72"))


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


def bg_poly2(*a, **k):
    raise NotImplementedError("background methods are not in this stand-in")


bg_poly2_tps = bg_poly2
