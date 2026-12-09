"""Real-sky checks with the Canon truth stars (analysis/canon_truth.py), test split, no injected stars involved.

T1-real (background methods): recall of Canon-confirmed isolated stars in each configuration's phone catalogue,
binned by the star's phone SNR (same matched-filter SNR scale as the injected stars).
T2-real (deblurring methods): real star pairs that Canon resolves, 3-8 px apart on the phone grid, both components
bright enough that the raw phone finds such stars alone >= 90% of the time; resolved = two distinct phone detections,
one within 2.5 px of each component (allows the ~1.3 px Canon-phone registration error). Control: isolated single
truth stars of the same brightness split into >= 2 detections within 4 px.

Both at the main operating point (equal false alarms, sigma_n threshold) and at the tutorial one (k x global std,
same false-alarm budget). False alarms are still counted on the inverted phone image (no Canon there).

usage: uv run python analysis/canon_eval.py  -> out/canon/canon_eval.md, *.csv
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report as R
from syseval.config import OUT, SPLITS, P

CAN = OUT / "canon"
MATCH_R, PAIR_R, ISO_R, PAIR_ISO = 3.0, 2.5, 10.0, 12.0
SNR_BINS = [(2, 4), (4, 6), (6, 10), (10, 20), (20, 1e9)]
SEP_BINS = [(3, 4), (4, 5), (5, 6), (6, 8.01)]
GROUPS = {"background": ("test", ["none+none", "poly2+none", "gx+none", "pr+none"]),
          "deblurring": ("dblr_test", ["none+none", "none+wglob", "none+gxdec", "none+gxflux@2"])}
NAMES = {"none+none": "raw", "poly2+none": "poly2 (conventional)", "gx+none": "GraXpert (AI)", "pr+none": "P+R (modified)",
         "none+wglob": "Wiener (conventional)", "none+gxdec": "GraXpert deconv. (AI)", "none+gxflux@2": "gxflux (modified)"}
RAW = "none+none"
truth_frames = [f for f in json.load(open(CAN / "summary.json"))["frames"] if f in SPLITS["test"]]
truth = {f: pd.read_csv(CAN / f"{f}.csv") for f in truth_frames}


def thresholds(run):
    """main: equal false alarms in sigma_n units; tutorial: k x global std per image, same budget (12 test frames)."""
    main = {c: R.eq_threshold(run, c, RAW) for c in run.cfgs}
    n_allowed = int(math.floor(P.fa_budget * sum(run.area.values()) + 1e-9))
    tut = {}
    for c in run.cfgs:
        keys = []
        for f in run.frames:
            st = run.cat(f, RAW, "base")
            tr = cKDTree(st[st.score >= P.fa_star_score][["x", "y"]].values)
            n = run.cat(f, c, "neg")
            d, _ = tr.query(n[["x", "y"]].values)
            n = n[d > P.fa_star_radius]
            keys.append(n.score.values / n.g2n.values)
        keys = np.sort(np.concatenate(keys))[::-1]
        tut[c] = ("k", float(keys[n_allowed]) + 1e-9)
    return {"main": main, "tutorial": tut}


def cut(df, t):
    if isinstance(t, tuple):
        return df[df.score >= t[1] * df.g2n]
    return df[df.score >= t]


def t1_real(run, thr):
    rows = []
    for c in run.cfgs:
        for f in truth_frames:
            T = truth[f][truth[f].nn_truth > ISO_R]
            d = cut(run.cat(f, c, "base"), thr[c])
            dd, _ = cKDTree(d[["x", "y"]].values).query(T[["x", "y"]].values)
            for (lo, hi) in SNR_BINS:
                sel = (T.phone_snr >= lo) & (T.phone_snr < hi)
                rows.append(dict(cfg=c, fid=f, bin=f"{lo}-{hi if hi < 1e8 else '∞'}", n=int(sel.sum()),
                                 k=int(((dd <= MATCH_R) & sel).sum())))
    return pd.DataFrame(rows)


def bright_cut(run, thr, snr_min=10.0):
    """Canon score at which a star alone would have phone SNR >= snr_min (median phone/Canon ratio of isolated
    truth stars); a pair counts only if its FAINTER component clears it, so a miss is due to blending."""
    T = pd.concat([truth[f][truth[f].nn_truth > ISO_R] for f in truth_frames])
    T = T[T.phone_snr >= 5]
    a = float(np.median(T.phone_snr / T.canon_score))
    return snr_min / a


def real_pairs(tb):
    out = {}
    for f in truth_frames:
        T = truth[f]
        xy = T[["x", "y"]].values
        tr = cKDTree(xy)
        pr = []
        for i, j in tr.query_pairs(8.01):
            s = float(np.hypot(*(xy[i] - xy[j])))
            lo_, hi_ = sorted((T.canon_score[i], T.canon_score[j]))
            if s < 3 or lo_ < tb or hi_ / lo_ > 3.0:     # same brightness ratios as the injected pairs (1:1 to 1:3)
                continue
            mid = (xy[i] + xy[j]) / 2
            if len(tr.query_ball_point(mid, PAIR_ISO)) > 2:
                continue
            pr.append((xy[i], xy[j], s))
        ctrl = T[(T.nn_truth > ISO_R) & (T.canon_score >= tb)][["x", "y"]].values
        out[f] = (pr, ctrl)
    return out


def t2_real(run, thr, pairs):
    rows = []
    for c in run.cfgs:
        for f in truth_frames:
            d = cut(run.cat(f, c, "base"), thr[c])
            tr = cKDTree(d[["x", "y"]].values)
            pr, ctrl = pairs[f]
            for a, b, s in pr:
                ca, cb = tr.query_ball_point(a, PAIR_R), tr.query_ball_point(b, PAIR_R)
                ok = any(u != v for u in ca for v in cb)
                lo = next(l for l, h in SEP_BINS if l <= s < h)
                rows.append(dict(cfg=c, fid=f, kind="pair", sep_bin=lo, sep=s, ok=ok))
            for p in ctrl:
                rows.append(dict(cfg=c, fid=f, kind="single", sep_bin=np.nan, sep=0, ok=len(tr.query_ball_point(p, 4.0)) >= 2))
    return pd.DataFrame(rows)


def main():
    L = ["# Canon truth check (test split, generated)", "",
         f"Canon frames: {', '.join(f[4:] for f in truth_frames)} (undenoised Canon; 4122 trailed and 4132/4134 without an undenoised frame are not used).",
         "Same thresholds as the main evaluation (false alarms on the inverted phone frame, 1 per MP); the Canon only gives true star positions.", ""]
    for gname, (rname, cfgs) in GROUPS.items():
        run = R.Run(rname, SPLITS["test"])
        run.suffix = "_a"
        run.cfgs = [c for c in run.cfgs if c in cfgs]
        for mode, thr in thresholds(run).items():
            t1 = t1_real(run, thr)
            t1.to_csv(CAN / f"t1_real_{rname}_{mode}.csv", index=False)
            L += [f"## {gname} · {mode} · real stars recovered (isolated Canon stars, by phone SNR)", "",
                  "| Method | " + " | ".join(f"SNR {lo}–{hi if hi < 1e8 else '∞'}" for lo, hi in SNR_BINS) +
                  " | SNR 2–10 total | vs raw | frames better/worse |", "|---|" + "---|" * (len(SNR_BINS) + 3)]
            near = ["2-4", "4-6", "6-10"]
            g = t1.groupby(["cfg", "bin"])[["k", "n"]].sum()
            base_near = t1[(t1.cfg == RAW) & t1.bin.isin(near)].groupby("fid").k.sum()
            raw_tot = int(base_near.sum())
            for c in run.cfgs:
                cells = []
                for lo, hi in SNR_BINS:
                    b = f"{lo}-{hi if hi < 1e8 else '∞'}"
                    k, n = g.loc[(c, b)]
                    cells.append(f"{k}/{n} ({100 * k / max(n, 1):.0f}%)")
                pf = t1[(t1.cfg == c) & t1.bin.isin(near)].groupby("fid").k.sum()
                tot = int(pf.sum())
                diff = pf - base_near
                L.append(f"| {NAMES[c]} | " + " | ".join(cells) + f" | {tot} | {tot - raw_tot:+d} | "
                         f"{int((diff > 0).sum())}/{int((diff < 0).sum())} |")
            L.append("")
            if gname == "deblurring":
                tb = bright_cut(run, thr)
                pairs = real_pairs(tb)
                t2 = t2_real(run, thr, pairs)
                t2.to_csv(CAN / f"t2_real_{rname}_{mode}.csv", index=False)
                npairs = sum(len(v[0]) for v in pairs.values())
                L += [f"## {gname} · {mode} · real pairs resolved (pairs the Canon resolves, 3–8 px apart on the phone)", "",
                      f"Both stars bright enough (the fainter one alone at phone SNR ≥ 10, i.e. Canon score ≥ {tb:.0f}), ratio between 1:1 and 1:3 (as for injected pairs), no third star within 12 px; {npairs} pairs.", "",
                      "| Method | " + " | ".join(f"{lo}–{int(hi) if hi > 7 else hi} px" for lo, hi in SEP_BINS) +
                      " | all | single-star false splits |", "|---|" + "---|" * (len(SEP_BINS) + 2)]
                for c in run.cfgs:
                    x = t2[(t2.cfg == c) & (t2.kind == "pair")]
                    y = t2[(t2.cfg == c) & (t2.kind == "single")]
                    cells = []
                    for lo, hi in SEP_BINS:
                        z = x[x.sep_bin == lo]
                        cells.append(f"{int(z.ok.sum())}/{len(z)} ({100 * z.ok.mean():.0f}%)" if len(z) else "—")
                    L.append(f"| {NAMES[c]} | " + " | ".join(cells) +
                             f" | {int(x.ok.sum())}/{len(x)} ({100 * x.ok.mean():.0f}%) | {100 * y.ok.mean():.1f}% |")
                L.append("")
    (CAN / "canon_eval.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
