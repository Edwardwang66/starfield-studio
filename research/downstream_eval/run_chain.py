"""Combined artifacts: run the chain B -> N -> I on the test frames (same protocol as run.py).

Configs "<B>+<step>.<step>": steps run in the order written. N from ../noise_denoise/denoisers/protocol.py,
B and I from syseval/modules.py. Catalogues per config (scored by report.py):
  base_a: chain(Y)   neg_a: -chain(Y)   inj_a: chain(Y + injected)   negsym_a: chain(mirrored Y)

usage: uv run python run_chain.py --split test --run chain --workers 4
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the chain run used the stand-in background helpers (P+R re-implemented); see research/skybg_standin
os.environ.setdefault("SKYBG_REPRO", str(HERE.parent / "skybg_standin"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "noise_denoise" / "denoisers"))

import cv2
import numpy as np
import pandas as pd

from syseval.config import OUT, SPLITS, P
from syseval.frames import load_frame
from syseval.stars import lum, psf_star_list, stamps, gauss_fwhm, aperture_flux, build_psf
from syseval.inject import make_injection
from syseval.detect import dao_detect, noise_sigma
from syseval.modules import B_METHODS, I_METHODS, get_I
from syseval import gxdec
from skybg.core import star_mask, coarse_bkg
import run as TR

DEFAULT_CFGS = "none+none,pr+none,pr+starlet_k4,pr+starlet_k4.gxflux,pr+gxflux"
N_PREFIX = ("starlet", "starletw", "gauss", "cnn", "cnnflux")


def is_N(step):
    return step.split("_")[0] in N_PREFIX


# N
def apply_N(name, img):
    """Denoise luminance; add the change to every channel (as run_n.py)."""
    import protocol as MP
    L = lum(img)
    cfg = MP.parse_cfg(name)
    mask = np.ones(L.shape, bool)
    z = {"sn": MP.pixel_noise(L, mask), "fwhm_raw": P.fwhm_phone}
    D = MP.apply_method(cfg, L.astype(np.float32), mask, z).astype(np.float32)
    return (img + (D - L)[..., None]).astype(np.float32)


# symmetric inverted frame (as run_i.py)
def mirror(img):
    out = np.empty_like(img)
    for c in range(img.shape[2]):
        x = img[..., c]
        B, s = coarse_bkg(x), noise_sigma(x)
        out[..., c] = np.maximum(2 * B - x, B - 5 * s)
    return out.astype(np.float32)


def apply_I(step, X, ctx, psfsize=None):
    """I step; on the mirrored frame GraXpert uses the psfsize measured on Y."""
    name, _, arg = step.partition("@")
    if psfsize is not None and name in ("gxdec", "gxflux"):
        D = gxdec.deconvolve(np.clip(X, 0.0, 1.0), P.gxdec_strength, psfsize)
        if name == "gxdec":
            return D
        sigma = float(arg) if arg else 2.0
        R = X - D
        return (D + np.stack([cv2.GaussianBlur(R[..., c], (0, 0), sigma) for c in range(3)], -1)).astype(np.float32)
    return get_I(step)(X, ctx)


class Chain:
    """Run configs on one image, caching shared prefixes."""

    def __init__(self, img, ctx0, psfsize_from=None):
        self.img, self.ctx0, self.cache, self.logs = img, ctx0, {}, {}
        self.psfsize_from = psfsize_from  # mirrored frame only

    def run(self, cfg):
        b, _, rest = cfg.partition("+")
        steps = [] if rest in ("", "none") else rest.split(".")
        key = b
        if key not in self.cache:
            self.cache[key] = B_METHODS[b](self.img, dict(self.ctx0))
        X = self.cache[key]
        for s in steps:
            nkey = key + "." + s
            if nkey not in self.cache:
                if is_N(s):
                    self.cache[nkey] = apply_N(s, X)
                else:
                    ctx = dict(self.ctx0)
                    ps = None if self.psfsize_from is None else self.psfsize_from.get(nkey, P.fwhm_phone)
                    self.cache[nkey] = apply_I(s, X, ctx, ps)
                    self.logs[nkey] = ctx.get("log", {})
            key, X = nkey, self.cache[nkey]
        return X

    def psfsizes(self):
        return {k: v.get("psfsize", P.fwhm_phone) for k, v in self.logs.items()}

    def log(self, cfg):
        b, _, rest = cfg.partition("+")
        key = b if rest in ("", "none") else b + "." + rest
        return self.logs.get(key, {})


def run_frame(fid, cfgs, run):
    t0 = time.time()
    d = OUT / "runs" / run / "frames" / fid
    mpath, fpath = d / "measurements.csv", d / "inj_flux.csv"
    old_rows = pd.read_csv(mpath) if mpath.exists() else pd.DataFrame(columns=["cfg"])
    old_flux = pd.read_csv(fpath) if fpath.exists() else pd.DataFrame()
    todo = [c for c in cfgs if c not in set(old_rows.cfg)]
    if not todo:
        return fid, 0.0  # resume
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

    cb, ci, cm = Chain(raw, ctx0), Chain(inj, ctx0), Chain(mirror(raw), ctx0, psfsize_from={})
    rows, inj_flux = [], {}
    for cfg in todo:
        t = time.time()
        Ib, Ii = cb.run(cfg), ci.run(cfg)
        cm.psfsize_from = cb.psfsizes()
        Im = cm.run(cfg)
        tc = (time.time() - t) / 3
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
        b, _, rest = cfg.partition("+")
        rows.append(dict(fid=fid, cfg=cfg, B=b, I=rest, t_B=0.0, t_I=tc, n_psf_stars=len(xs), fwhm_auto=f_auto,
                         bg_flat=TR.background_flatness(Lb, mask), log=json.dumps(cb.log(cfg), default=str),
                         sigma_n=noise_sigma(Lb), **TR.star_metrics(Lb, xs, ys, f_raw)))
        print(f"  {fid} {cfg} ({time.time() - t0:.0f}s)", flush=True)
        pd.concat([old_rows, pd.DataFrame(rows)], ignore_index=True).to_csv(mpath, index=False)
        pd.concat([old_flux, pd.DataFrame(inj_flux)], axis=1).to_csv(fpath, index=False)
    return fid, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    ap.add_argument("--frames", default="", help="comma list like IMG_4120 (overrides --split)")
    ap.add_argument("--cfgs", default=DEFAULT_CFGS)
    ap.add_argument("--run", default="chain")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    frames = a.frames.split(",") if a.frames else [f for s in a.split.split(",") for f in SPLITS[s]]
    cfgs = a.cfgs.split(",")
    for c in cfgs:
        b, _, rest = c.partition("+")
        steps = [] if rest in ("", "none") else rest.split(".")
        bad = [b] if b not in B_METHODS else []
        bad += [s for s in steps if not is_N(s) and s.partition("@")[0] not in I_METHODS]
        if bad:
            ap.error(f"unknown step(s) {bad} in {c}")
    print(f"{len(frames)} frames x {len(cfgs)} configs -> {OUT / 'runs' / a.run}", flush=True)
    if a.workers <= 1:
        for f in frames:
            print(f, run_frame(f, cfgs, a.run), flush=True)
        return
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        n = len(frames)
        for fid, sec in ex.map(run_frame, frames, [cfgs] * n, [a.run] * n):
            print(f"{fid}: {sec:.0f}s", flush=True)


if __name__ == "__main__":
    main()
