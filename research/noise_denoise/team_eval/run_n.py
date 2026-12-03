"""Run the teammates' downstream evaluation (Ke Liu, commit d5be7a0) with the noise module N plugged in.

Same per-frame work as their run.py with B = none and I = none, and N in the I slot of the config name
(cfg = "none+<N>", raw = "none+none"), so their report.py scores it unchanged.
Extra catalogue "negsym": DAOStarFinder on lum(N(-Y)) (denoise the inverted frame), scores rescaled to the
sigma_n of lum(N(Y)), for the symmetric false-alarm rule. Their rule (inverted output, -N(Y)) stays in "neg".

My denoisers work on luminance L; out = img + (D(L) - L) per channel, so lum(out) == D(L) exactly.

usage: python run_n.py --split test --N none,starletw_k5,starlet_k4,cnn_s0 --run noise --workers 3
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent.parent / "downstream_eval"
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
sys.path.insert(0, str(TEAM))
sys.path.insert(0, str(HERE.parent / "denoisers"))

import numpy as np
import pandas as pd

from syseval.config import OUT, SPLITS, P
from syseval.frames import load_frame
from syseval.stars import lum, psf_star_list, stamps, gauss_fwhm, ring_depth, aperture_flux, build_psf
from syseval.inject import make_injection
from syseval.detect import dao_detect, noise_sigma
from skybg.core import star_mask
import run as TR   # their helpers (background_flatness, star_metrics)


def denoise_L(name, L):
    import protocol as MP
    cfg = MP.parse_cfg(name)
    mask = np.ones(L.shape, bool)
    z = {"sn": MP.pixel_noise(L, mask), "fwhm_raw": P.fwhm_phone}
    return MP.apply_method(cfg, L.astype(np.float32), mask, z).astype(np.float32)


def apply_N(name, img):
    if name == "none":
        return img
    L = lum(img)
    return (img + (denoise_L(name, L) - L)[..., None]).astype(np.float32)


def run_frame(fid, N, run):
    t0 = time.time()
    d = OUT / "runs" / run / "frames" / fid
    mpath, fpath = d / "measurements.csv", d / "inj_flux.csv"
    old_rows = pd.read_csv(mpath) if mpath.exists() else pd.DataFrame(columns=["cfg"])
    old_flux = pd.read_csv(fpath) if fpath.exists() else pd.DataFrame()
    todo = [n for n in N if f"none+{n}" not in set(old_rows.cfg)]
    if not todo:
        return fid, 0.0
    fr = load_frame(fid)
    raw = fr["img"]
    H, W = raw.shape[:2]
    d.mkdir(parents=True, exist_ok=True)
    inj, tab = make_injection(raw, P.seed + int(fid[4:8]))
    tab.to_csv(d / "injections.csv", index=False)
    json.dump(dict(origin=fr["origin"], shape=[H, W], source=fr["source"], area_mp=H * W / 1e6), open(d / "frame.json", "w"))
    Lraw = lum(raw)
    mask = star_mask(Lraw, deep=True)
    xs, ys, _ = psf_star_list(raw)
    _, keep = stamps(Lraw, xs, ys)
    xs, ys = xs[keep], ys[keep]
    f_raw = aperture_flux(Lraw, xs, ys)
    single = (tab.kind == "single").values
    rows, inj_flux = [], {}
    for n in todo:
        t = time.time()
        Ib, Ii, In = apply_N(n, raw), apply_N(n, inj), apply_N(n, -raw)
        tn = (time.time() - t) / 3
        cfg = f"none+{n}"
        Lb, Li, Ln = lum(Ib), lum(Ii), lum(In)
        sx, sy, _ = psf_star_list(Ib)
        sst, _ = stamps(Lb, sx, sy)
        fa = gauss_fwhm(build_psf(sst)) if len(sst) >= 3 else (P.dao_fwhm, P.dao_fwhm)
        f_auto = float(np.clip(np.sqrt(fa[0] * fa[1]), 1.5, 12.0))
        dao_detect(Lb, fwhm=f_auto).to_csv(d / f"{cfg}__base_a.csv", index=False)
        dao_detect(Lb, negative=True, fwhm=f_auto).to_csv(d / f"{cfg}__neg_a.csv", index=False)
        dao_detect(Li, fwhm=f_auto).to_csv(d / f"{cfg}__inj_a.csv", index=False)
        ns = dao_detect(Ln, fwhm=f_auto)
        ns["score"] = ns["score"] * noise_sigma(Ln) / noise_sigma(Lb)
        ns.to_csv(d / f"{cfg}__negsym_a.csv", index=False)
        inj_flux[cfg] = aperture_flux(Li - Lb, tab.x.values[single], tab.y.values[single])
        rows.append(dict(fid=fid, cfg=cfg, B="none", I=n, t_B=0.0, t_I=tn, n_psf_stars=len(xs), fwhm_auto=f_auto,
                         bg_flat=TR.background_flatness(Lb, mask), log="{}", sigma_n=noise_sigma(Lb),
                         **TR.star_metrics(Lb, xs, ys, f_raw)))
        print(f"  {fid} {cfg} ({time.time() - t0:.0f}s)", flush=True)
        pd.concat([old_rows, pd.DataFrame(rows)], ignore_index=True).to_csv(mpath, index=False)
        pd.concat([old_flux, pd.DataFrame(inj_flux)], axis=1).to_csv(fpath, index=False)
    return fid, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    ap.add_argument("--frames", default="")
    ap.add_argument("--N", default="none")
    ap.add_argument("--run", default="noise")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    frames = a.frames.split(",") if a.frames else [f for s in a.split.split(",") for f in SPLITS[s]]
    N = a.N.split(",")
    print(f"{len(frames)} frames x {len(N)} noise configs -> {OUT / 'runs' / a.run}", flush=True)
    if a.workers <= 1:
        for f in frames:
            print(f, run_frame(f, N, a.run), flush=True)
        return
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for fid, sec in ex.map(run_frame, frames, [N] * len(frames), [a.run] * len(frames)):
            print(f"{fid}: {sec:.0f}s", flush=True)


if __name__ == "__main__":
    main()
