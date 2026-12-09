"""Stand-in for skybg.phot.measure: annulus-median-subtracted circular aperture sums at (y, x)."""
import numpy as np


def measure(L, ys, xs, r_ap=10.0, annulus=(13.0, 17.0)):
    H, W = L.shape
    R = int(np.ceil(annulus[1])) + 1
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    out = np.full(len(xs), np.nan)
    for k, (y, x) in enumerate(zip(ys, xs)):
        iy, ix = int(round(y)), int(round(x))
        if iy - R < 0 or ix - R < 0 or iy + R >= H or ix + R >= W:
            continue
        s = L[iy - R:iy + R + 1, ix - R:ix + R + 1].astype(np.float64)
        rr = np.hypot(yy - (y - iy), xx - (x - ix))
        ann = s[(rr >= annulus[0]) & (rr <= annulus[1])]
        out[k] = (s[rr <= r_ap] - np.median(ann)).sum()
    return out, None
