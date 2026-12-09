"""PSF map for the improved Wiener (wmap).

Same lens, same night, same focus -> the aberration pattern is fixed in SENSOR coordinates. A single frame has too
few clean stars per region, so bright isolated stars of all dev frames are pooled on a 4 x 3 sensor grid and stacked
per zone. Zones with too few stars borrow the mean of their neighbours. At run time the whole map is rescaled to the
frame's own measured FWHM (focus / seeing drift between frames), the shapes are kept.

usage:  uv run python -m syseval.psfmap --build dev --validate val
"""
import argparse
import json

import numpy as np
from scipy import ndimage as ndi

from .config import OUT, SPLITS, P, SENSOR_W, SENSOR_H
from .frames import load_frame
from .stars import lum, psf_star_list, stamps, build_psf, clean_psf, gauss_fwhm, gauss_fit, HALF, _RR

PATH = OUT / "psfmap.npz"
_MAP = None


def zone_of(sx, sy):
    zx = np.clip((np.asarray(sx) / (SENSOR_W / P.psfmap_nx)).astype(int), 0, P.psfmap_nx - 1)
    zy = np.clip((np.asarray(sy) / (SENSOR_H / P.psfmap_ny)).astype(int), 0, P.psfmap_ny - 1)
    return zy, zx


def zone_weights_1d(coord, size, n, feather):
    """Partition of unity over n zones along one axis, smooth over `feather` px around each border. (n, len)."""
    def ss(t):
        t = np.clip(t, 0, 1)
        return t * t * (3 - 2 * t)
    r = [ss((coord - k * size / n) / feather + 0.5) for k in range(1, n)]
    w = [1 - r[0]] + [r[k] - r[k + 1] for k in range(n - 2)] + [r[-1]]
    return np.array(w, np.float32)


def geo_fwhm(psf):
    a, b = gauss_fwhm(psf)
    return float(np.sqrt(a * b))


def scaled(psf, s):
    """Resize a PSF by factor s about its centre (s > 1 = wider), renormalised."""
    if abs(s - 1) < 0.02:
        return psf
    mat = np.eye(2) / s
    off = HALF - mat @ np.array([HALF, HALF])
    return clean_psf(ndi.affine_transform(psf, mat, offset=off, order=3, mode="constant"))


def frame_stars(fid):
    fr = load_frame(fid)
    img = fr["img"]
    ox, oy = fr["origin"]
    xs, ys, _ = psf_star_list(img)
    st, keep = stamps(lum(img), xs, ys)
    return st, xs[keep] + ox, ys[keep] + oy


def build(frames):
    sts, zys, zxs = [], [], []
    for fid in frames:
        st, sx, sy = frame_stars(fid)
        zy, zx = zone_of(sx, sy)
        sts.append(st), zys.append(zy), zxs.append(zx)
        print(f"  {fid}: {len(st)} stars", flush=True)
    st, zy, zx = np.concatenate(sts), np.concatenate(zys), np.concatenate(zxs)
    ny, nx = P.psfmap_ny, P.psfmap_nx
    glob = build_psf(st)
    psfs = np.zeros((ny, nx) + glob.shape)
    counts = np.zeros((ny, nx), int)
    ok = np.zeros((ny, nx), bool)
    for j in range(ny):
        for i in range(nx):
            sel = (zy == j) & (zx == i)
            counts[j, i] = sel.sum()
            if counts[j, i] >= P.psfmap_min_stars:
                psfs[j, i] = build_psf(st[sel])
                ok[j, i] = True
    filled = ok.copy()
    for j in range(ny):
        for i in range(nx):
            if not ok[j, i]:
                nb = [psfs[b, a] for b in range(j - 1, j + 2) for a in range(i - 1, i + 2)
                      if 0 <= b < ny and 0 <= a < nx and ok[b, a]]
                psfs[j, i] = clean_psf(np.mean(nb, 0)) if nb else glob
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(PATH, psfs=psfs, counts=counts, own=ok, glob=glob, fwhm_glob=geo_fwhm(glob), frames=np.array(frames))
    print(f"pooled {len(st)} stars from {len(frames)} frames; global stacked PSF FWHM {gauss_fwhm(glob)}")
    print("zone: stars | FWHM major/minor | axis ratio | major-axis angle (deg)")
    for j in range(ny):
        for i in range(nx):
            a, b, th = gauss_fit(psfs[j, i])
            print(f"  ({j},{i}): {counts[j, i]:4d}{'' if ok[j, i] else ' (borrowed)'} | {a:.2f}/{b:.2f} | {a / b:.2f} | {np.degrees(th):5.1f}")


def load_map():
    global _MAP
    if _MAP is None:
        z = np.load(PATH)
        _MAP = {k: z[k] for k in z.files}
    return _MAP


def map_psf(sx, sy, scale=1.0):
    M = load_map()
    zy, zx = zone_of(sx, sy)
    return scaled(M["psfs"][int(zy), int(zx)], scale)


def validate(frames):
    """Held-out frames: how well do (a) the frame's own stacked PSF and (b) the PSF map predict each star?
    Residual = RMS(star - model) / peak over r <= 8 px; also major-axis angle error for elongated stars."""
    M = load_map()
    res = {"frame_psf": [], "psf_map": []}
    ang = {"frame_psf": [], "psf_map": []}
    rr = _RR <= 8
    for fid in frames:
        st, sx, sy = frame_stars(fid)
        if len(st) < 5:
            continue
        own = build_psf(st)
        s = geo_fwhm(own) / float(M["fwhm_glob"])
        for q, x, y in zip(st, sx, sy):
            a, b, th = gauss_fit(q)
            for name, model in (("frame_psf", own), ("psf_map", map_psf(x, y, s))):
                res[name].append(np.sqrt(np.mean((q - model)[rr] ** 2)) / q.max())
                if a / b > 1.15:
                    _, _, tm = gauss_fit(model)
                    d = abs(th - tm) % np.pi
                    ang[name].append(np.degrees(min(d, np.pi - d)))
    out = {k: dict(n=len(res[k]), resid_median=float(np.median(res[k])), angle_err_median_deg=float(np.median(ang[k])))
           for k in res}
    json.dump(out, open(OUT / "psfmap_validation.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default="dev")
    ap.add_argument("--validate", default="val")
    a = ap.parse_args()
    if a.build:
        build([f for s in a.build.split(",") for f in SPLITS[s]])
    if a.validate:
        validate([f for s in a.validate.split(",") for f in SPLITS[s]])


if __name__ == "__main__":
    main()
