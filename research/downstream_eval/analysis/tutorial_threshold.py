"""Supplementary operating point (added after the val results; label it as post hoc in the report):
DAOStarFinder used as in the photutils tutorial, threshold = k x (each image's own sigma-clipped global std),
with k chosen per configuration so that its far-from-star inverted-image detections stay within the same
1 per MP budget as the main protocol. Uses the catalogues already written by run.py (no re-detection).
Reports T1 (faint stars), T2 (close pairs) and the six guardrails at that operating point.

usage: uv run python analysis/tutorial_threshold.py --run test --split test
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report as R
from syseval.config import SPLITS, P

ap = argparse.ArgumentParser()
ap.add_argument("--run", default="test")
ap.add_argument("--split", default="test")
ap.add_argument("--cfgs", default="none+none,poly2+none,gx+none,pr+none,none+wglob,none+gxdec,none+wmap")
ap.add_argument("--out", default="")
a = ap.parse_args()
RAW = "none+none"
frames = [f for s in a.split.split(",") for f in SPLITS[s]]
run = R.Run(a.run, frames)
run.suffix = "_a"
want = a.cfgs.split(",")
run.cfgs = [c for c in run.cfgs if c in want]

_cut = R.cut
def cut(df, t):                     # ("k", k) -> per-image threshold k x global std (scores are in sigma_n units)
    if isinstance(t, tuple):
        return df[df.score >= t[1] * df.g2n] if len(df) else df
    return _cut(df, t)
R.cut = cut

area = sum(run.area.values())
n_allowed = int(math.floor(P.fa_budget * area + 1e-9))
stars, bright = {}, {}
for f in run.frames:
    st = run.cat(f, RAW, "base")
    stars[f] = cKDTree(st[st.score >= P.fa_star_score][["x", "y"]].values)
    bright[f] = st[st.score >= P.bright_score][["x", "y"]].values

thr, info = {}, {}
for c in run.cfgs:
    keys, g = [], []
    for f in run.frames:
        n = run.cat(f, c, "neg")
        g.append(float(run.cat(f, c, "base").g2n.iloc[0]))
        if len(n):
            d, _ = stars[f].query(n[["x", "y"]].values)
            n = n[d > P.fa_star_radius]
            keys.append(n.score.values / n.g2n.values)
    keys = np.sort(np.concatenate(keys))[::-1]
    k = float(keys[n_allowed]) + 1e-9 if len(keys) > n_allowed else P.det_low / min(g)
    thr[c] = ("k", k)
    per = np.array(g) * k
    info[c] = (k, per.min(), per.max())
    if per.min() < P.det_low:
        print(f"WARNING {c}: threshold {per.min():.2f} sigma_n is below the catalogue floor {P.det_low}")

found, pos, excl = R.t1_counts(run, thr)
res, split, pairs, exp, exc = R.t2_counts(run, thr)
C = R.Counts(run, found, excl, res, pairs, exp)
nf = len(run.frames)
ALL, EYE = np.ones(nf), np.eye(nf)
rng = np.random.default_rng(P.seed)
WB = np.array([np.bincount(rng.integers(0, nf, nf), minlength=nf) for _ in range(R.NBOOT)], float)
r1, r1B, r1F = C.t1(RAW, ALL)[1][0], C.t1(RAW, WB)[1], C.t1(RAW, EYE)[1]
r2, r2B, r2F = C.t2(RAW, ALL)[1][0], C.t2(RAW, WB)[1], C.t2(RAW, EYE)[1]
i6 = P.pair_seps.index(6.0)


def fragments(c):
    n = 0
    for f in run.frames:
        db = cut(run.cat(f, c, "base"), thr[c])
        if len(db) and len(bright[f]):
            d, _ = cKDTree(bright[f]).query(db[["x", "y"]].values)
            n += int(((d > 3) & (d <= P.frag_radius)).sum())
    return n


def split_rate(c):
    return (sum(split[c, f][~exc[f]].sum() for f in run.frames) /
            max(sum((~exc[f]).sum() for f in run.frames), 1))


frag_raw = max(fragments(RAW), 1)
rows = []
for c in run.cfgs:
    m = run.meas[run.meas.cfg == c]
    rat = []
    for f in run.frames:
        S = run.inj[f][run.inj[f].kind == "single"].reset_index(drop=True)
        fx = run.flux[f]
        ok = np.abs(fx[RAW].values) > 0
        rat.append(pd.DataFrame(dict(snr=S.snr.values[ok], r=(fx[c].values / fx[RAW].values)[ok])))
    rat = pd.concat(rat)
    flux_dev = max(abs(rat[rat.snr == lv].r.median() - 1) for lv in P.inj_snr if lv >= 6.5)
    e_c, e_r = [], []
    for f in run.frames:
        S = run.inj[f][run.inj[f].kind == "single"][["x", "y"]].values
        both = found[c, f] & found[RAW, f] & ~excl[f]
        e_c.append(np.hypot(*(pos[c, f][both] - S[both]).T))
        e_r.append(np.hypot(*(pos[RAW, f][both] - S[both]).T))
    cen = float(np.median(np.concatenate(e_c))) - float(np.median(np.concatenate(e_r)))
    star_flux, ring = float(m.star_flux_ratio.mean()), float(m.star_ring.mean())
    sp_c, sp_r = split_rate(c), split_rate(RAW)
    fr = fragments(c) / frag_raw
    fails = [n for n, ok in (("star flux", abs(star_flux - 1) <= P.g_flux), ("inj. flux", flux_dev <= P.g_flux),
                             ("centroid", cen <= P.g_centroid), ("dark ring", ring >= P.g_ring),
                             ("false splits", sp_c - sp_r <= P.g_split), ("fragments", fr <= P.g_frag)) if not ok]
    rec2, s2 = C.t2(c, ALL)
    with np.errstate(invalid="ignore", divide="ignore"):
        dmB = 2.5 * np.log10(r1B / C.t1(c, WB)[1])
        dmF = 2.5 * np.log10(r1F / C.t1(c, EYE)[1])
        dsB = r2B - C.t2(c, WB)[1]
        dsF = r2F - C.t2(c, EYE)[1]
    s1 = C.t1(c, ALL)[1][0]
    k, lo, hi = info[c]
    rows.append(dict(cfg=c, k=k, thr_lo=lo, thr_hi=hi, found=int(C.K1[c].sum()), injected=int(C.N1.sum()),
                     snr50=s1, dmag=R.dmag(r1, s1), dmag_lo=np.nanpercentile(dmB, 2.5), dmag_hi=np.nanpercentile(dmB, 97.5),
                     t1_better=int(np.nansum(dmF > 0.02)), t1_worse=int(np.nansum(dmF < -0.02)),
                     s50=s2[0], ds50=r2 - s2[0], ds50_lo=np.nanpercentile(dsB, 2.5), ds50_hi=np.nanpercentile(dsB, 97.5),
                     t2_better=int(np.nansum(dsF > 0.1)), t2_worse=int(np.nansum(dsF < -0.1)),
                     frac6=rec2[0][i6], star_flux=star_flux, inj_flux_dev=flux_dev, cen_extra=cen, ring=ring,
                     split=sp_c, split_raw=sp_r, frag_ratio=fr, guards=", ".join(fails) or "pass",
                     **{f"rec_{lv:g}": v for lv, v in zip(P.inj_snr, C.t1(c, ALL)[0][0])},
                     **{f"res_{sp:g}": v for sp, v in zip(P.pair_seps, rec2[0])}))
T = pd.DataFrame(rows)
pd.set_option("display.width", 250)
print(f"{a.run}/{a.split}: {nf} frames, {area:.1f} MP, budget {n_allowed} far-from-star inverted detections")
print(T.round(3).to_string(index=False))
if a.out:
    T.to_csv(a.out, index=False)
