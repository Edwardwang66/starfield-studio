"""Shared pipeline: star mask -> 12x12 masked cell medians -> background models.

Every method returns a background B with the same shape as its input (HxW, luminance).
Corrected image convention (same for all methods): Y = I - B + mean(B).
"""
import numpy as np, cv2
from scipy import ndimage as ndi
from scipy.interpolate import RBFInterpolator

from .config import GRID

# ----------------------------------------------------------------------------- helpers

def lum(img):
    return img.mean(-1).astype(np.float32) if img.ndim == 3 else img.astype(np.float32)


def mad_sigma(a):
    a = a[np.isfinite(a)]
    return float(1.4826 * np.median(np.abs(a - np.median(a))))


def disk(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def coarse_bkg(L, b=64):
    """64-px block medians, 3x3 median-filtered, upsampled: a rough local sky for thresholding stars."""
    H, W = L.shape
    h, w = H // b, W // b
    bm = np.median(L[:h * b, :w * b].reshape(h, b, w, b).transpose(0, 2, 1, 3).reshape(h, w, -1), axis=2)
    bm = ndi.median_filter(bm, 3, mode="nearest").astype(np.float32)
    up = cv2.resize(bm, (w * b, h * b), interpolation=cv2.INTER_LINEAR)
    return np.pad(up, ((0, H - h * b), (0, W - w * b)), mode="edge")


def star_mask(L, k=3.0, dilate=5, deep=False, psf_sigma=2.3):
    """Baseline: pixels > k*sigma above the coarse local sky, grown by `dilate` px.
    deep=True adds a matched filter (Gaussian ~ iPhone PSF) at 2.5 sigma and grows by 9 px."""
    R = L - coarse_bkg(L)
    m = R > k * mad_sigma(R[::4, ::4])
    if deep:
        Rs = cv2.GaussianBlur(R, (0, 0), psf_sigma)
        m |= Rs > 2.5 * mad_sigma(Rs[::4, ::4])
        dilate = 9
    return cv2.dilate(m.astype(np.uint8), disk(dilate)) > 0


def cell_edges(H, W, n=GRID):
    return np.linspace(0, H, n + 1).astype(int), np.linspace(0, W, n + 1).astype(int)


def grid_stat(L, mask, n=GRID, valid=None, min_frac=0.3, stat="median"):
    """Statistic of unmasked (and valid) pixels in an n x n grid. Returns vals[n,n] (NaN if too few px), cy, cx."""
    H, W = L.shape
    ys, xs = cell_edges(H, W, n)
    vals = np.full((n, n), np.nan)
    f = np.median if stat == "median" else np.mean
    for i in range(n):
        for j in range(n):
            sl = (slice(ys[i], ys[i + 1]), slice(xs[j], xs[j + 1]))
            ok = ~mask[sl]
            if valid is not None:
                ok &= valid[sl]
            if ok.mean() >= min_frac:
                vals[i, j] = f(L[sl][ok])
    cy = (ys[:-1] + ys[1:]) / 2
    cx = (xs[:-1] + xs[1:]) / 2
    CY, CX = np.meshgrid(cy, cx, indexing="ij")
    return vals, CY, CX


# ----------------------------------------------------------------------------- smooth-field evaluation

def _coarse_coords(H, W, step=8):
    """Pixel-centre coordinates of a coarse grid whose INTER_LINEAR x`step` upsampling lands exactly on them."""
    hc, wc = -(-H // step), -(-W // step)
    y = np.arange(hc) * step + (step - 1) / 2
    x = np.arange(wc) * step + (step - 1) / 2
    return np.meshgrid(y, x, indexing="ij")


def _upsample(Bc, H, W, step=8):
    up = cv2.resize(Bc.astype(np.float32), (Bc.shape[1] * step, Bc.shape[0] * step), interpolation=cv2.INTER_LINEAR)
    return up[:H, :W]


def poly_design(y, x, H, W, deg):
    u = 2 * np.asarray(x) / W - 1
    v = 2 * np.asarray(y) / H - 1
    return np.stack([u ** i * v ** j for i in range(deg + 1) for j in range(deg + 1 - i)], -1)


class PolyFit:
    def __init__(self, vals, CY, CX, H, W, deg=2):
        ok = np.isfinite(vals)
        self.H, self.W, self.deg = H, W, deg
        self.c, *_ = np.linalg.lstsq(poly_design(CY[ok], CX[ok], H, W, deg), vals[ok], rcond=None)

    def __call__(self, y, x):
        return poly_design(y, x, self.H, self.W, self.deg) @ self.c

    def image(self):
        gy, gx = _coarse_coords(self.H, self.W)
        return _upsample(self(gy, gx), self.H, self.W)


SMOOTH_GRID = [1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1, 3e-1, 1.0]


def _tps(pts, y, s):
    return RBFInterpolator(pts, y, kernel="thin_plate_spline", smoothing=s)


def cv_smoothing(pts, y, grid=SMOOTH_GRID, k=5, seed=0):
    """5-fold CV over the TPS smoothing parameter (squared error)."""
    idx = np.random.default_rng(seed).permutation(len(y))
    folds = np.array_split(idx, k)
    err = []
    for s in grid:
        e = 0.0
        for f in folds:
            tr = np.setdiff1d(idx, f)
            e += float(np.sum((_tps(pts[tr], y[tr], s)(pts[f]) - y[f]) ** 2))
        err.append(e)
    return grid[int(np.argmin(err))]


class PolyTPSFit:
    """Method 2: same cells and same quadratic, plus a thin-plate-spline fit to the cell residuals.
    Residuals are scaled by the sky level; smoothing chosen by 5-fold CV unless given."""

    def __init__(self, vals, CY, CX, H, W, smoothing=None):
        self.poly = PolyFit(vals, CY, CX, H, W, 2)
        ok = np.isfinite(vals)
        self.H, self.W = H, W
        self.scale = float(np.nanmedian(vals))
        pts = np.stack([CY[ok] / H, CX[ok] / H], 1)
        res = (vals[ok] - self.poly(CY[ok], CX[ok])) / self.scale
        self.smoothing = cv_smoothing(pts, res) if smoothing is None else smoothing
        self.rbf = _tps(pts, res, self.smoothing)

    def __call__(self, y, x):
        y = np.asarray(y, float); x = np.asarray(x, float)
        q = np.stack([y.ravel() / self.H, x.ravel() / self.H], 1)
        return self.poly(y, x) + self.scale * self.rbf(q).reshape(y.shape)

    def image(self):
        gy, gx = _coarse_coords(self.H, self.W)
        return _upsample(self(gy, gx), self.H, self.W)


def cells(L, mask, n=GRID):
    vals, CY, CX = grid_stat(L, mask, n)
    return vals, CY, CX


def bg_poly2(L, mask):
    vals, CY, CX = cells(L, mask)
    return PolyFit(vals, CY, CX, *L.shape, 2).image()


def bg_poly2_tps(L, mask, smoothing=None):
    vals, CY, CX = cells(L, mask)
    f = PolyTPSFit(vals, CY, CX, *L.shape, smoothing)
    return f.image(), f.smoothing


def correct(I, B):
    return I - B + float(B.mean())


# ----------------------------------------------------------------------------- evaluation helpers

def loo_residuals(vals, CY, CX, H, W, kind):
    """Leave-one-cell-out prediction residuals (absolute units) for 'poly2' or 'poly2_tps'."""
    ok = np.argwhere(np.isfinite(vals))
    out = []
    smoothing = PolyTPSFit(vals, CY, CX, H, W).smoothing if kind == "poly2_tps" else None
    for i, j in ok:
        v = vals.copy(); v[i, j] = np.nan
        f = PolyFit(v, CY, CX, H, W, 2) if kind == "poly2" else PolyTPSFit(v, CY, CX, H, W, smoothing)
        out.append(vals[i, j] - float(np.ravel(f(np.array([CY[i, j]]), np.array([CX[i, j]])))[0]))
    return np.array(out)


def amp_pct(v, ref):
    """'Sky brightness variation': (max - min) / ref over finite cells, in %."""
    v = v[np.isfinite(v)]
    return float(100 * (v.max() - v.min()) / ref)


def rms_pct(v, ref):
    v = v[np.isfinite(v)]
    return float(100 * v.std() / ref)
