"""Aperture photometry at known positions."""
import numpy as np


def _offsets(r_in, r_out):
    R = int(np.ceil(r_out))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    sel = (rr >= r_in) & (rr <= r_out) if r_in > 0 else rr <= r_out
    return yy[sel], xx[sel]


def measure(img, ys, xs, r_ap=6.0, annulus=(10.0, 16.0)):
    """Returns (flux with local annulus subtracted, raw aperture sum)."""
    ay, ax = _offsets(0, r_ap)
    by, bx = _offsets(*annulus)
    iy = np.round(ys).astype(int); ix = np.round(xs).astype(int)
    ap = img[iy[:, None] + ay[None], ix[:, None] + ax[None]]
    an = img[iy[:, None] + by[None], ix[:, None] + bx[None]]
    raw = ap.sum(1)
    loc = raw - np.median(an, 1) * ay.size
    return loc, raw


def pick_stars(cat, H, W, fmin=0.012, fmax=0.5, border=24, isolation=16):
    """Measurable (aperture SNR > ~30), not too bright, away from borders, no comparable neighbour."""
    y, x, F = cat.T
    ok = (F > fmin) & (F < fmax) & (y > border) & (y < H - border) & (x > border) & (x < W - border)
    idx = np.nonzero(ok)[0]
    keep = []
    for i in idx:
        d = np.hypot(y - y[i], x - x[i])
        near = (d < isolation) & (d > 0) & (F > 0.05 * F[i])
        if not near.any():
            keep.append(i)
    return np.array(keep, int)
