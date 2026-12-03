"""Canon truth star lists on the phone grid, for the real-star (T1-real) and real-pair (T2-real) checks.

Canon R5 II, 50 mm, 2.5 s, ISO 100, resampled onto the phone grid. Uses target_noisy.tiff (decoded, NOT denoised):
target.tiff is cleaned with a positive multiresolution support, which keeps positive noise peaks and removes negative
ones, so an inverted-image false-alarm estimate is not valid on it. Used only as truth for WHERE real stars are; false
alarms of the phone detector are still counted on the inverted phone image, as in the main protocol.

Per frame: DAOStarFinder on the Canon image (fwhm measured on Canon stars), positive and inverted, inside the valid
mask (eroded 16 px). The Canon truth threshold is the lowest score at which Canon's own inverted detections far from
Canon stars stay within 1 per MP (the same rule as for the phone). For every truth star the phone SNR is measured
on the raw phone frame with the same matched filter that defines the injected-star SNR (stars.find_peaks), so the
real stars can be binned on the same SNR scale as T1.

usage: uv run python analysis/canon_truth.py      -> out/canon/<fid>.csv, out/canon/summary.json
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import tifffile
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syseval.config import DATA, OUT, P
from syseval.detect import dao_detect
from syseval.frames import load_frame, _meta
from syseval.stars import lum, psf_star_list, stamps, build_psf, gauss_fwhm, mad_sigma
from skybg.core import coarse_bkg

# frames with a decoded, undenoised Canon image (target_noisy.tiff) and untrailed Canon stars (IMG_4122: trailed)
FRAMES = {"test": ["IMG_4119", "IMG_4120", "IMG_4121", "IMG_4127", "IMG_4130", "IMG_4131", "IMG_4135", "IMG_4144"],
          "val": ["IMG_4109", "IMG_4114", "IMG_4115", "IMG_4117"]}
OUTD = OUT / "canon"


def phone_snr(L, xy):
    """Matched-filter SNR (same definition as the injected stars) at given positions, max within +-1 px."""
    R = L - coarse_bkg(L)
    F = cv2.GaussianBlur(R, (0, 0), P.fwhm_phone / 2.3548)
    sig = mad_sigma(F[::3, ::3])
    Fm = ndi.maximum_filter(F, size=3)
    xi = np.clip(np.round(xy[:, 0]).astype(int), 0, L.shape[1] - 1)
    yi = np.clip(np.round(xy[:, 1]).astype(int), 0, L.shape[0] - 1)
    return Fm[yi, xi] / sig


def main():
    OUTD.mkdir(parents=True, exist_ok=True)
    cats, info = {}, {}
    for split, fids in FRAMES.items():
        for fid in fids:
            pid = _meta()[fid]["pair_id"]
            C = tifffile.imread(DATA / pid / "target_noisy.tiff").astype(np.float32)
            ph = load_frame(fid)["img"]
            assert C.shape == ph.shape, (fid, C.shape, ph.shape)
            foot = ~(C == 0).all(-1)                     # Canon footprint (zero outside it)
            mpath = DATA / pid / "valid_mask.png"
            vm = foot & (cv2.imread(str(mpath), 0) > 0) if mpath.exists() else foot
            vm = ndi.binary_erosion(vm, iterations=16)
            Lc = lum(np.nan_to_num(C))
            sat0 = P.sat_level
            P.sat_level = 0.5 * float(C.max())              # Canon clips near its maximum (~0.43): avoid flat-topped stars
            try:
                xs, ys, _ = psf_star_list(np.nan_to_num(C), fwhm=2.5)
            finally:
                P.sat_level = sat0
            st, _ = stamps(Lc, xs, ys)
            fw = gauss_fwhm(build_psf(st))
            fwc = float(np.sqrt(fw[0] * fw[1]))
            pos = dao_detect(Lc, fwhm=fwc)
            neg = dao_detect(Lc, negative=True, fwhm=fwc)
            inside = lambda d: d[vm[np.clip(np.round(d.y).astype(int), 0, vm.shape[0] - 1),
                                   np.clip(np.round(d.x).astype(int), 0, vm.shape[1] - 1)]]
            pos, neg = inside(pos), inside(neg)
            cats[fid] = (pos, neg, vm.sum() / 1e6, lum(ph), split)
            info[fid] = dict(split=split, canon_fwhm=fwc, valid_mp=float(vm.sum() / 1e6), n_pos=len(pos), n_neg=len(neg))
            print(fid, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in info[fid].items()}, flush=True)
    # Canon truth threshold: Canon inverted detections far (> 30 px) from Canon stars >= 30 within 1 per MP, pooled
    far = []
    for fid, (pos, neg, mp, _, _) in cats.items():
        st = pos[pos.score >= 30][["x", "y"]].values
        d, _ = cKDTree(st).query(neg[["x", "y"]].values) if len(st) and len(neg) else (np.full(len(neg), 1e9), None)
        far.append(neg.score.values[d > P.fa_star_radius])
    far = np.sort(np.concatenate(far))[::-1]
    area = sum(v[2] for v in cats.values())
    n_allowed = int(np.floor(P.fa_budget * area))
    t_c = float(far[n_allowed]) + 1e-9 if len(far) > n_allowed else P.det_low
    print(f"Canon truth threshold {t_c:.2f} sigma_n (Canon inverted far detections <= {n_allowed} in {area:.1f} MP)")
    for fid, (pos, neg, mp, Lp, split) in cats.items():
        t = pos[pos.score >= t_c].reset_index(drop=True)
        xy = t[["x", "y"]].values
        tree = cKDTree(xy)
        nn = tree.query(xy, k=2)[0][:, 1] if len(xy) > 1 else np.full(len(xy), 1e9)
        allc = cKDTree(pos[["x", "y"]].values)       # every Canon detection, also below truth threshold
        n_any8 = np.array([len(v) - 1 for v in allc.query_ball_point(xy, 8.0)])
        t["canon_score"] = t.score
        t["phone_snr"] = phone_snr(Lp, xy)
        t["nn_truth"] = nn
        t["n_any_8px"] = n_any8
        t[["x", "y", "canon_score", "phone_snr", "nn_truth", "n_any_8px"]].to_csv(OUTD / f"{fid}.csv", index=False)
        info[fid].update(n_truth=len(t))
    json.dump(dict(threshold=t_c, frames=info), open(OUTD / "summary.json", "w"), indent=1)


if __name__ == "__main__":
    main()
