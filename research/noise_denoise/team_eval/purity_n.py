"""False detections on the REAL frame, with the Canon as truth (no inverted image involved).

A phone detection on D(Y) is "unconfirmed" if no Canon detection with score >= c lies within 3 px. Counted, like the
false alarm rule, only far (> 30 px) from raw phone stars >= 10 sigma_n and inside the Canon valid mask. Completeness
is the E2 measure: isolated Canon truth stars at phone SNR 2-10 that are found.

This checks the false alarm rule without assuming anything about sign symmetry:
  (1) at each method's equal-false-alarm threshold, are the unconfirmed detections per MP equal?
  (2) sweeping the threshold: unconfirmed per MP at equal completeness, and stars found at equal unconfirmed rate.

Result (see README): the Canon (2.5 s, ISO 100) is shallower than the phone near the phone threshold, so most
threshold-level phone detections have no Canon catalogue star. The stack below shows they still carry Canon flux,
i.e. they are real. The Canon can therefore confirm stars (E2) but cannot label a phone detection false.

usage: python purity_n.py --canon            build the Canon catalogue + SNR map cache (out/canon_full), once
       python purity_n.py --run noise72      -> <run>/purity.csv, prints the table
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
TEAM = HERE.parent.parent / "downstream_eval"
sys.path.insert(0, str(TEAM)); sys.path.insert(0, str(TEAM / "analysis"))

import cv2
import numpy as np
import pandas as pd
import tifffile
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from syseval.config import DATA, OUT, P

CAN, FULL = OUT / "canon", OUT / "canon_full"
FRAMES = ["IMG_4119", "IMG_4120", "IMG_4121", "IMG_4127", "IMG_4130", "IMG_4131", "IMG_4135", "IMG_4144"]
MATCH_R, ISO_R = 3.0, 10.0


def canon_one(fid):
    """Same steps as analysis/canon_truth.py; keeps every Canon detection >= 4 sigma_n and the valid mask."""
    from syseval.detect import dao_detect
    from syseval.frames import _meta
    from syseval.stars import lum, psf_star_list, stamps, build_psf, gauss_fwhm
    pid = _meta()[fid]["pair_id"]
    C = tifffile.imread(DATA / pid / "target_noisy.tiff").astype(np.float32)
    foot = ~(C == 0).all(-1)
    mpath = DATA / pid / "valid_mask.png"
    vm = foot & (cv2.imread(str(mpath), 0) > 0) if mpath.exists() else foot
    vm = ndi.binary_erosion(vm, iterations=16)
    Lc = lum(np.nan_to_num(C))
    sat0 = P.sat_level
    P.sat_level = 0.5 * float(C.max())
    try:
        xs, ys, _ = psf_star_list(np.nan_to_num(C), fwhm=2.5)
    finally:
        P.sat_level = sat0
    st, _ = stamps(Lc, xs, ys)
    fw = gauss_fwhm(build_psf(st))
    pos = dao_detect(Lc, fwhm=float(np.sqrt(fw[0] * fw[1])))
    pos = pos[vm[np.clip(np.round(pos.y).astype(int), 0, vm.shape[0] - 1),
                 np.clip(np.round(pos.x).astype(int), 0, vm.shape[1] - 1)]]
    pos = pos[pos.score >= 4.0][["x", "y", "score"]]
    FULL.mkdir(parents=True, exist_ok=True)
    pos.to_csv(FULL / f"{fid}.csv", index=False)
    cv2.imwrite(str(FULL / f"{fid}_vm.png"), vm.astype(np.uint8) * 255)
    # Canon SNR map for stacking: smoothed to absorb the 1.3 px registration error, local sky removed
    sg = float(np.hypot(max(np.sqrt(fw[0] * fw[1]), 2.5) / 2.3548, 1.3))
    m = foot.astype(np.float32)
    F = cv2.GaussianBlur(Lc * m, (0, 0), sg) / np.maximum(cv2.GaussianBlur(m, (0, 0), sg), 1e-3)
    F -= cv2.GaussianBlur(Lc * m, (0, 0), 20.0) / np.maximum(cv2.GaussianBlur(m, (0, 0), 20.0), 1e-3)
    v = F[vm][::7]
    np.save(FULL / f"{fid}_snr.npy", (F / (1.4826 * np.median(np.abs(v - np.median(v))))).astype(np.float16))
    return fid, len(pos)


def inside(d, m):
    return m[np.clip(np.round(d.y.values).astype(int), 0, m.shape[0] - 1),
             np.clip(np.round(d.x.values).astype(int), 0, m.shape[1] - 1)]


def frame_sets(run, cfg, f):
    """Far masks and catalogues of one frame."""
    rd = OUT / "runs" / run / "frames"
    vm = cv2.imread(str(FULL / f"{f}_vm.png"), 0) > 0
    raw = pd.read_csv(rd / f / "none+none__base_a.csv")
    st = raw[raw.score >= P.fa_star_score][["x", "y"]].values
    near = np.zeros(vm.shape, bool)
    near[np.clip(np.round(st[:, 1]).astype(int), 0, vm.shape[0] - 1), np.clip(np.round(st[:, 0]).astype(int), 0, vm.shape[1] - 1)] = True
    return vm & (ndi.distance_transform_edt(~near) > P.fa_star_radius)


def at(S, d):
    return S[np.clip(np.round(d.y.values).astype(int), 0, S.shape[0] - 1), np.clip(np.round(d.x.values).astype(int), 0, S.shape[1] - 1)].astype(np.float64)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canon", action="store_true")
    ap.add_argument("--run", default="noise72")
    a = ap.parse_args()
    if a.canon:
        with ProcessPoolExecutor(max_workers=4) as ex:
            for r in ex.map(canon_one, FRAMES):
                print(r, flush=True)
        return
    rdir = OUT / "runs" / a.run
    sym = pd.read_csv(rdir / "summary_negsym.csv").set_index("cfg").thr_eq
    pap = pd.read_csv(rdir / "summary.csv").set_index("cfg").thr_eq
    t_c = json.load(open(CAN / "summary.json"))["threshold"]
    cfgs = list(sym.index)
    acc = {c: {k: [] for k in ("sym", "pap", "marg", "neg", "all")} for c in cfgs}
    area, rnd = 0.0, []
    rng = np.random.default_rng(253)
    for f in FRAMES:
        far = frame_sets(a.run, None, f)
        area += far.sum() / 1e6
        S = np.load(FULL / f"{f}_snr.npy")
        can = pd.read_csv(FULL / f"{f}.csv")
        tr = cKDTree(can[can.score >= t_c][["x", "y"]].values)
        yy, xx = np.nonzero(far)
        k = rng.choice(len(yy), 20000, replace=False)
        rnd.append(S[yy[k], xx[k]].astype(np.float64))
        for c in cfgs:
            d = pd.read_csv(rdir / "frames" / f / f"{c}__base_a.csv")
            d = d[inside(d, far)]
            d = d.assign(canon=at(S, d), cat=tr.query(d[["x", "y"]].values)[0] <= MATCH_R)
            acc[c]["all"].append(d[["score", "canon"]])
            acc[c]["sym"].append(d[d.score >= sym[c]])
            acc[c]["pap"].append(d[d.score >= pap[c]])
            acc[c]["marg"].append(d[(d.score >= pap[c]) & (d.score < sym[c])])
            n = pd.read_csv(rdir / "frames" / f / f"{c}__negsym_a.csv")
            n = n[inside(n, far)]
            n = n[n.score >= np.percentile(n.score, 99) if len(n) > 200 else n.score >= 0]     # the strongest false peaks
            acc[c]["neg"].append(n.assign(canon=at(S, n)))
    rnd = np.concatenate(rnd)
    print(f"run {a.run}: far area {area:.1f} MP on {len(FRAMES)} frames; Canon SNR at random far positions: mean {rnd.mean():+.3f}, "
          f"P95 {np.percentile(rnd, 95):.2f}")
    p95 = np.percentile(rnd, 95)
    rows = []
    for c in cfgs:
        r = dict(cfg=c)
        for k in ("sym", "pap", "marg", "neg"):
            d = pd.concat(acc[c][k])
            r[f"n_{k}"] = len(d) / area
            if k != "neg":
                u = d[~d.cat]                      # detections with no Canon catalogue star
                r[f"cat_{k}"] = float(d.cat.mean()) if len(d) else np.nan
                r[f"stack_{k}"] = float(u.canon.mean()) if len(u) else np.nan
                r[f"se_{k}"] = float(u.canon.std() / np.sqrt(len(u))) if len(u) > 1 else np.nan
                r[f"gt95_{k}"] = float((u.canon > p95).mean()) if len(u) else np.nan
            else:
                r["stack_neg"] = float(d.canon.mean()); r["se_neg"] = float(d.canon.std() / np.sqrt(len(d)))
                r["gt95_neg"] = float((d.canon > p95).mean())
        rows.append(r)
    T = pd.DataFrame(rows)
    T.to_csv(rdir / "purity.csv", index=False)
    # Canon-supported fraction of the strongest N detections per MP (equal numbers, so no threshold rule enters).
    # supported = Canon SNR at the position above the 95th percentile of random positions (5% by chance).
    top = []
    for c in cfgs:
        d = pd.concat(acc[c]["all"]).sort_values("score", ascending=False)
        for n_mp in (25, 50, 100, 150, 200):
            k = int(round(n_mp * area))
            if len(d) >= k:
                g = float((d.canon.values[:k] > p95).mean())
                top.append(dict(cfg=c, n_per_mp=n_mp, supported=g, real_min=(g - 0.05) / 0.95, stack=float(d.canon.values[:k].mean())))
    Q = pd.DataFrame(top)
    Q.to_csv(rdir / "purity_topn.csv", index=False)
    print(Q.pivot(index="cfg", columns="n_per_mp", values="supported").round(2).to_string())
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
    print(T.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
