"""Injection of known stars into the RAW phone frame, before any restoration.

Three kinds of injection sites, all placed in one image:
  single  : T1 faint stars, 6 SNR bins x 20
  pair    : T2 close pairs, separations 3-12 px x ratios 1:1 and 1:3, primary SNR 30
  control : T2 single stars with the summed flux of a pair (false-split check)
Injected PSF = mean of the nearest bright isolated real stars (empirical, spatially varying, not the model any
restoration method uses). Flux is set through the matched-filter SNR on the raw frame, measured the same way
find_peaks does (Gaussian filter k of FWHM 5.4 px, robust sigma of the filtered image, so correlated ProRAW noise is
included):  SNR = F * sum(p * k) / sigma_mf  ->  F = SNR * sigma_mf / sum(p * k).
Photon noise of the added stars is not simulated (faint stars are sky-noise limited)."""
import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from .config import P
from .stars import lum, find_peaks, psf_star_list, stamps, clean_psf, aperture_flux, HALF, _RR


def _sites(rng, n, H, W, avoid, bright, extra_r):
    placed = []
    tries = 0
    while len(placed) < n and tries < 400000:
        tries += 1
        x = rng.uniform(P.inj_margin, W - P.inj_margin)
        y = rng.uniform(P.inj_margin, H - P.inj_margin)
        if avoid.query_ball_point([x, y], P.inj_avoid + extra_r):
            continue
        if bright.query_ball_point([x, y], P.inj_sep):
            continue
        if placed and cKDTree(np.array(placed)).query_ball_point([x, y], P.inj_sep):
            continue
        placed.append((x, y))
    return placed


def make_injection(img, seed):
    rng = np.random.default_rng(seed)
    L = lum(img)
    H, W = L.shape
    pk = find_peaks(L, P.fwhm_phone, 3.0)
    sigma_mf = pk["sigma_mf"]
    kern = np.exp(-0.5 * (_RR / (P.fwhm_phone / 2.3548)) ** 2)
    kern /= kern.sum()
    xs, ys, _ = psf_star_list(img)
    st, keep = stamps(L, xs, ys)
    xs, ys = xs[keep], ys[keep]
    st = np.where(_RR[None] > 12, 0.0, st)
    lf = aperture_flux(L, xs, ys)
    cw = np.array([np.median(aperture_flux(img[..., c], xs, ys) / lf) for c in range(img.shape[2])])
    cw = cw / cw.mean()
    donors = cKDTree(np.c_[xs, ys])
    avoid = cKDTree(np.c_[pk["x"], pk["y"]])
    bright = cKDTree(np.c_[xs, ys])

    # what goes where: (kind, snr, sep, ratio)
    jobs = [("single", s, 0.0, 0.0) for s in np.repeat(P.inj_snr, P.inj_per_bin)]
    jobs += [("pair", P.pair_snr, s, r) for s in P.pair_seps for r in P.pair_ratios for _ in range(P.pair_per)]
    jobs += [("control", P.pair_snr * (1 + r), 0.0, r) for r in P.pair_ratios for _ in range(P.control_n // len(P.pair_ratios))]
    order = rng.permutation(len(jobs))
    sites = _sites(rng, len(jobs), H, W, avoid, bright, extra_r=max(P.pair_seps) / 2)
    out = img.copy()
    rows = []

    def add(x, y, p, F):
        ix, iy = int(np.floor(x)), int(np.floor(y))
        ps = ndi.shift(p, (y - iy, x - ix), order=3, mode="constant")
        sl = (slice(iy - HALF, iy + HALF + 1), slice(ix - HALF, ix + HALF + 1))
        for c in range(img.shape[2]):
            out[sl + (c,)] += (F * cw[c] * ps).astype(np.float32)

    for pid, (k, (x, y)) in enumerate(zip(order, sites)):
        kind, snr, sep, ratio = jobs[k]
        _, idx = donors.query([x, y], k=min(P.inj_donors, len(xs)))
        p = clean_psf(st[np.atleast_1d(idx)].mean(0))
        F1 = snr * sigma_mf / (p * kern).sum()
        base = dict(site=pid, kind=kind, sep=sep, ratio=ratio, sigma_mf=sigma_mf)
        if kind != "pair":
            add(x, y, p, F1)
            rows.append(dict(base, x=x, y=y, comp=0, snr=snr, flux=F1))
        else:
            th = rng.uniform(0, np.pi)
            dx, dy = 0.5 * sep * np.cos(th), 0.5 * sep * np.sin(th)
            add(x - dx, y - dy, p, F1)
            add(x + dx, y + dy, p, F1 * ratio)
            rows.append(dict(base, x=x - dx, y=y - dy, comp=0, snr=snr, flux=F1))
            rows.append(dict(base, x=x + dx, y=y + dy, comp=1, snr=snr * ratio, flux=F1 * ratio))
    if len(sites) < len(jobs):
        print(f"  warning: only {len(sites)} of {len(jobs)} injection sites fit", flush=True)
    return out, pd.DataFrame(rows)
