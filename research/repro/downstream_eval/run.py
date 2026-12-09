"""Run every B -> I configuration on the chosen frames (plan: experiment_plan_background_blur.md).

For each frame: inject single stars (T1), close pairs and controls (T2) into the raw input; run each configuration
on the raw frame ("base") and on the injected frame ("inj"); run DAOStarFinder on base (positive), base (inverted,
false-alarm estimate) and inj; store catalogs and measurements under out/runs/<run>/frames/<fid>/.
Scoring is done by report.py.

usage:  uv run python run.py --split dev,val [--B none,poly2,gx,pr] [--I none,wglob,gxdec,wmap] [--run main] [--workers 2]
        variants: --I wglob@0.001,gxdec@0.25  (k for Wiener, strength for GraXpert)
"""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from syseval.config import OUT, SPLITS, P
from syseval.frames import load_frame
from syseval.stars import lum, psf_star_list, stamps, gauss_fwhm, ring_depth, aperture_flux, build_psf
from syseval.inject import make_injection
from syseval.detect import dao_detect
from syseval.modules import B_METHODS, I_METHODS, get_I
from skybg.core import star_mask, grid_stat


def background_flatness(Lo, mask):
    """P90 - P10 of 12x12 star-masked cell medians, % of the median cell."""
    vals, _, _ = grid_stat(Lo, mask, 12)
    v = vals[np.isfinite(vals)]
    return float(100 * (np.percentile(v, 90) - np.percentile(v, 10)) / np.median(v))


def star_metrics(Lo, xs, ys, f_raw):
    st, _ = stamps(Lo, xs, ys)
    fw = np.array([gauss_fwhm(q) for q in st]) if len(st) else np.full((1, 2), np.nan)
    return dict(star_fwhm_major=float(np.nanmedian(fw[:, 0])), star_fwhm_minor=float(np.nanmedian(fw[:, 1])),
                star_ring=ring_depth(np.median(st, 0)) if len(st) else np.nan,
                star_flux_ratio=float(np.median(aperture_flux(Lo, xs, ys) / f_raw)))


def run_frame(fid, B, I, run):
    t0 = time.time()
    d = OUT / "runs" / run / "frames" / fid
    mpath, fpath = d / "measurements.csv", d / "inj_flux.csv"
    old_rows = pd.read_csv(mpath) if mpath.exists() else pd.DataFrame(columns=["cfg"])
    old_flux = pd.read_csv(fpath) if fpath.exists() else pd.DataFrame()
    todo = [(b, i) for b in B for i in I if f"{b}+{i}" not in set(old_rows.cfg)]
    if not todo:
        return fid, 0.0                                  # resume: every requested configuration is done
    fr = load_frame(fid)
    raw = fr["img"]
    H, W = raw.shape[:2]
    ctx0 = {"origin": fr["origin"], "fid": fid}
    d.mkdir(parents=True, exist_ok=True)
    inj, tab = make_injection(raw, P.seed + int(fid[4:8]))
    tab.to_csv(d / "injections.csv", index=False)
    json.dump(dict(origin=fr["origin"], shape=[H, W], source=fr["source"], area_mp=H * W / 1e6),
              open(d / "frame.json", "w"))
    Lraw = lum(raw)
    mask = star_mask(Lraw, deep=True)
    xs, ys, _ = psf_star_list(raw)
    _, keep = stamps(Lraw, xs, ys)
    xs, ys = xs[keep], ys[keep]
    f_raw = aperture_flux(Lraw, xs, ys)
    single = (tab.kind == "single").values

    rows, inj_flux = [], {}
    for b in dict.fromkeys(b for b, _ in todo):
        t = time.time()
        Bb, Bi = B_METHODS[b](raw, dict(ctx0)), B_METHODS[b](inj, dict(ctx0))
        tb = (time.time() - t) / 2
        for i in [i for bb, i in todo if bb == b]:
            t = time.time()
            ctx_b = dict(ctx0)
            fn = get_I(i)
            Ib, Ii = fn(Bb, ctx_b), fn(Bi, dict(ctx0))
            ti = (time.time() - t) / 2
            cfg = f"{b}+{i}"
            Lb, Li = lum(Ib), lum(Ii)
            # detector protocol "fixed": fwhm 5.4 px for every image; "auto": fwhm measured on this output image
            sx, sy, _ = psf_star_list(Ib)
            sst, _ = stamps(Lb, sx, sy)
            fa = gauss_fwhm(build_psf(sst)) if len(sst) >= 3 else (P.dao_fwhm, P.dao_fwhm)
            f_auto = float(np.clip(np.sqrt(fa[0] * fa[1]), 1.5, 12.0))
            for suf, fw in [(s_, w_) for s_, w_ in (("", None), ("_a", f_auto)) if s_ in P.det_protocols]:
                dao_detect(Lb, fwhm=fw).to_csv(d / f"{cfg}__base{suf}.csv", index=False)
                dao_detect(Lb, negative=True, fwhm=fw).to_csv(d / f"{cfg}__neg{suf}.csv", index=False)
                dao_detect(Li, fwhm=fw).to_csv(d / f"{cfg}__inj{suf}.csv", index=False)
            inj_flux[cfg] = aperture_flux(Li - Lb, tab.x.values[single], tab.y.values[single])
            rows.append(dict(fid=fid, cfg=cfg, B=b, I=i, t_B=tb, t_I=ti, n_psf_stars=len(xs), fwhm_auto=f_auto,
                             bg_flat=background_flatness(Lb, mask),
                             log=json.dumps(ctx_b.get("log", {}), default=str),
                             **star_metrics(Lb, xs, ys, f_raw)))
            print(f"  {fid} {cfg} ({time.time() - t0:.0f}s)", flush=True)
            # save after every configuration, so an interrupted run resumes here
            pd.concat([old_rows, pd.DataFrame(rows)], ignore_index=True).to_csv(mpath, index=False)
            pd.concat([old_flux, pd.DataFrame(inj_flux)], axis=1).to_csv(fpath, index=False)
    return fid, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev,val")
    ap.add_argument("--frames", default="", help="comma list of frame ids like IMG_4096 (overrides --split)")
    ap.add_argument("--B", default="none,poly2,gx,pr")
    ap.add_argument("--I", default="none,wglob,gxdec,wmap")
    ap.add_argument("--run", default="main", help="output name under out/runs/")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    frames = a.frames.split(",") if a.frames else [f for s in a.split.split(",") for f in SPLITS[s]]
    if "test" in a.split.split(",") and not a.frames:
        print("NOTE: running the test split - syseval/config.py must already be frozen.")
    B, I = a.B.split(","), a.I.split(",")
    bad = [m for m in B if m not in B_METHODS] + [m for m in I if m.partition("@")[0] not in I_METHODS]
    if bad:
        ap.error(f"unknown method(s) {bad}")
    print(f"{len(frames)} frames x {len(B) * len(I)} configurations -> out/runs/{a.run}")
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        n = len(frames)
        for fid, sec in ex.map(run_frame, frames, [B] * n, [I] * n, [a.run] * n):
            print(f"{fid}: {sec:.0f}s", flush=True)


if __name__ == "__main__":
    main()
