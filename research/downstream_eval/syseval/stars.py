"""Star finding, empirical PSF, star-shape and photometry measurements (all on luminance = channel mean)."""
import numpy as np
import cv2
from scipy import ndimage as ndi
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from .config import P
from skybg.core import coarse_bkg, mad_sigma   # noqa: E402  (path set in config)

HALF = 15
_YY, _XX = np.mgrid[-HALF:HALF + 1, -HALF:HALF + 1]
_RR = np.hypot(_YY, _XX)
_ANN = (_RR >= 12) & (_RR <= 15)
_AP = _RR <= 12


def lum(img):
    return img.mean(-1, dtype=np.float32) if img.ndim == 3 else img.astype(np.float32)


def find_peaks(L, fwhm, k, border=16, size=7):
    """Gaussian matched filter on (L - coarse sky); peaks above k * robust sigma of the filtered image.
    Returns x, y (parabolic sub-pixel), snr, and the per-pixel sky noise of L."""
    R = L - coarse_bkg(L)
    F = cv2.GaussianBlur(R, (0, 0), fwhm / 2.3548)
    sig = mad_sigma(F[::3, ::3])
    pk = (F == ndi.maximum_filter(F, size=size)) & (F > k * sig)
    pk[:border] = pk[-border:] = False
    pk[:, :border] = pk[:, -border:] = False
    y, x = np.nonzero(pk)
    c = F[y, x]
    l, r, u, d = F[y, x - 1], F[y, x + 1], F[y - 1, x], F[y + 1, x]
    dx = np.clip(0.5 * (l - r) / np.where(l - 2 * c + r == 0, -1e-12, l - 2 * c + r), -0.5, 0.5)
    dy = np.clip(0.5 * (u - d) / np.where(u - 2 * c + d == 0, -1e-12, u - 2 * c + d), -0.5, 0.5)
    return dict(x=x + dx, y=y + dy, snr=c / sig, sigma_mf=sig, sigma_pix=mad_sigma(R[::3, ::3]))


def psf_star_list(img, fwhm=None):
    """Bright, unsaturated, isolated stars (positions in this image)."""
    fwhm = fwhm or P.fwhm_phone
    L = lum(img)
    pk = find_peaks(L, fwhm, 5.0, border=HALF + 9)
    x, y, s = pk["x"], pk["y"], pk["snr"]
    sat = ndi.maximum_filter(img.max(-1) if img.ndim == 3 else img, size=5)
    xi, yi = np.round(x).astype(int), np.round(y).astype(int)
    tree = cKDTree(np.c_[x, y])
    n_near = np.array([len(v) for v in tree.query_ball_point(np.c_[x, y], P.psf_isolation)])
    base = (sat[yi, xi] < P.sat_level) & (n_near == 1)
    for smin in (P.psf_snr_min, P.psf_snr_fallback):
        ok = base & (s >= smin)
        if ok.sum() >= 8:
            break
    return x[ok], y[ok], s[ok]


def stamps(L, xs, ys, iters=2):
    """Annulus-subtracted, re-centred (cubic shift), unit-flux 31x31 stamps. Returns (stamps, keep_index)."""
    out, keep = [], []
    H, W = L.shape
    for i, (x, y) in enumerate(zip(xs, ys)):
        ix, iy = int(round(x)), int(round(y))
        if iy - HALF < 0 or ix - HALF < 0 or iy + HALF >= H or ix + HALF >= W:
            continue
        s = L[iy - HALF:iy + HALF + 1, ix - HALF:ix + HALF + 1].astype(np.float64)
        s = s - np.median(s[_ANN])
        for _ in range(iters):
            w = np.clip(s, 0, None) * (_RR <= 4)
            if w.sum() <= 0:
                break
            cy, cx = (w * _YY).sum() / w.sum(), (w * _XX).sum() / w.sum()
            s = ndi.shift(s, (-cy, -cx), order=3, mode="constant")
        f = s[_AP].sum()
        if not np.isfinite(f) or f <= 0:
            continue
        out.append(s / f)
        keep.append(i)
    return (np.array(out) if out else np.zeros((0, 2 * HALF + 1, 2 * HALF + 1))), np.array(keep, int)


def clean_psf(p):
    p = p - np.median(p[_ANN])
    p = np.where(_RR > 14, 0.0, p)
    p = np.where((_RR > 6) & (p < 0), 0.0, p)
    return p / p.sum()


def build_psf(st):
    return clean_psf(np.median(st, 0))


def gauss_fwhm(st):
    """Elliptical Gaussian fit on the central 21x21. Returns (major, minor) FWHM in px."""
    c = st[HALF - 10:HALF + 11, HALF - 10:HALF + 11]
    yy, xx = np.mgrid[-10:11, -10:11]

    def model(q):
        a, x0, y0, sa, sb, th, b = q
        ct, s_ = np.cos(th), np.sin(th)
        u = (xx - x0) * ct + (yy - y0) * s_
        v = -(xx - x0) * s_ + (yy - y0) * ct
        return a * np.exp(-0.5 * ((u / sa) ** 2 + (v / sb) ** 2)) + b

    q0 = [c.max(), 0, 0, 2.3, 2.3, 0, 0]
    try:
        r = least_squares(lambda q: (model(q) - c).ravel(), q0,
                          bounds=([0, -3, -3, 0.5, 0.5, -np.pi, -np.inf], [np.inf, 3, 3, 10, 10, np.pi, np.inf]))
        sa, sb = sorted([abs(r.x[3]), abs(r.x[4])], reverse=True)
        return 2.3548 * sa, 2.3548 * sb
    except Exception:
        return np.nan, np.nan


def gauss_fit(st):
    """Elliptical Gaussian fit on the central 21x21. Returns (major FWHM, minor FWHM, angle of the major axis)."""
    c = st[HALF - 10:HALF + 11, HALF - 10:HALF + 11]
    yy, xx = np.mgrid[-10:11, -10:11]

    def model(q):
        a, x0, y0, sa, sb, th, b = q
        ct, s_ = np.cos(th), np.sin(th)
        u = (xx - x0) * ct + (yy - y0) * s_
        v = -(xx - x0) * s_ + (yy - y0) * ct
        return a * np.exp(-0.5 * ((u / sa) ** 2 + (v / sb) ** 2)) + b

    try:
        r = least_squares(lambda q: (model(q) - c).ravel(), [c.max(), 0, 0, 2.5, 2.0, 0.3, 0],
                          bounds=([0, -3, -3, 0.5, 0.5, -np.pi, -np.inf], [np.inf, 3, 3, 10, 10, np.pi, np.inf]))
        _, _, _, sa, sb, th, _ = r.x
        if sb > sa:
            sa, sb, th = sb, sa, th + np.pi / 2
        return 2.3548 * sa, 2.3548 * sb, float(np.mod(th, np.pi))
    except Exception:
        return np.nan, np.nan, np.nan


def ring_depth(p):
    """Most negative azimuthal mean between r = 4 and 12 px, relative to the peak (0 = no dark ring)."""
    rb = np.round(_RR).astype(int)
    prof = ndi.mean(p, rb, np.arange(rb.max() + 1))
    return float(min(0.0, np.min(prof[4:13]) / p.max()))


def aperture_flux(L, xs, ys, r=None, ann=None):
    """Annulus-subtracted aperture sums at fixed positions."""
    from skybg.phot import measure
    r = r or P.ap_r
    ann = ann or P.ap_ann
    if len(xs) == 0:
        return np.zeros(0)
    loc, _ = measure(L, np.asarray(ys, float), np.asarray(xs, float), r_ap=r, annulus=ann)
    return loc
