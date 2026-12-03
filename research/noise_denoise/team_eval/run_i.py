"""Their run.py per-frame work (B = none, I from their I_METHODS), plus a symmetric false-alarm catalogue.

GraXpert clips its input to [0, 1] and works in log space, so -Y cannot be fed to it. The symmetric inverted frame
is the frame mirrored about its own smooth sky, per channel:
    Y- = max(2 B - Y, B - 5 sigma),   B = coarse_bkg(Y_c), sigma = noise_sigma(Y_c)
Noise dips of Y become peaks of Y- and the sky level is kept, so a positive-domain method sees a frame like Y.
The floor only touches pixels more than 5 sigma above the sky (stars, which the false-alarm test excludes anyway).
For a linear method D(Y-) = 2 D(B) - D(Y), i.e. -D(Y) up to a smooth background, so for raw and Wiener the
"negsym" catalogue should give the same threshold as their "neg" one (check). GraXpert runs on Y- with the psfsize
measured on Y, the same setting as D(Y).

negsym scores are rescaled to the sigma_n of lum(D(Y)), as in run_n.py.

usage: python run_i.py --split test --I none,wglob,gxdec,gxflux --run gx72 --workers 2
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

import cv2
import numpy as np
import pandas as pd

from syseval.config import OUT, SPLITS, P
from syseval.frames import load_frame
from syseval.stars import lum, psf_star_list, stamps, gauss_fwhm, aperture_flux, build_psf
from syseval.inject import make_injection
from syseval.detect import dao_detect, noise_sigma
from syseval.modules import get_I
from syseval import gxdec
from skybg.core import star_mask, coarse_bkg
import run as TR


def mirror(img):
    out = np.empty_like(img)
    for c in range(img.shape[2]):
        x = img[..., c]
        B, s = coarse_bkg(x), noise_sigma(x)
        out[..., c] = np.maximum(2 * B - x, B - 5 * s)
    return out.astype(np.float32)


def apply_mirror(i, Ym, psfsize):
    """The I method on the mirrored frame; GraXpert with the psfsize measured on Y."""
    name, _, arg = i.partition("@")
    if name in ("gxdec", "gxflux"):
        strength = float(arg) if (arg and name == "gxdec") else P.gxdec_strength
        D = gxdec.deconvolve(np.clip(Ym, 0.0, 1.0), strength, psfsize)
        if name == "gxdec":
            return D
        R = Ym - D
        return (D + np.stack([cv2.GaussianBlur(R[..., c], (0, 0), 2.0) for c in range(3)], -1)).astype(np.float32)
    return get_I(i)(Ym, {})


def run_frame(fid, I, run):
    t0 = time.time()
    d = OUT / "runs" / run / "frames" / fid
    mpath, fpath = d / "measurements.csv", d / "inj_flux.csv"
    old_rows = pd.read_csv(mpath) if mpath.exists() else pd.DataFrame(columns=["cfg"])
    old_flux = pd.read_csv(fpath) if fpath.exists() else pd.DataFrame()
    todo = [i for i in I if f"none+{i}" not in set(old_rows.cfg)]
    if not todo:
        return fid, 0.0
    fr = load_frame(fid)
    raw = fr["img"]
    H, W = raw.shape[:2]
    ctx0 = {"origin": fr["origin"], "fid": fid}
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
    Ym = mirror(raw)
    rows, inj_flux = [], {}
    for i in todo:
        t = time.time()
        ctx_b = dict(ctx0)
        fn = get_I(i)
        Ib, Ii = fn(raw, ctx_b), fn(inj, dict(ctx0))
        psfsize = ctx_b.get("log", {}).get("psfsize", P.fwhm_phone)
        Im = apply_mirror(i, Ym, psfsize)
        ti = (time.time() - t) / 3
        cfg = f"none+{i}"
        Lb, Li, Lm = lum(Ib), lum(Ii), lum(Im)
        sx, sy, _ = psf_star_list(Ib)
        sst, _ = stamps(Lb, sx, sy)
        fa = gauss_fwhm(build_psf(sst)) if len(sst) >= 3 else (P.dao_fwhm, P.dao_fwhm)
        f_auto = float(np.clip(np.sqrt(fa[0] * fa[1]), 1.5, 12.0))
        dao_detect(Lb, fwhm=f_auto).to_csv(d / f"{cfg}__base_a.csv", index=False)
        dao_detect(Lb, negative=True, fwhm=f_auto).to_csv(d / f"{cfg}__neg_a.csv", index=False)
        dao_detect(Li, fwhm=f_auto).to_csv(d / f"{cfg}__inj_a.csv", index=False)
        ns = dao_detect(Lm, fwhm=f_auto)
        ns["score"] = ns["score"] * noise_sigma(Lm) / noise_sigma(Lb)
        ns.to_csv(d / f"{cfg}__negsym_a.csv", index=False)
        inj_flux[cfg] = aperture_flux(Li - Lb, tab.x.values[single], tab.y.values[single])
        rows.append(dict(fid=fid, cfg=cfg, B="none", I=i, t_B=0.0, t_I=ti, n_psf_stars=len(xs), fwhm_auto=f_auto,
                         bg_flat=TR.background_flatness(Lb, mask), log=json.dumps(ctx_b.get("log", {}), default=str),
                         sigma_n=noise_sigma(Lb), **TR.star_metrics(Lb, xs, ys, f_raw)))
        print(f"  {fid} {cfg} ({time.time() - t0:.0f}s)", flush=True)
        pd.concat([old_rows, pd.DataFrame(rows)], ignore_index=True).to_csv(mpath, index=False)
        pd.concat([old_flux, pd.DataFrame(inj_flux)], axis=1).to_csv(fpath, index=False)
    return fid, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    ap.add_argument("--frames", default="")
    ap.add_argument("--I", default="none,wglob,gxdec,gxflux")
    ap.add_argument("--run", default="gx72")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    frames = a.frames.split(",") if a.frames else [f for s in a.split.split(",") for f in SPLITS[s]]
    I = a.I.split(",")
    print(f"{len(frames)} frames x {len(I)} configs -> {OUT / 'runs' / a.run}", flush=True)
    if a.workers <= 1:
        for f in frames:
            print(f, run_frame(f, I, a.run), flush=True)
        return
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for fid, sec in ex.map(run_frame, frames, [I] * len(frames), [a.run] * len(frames)):
            print(f"{fid}: {sec:.0f}s", flush=True)


if __name__ == "__main__":
    main()
