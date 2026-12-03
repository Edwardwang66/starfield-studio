"""The same catalogues read the other way round: depth and real stars found at every false-alarm budget, and
the false alarms each method needs to reach the same completeness as another.

The paper fixes the budget at 1 inverted-frame peak per MP and reads depth. Here the budget b runs from 0.1 to 30
per MP; for every b each config gets its own threshold by the team's rule (report.eq_threshold with budget b),
then E1 (SNR50 of injected stars, report.t1_counts) and E2 (Canon stars at phone SNR 2-10 found, canon_eval.t1_real).

usage: python roc_n.py --run noise72 [--fa negsym|paper]   -> <run>/roc_<fa>.csv, roc_equal_<fa>.csv
"""
import argparse
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
TEAM = HERE.parent.parent / "downstream_eval"
sys.path.insert(0, str(TEAM)); sys.path.insert(0, str(TEAM / "analysis"))
import numpy as np
import pandas as pd
import report as R
import canon_eval as CE
from syseval.config import OUT, SPLITS, P

ap = argparse.ArgumentParser()
ap.add_argument("--run", default="noise72"); ap.add_argument("--fa", default="negsym")
ap.add_argument("--nboot", type=int, default=2000)
a = ap.parse_args()
if a.fa == "negsym":
    _cat = R.Run.cat
    R.Run.cat = lambda self, f, cfg, kind: _cat(self, f, cfg, "negsym" if kind == "neg" else kind)
run = R.Run(a.run, SPLITS["test"]); run.suffix = "_a"
RAW = "none+none"
area = sum(run.area.values())
far = {c: R.far_neg(run, c, RAW) for c in run.cfgs}
lv = np.array(P.inj_snr)
near = ["2-4", "4-6", "6-10"]
rng = np.random.default_rng(253)
Wb = rng.multinomial(len(run.frames), np.ones(len(run.frames)) / len(run.frames), size=a.nboot).astype(float)


def thr_at(c, b):
    n = int(math.floor(b * area + 1e-9))
    return P.det_low if len(far[c]) <= n else float(far[c][n]) + 1e-9


def e1(thr):
    """Per-frame count matrices as in report.Counts (exclusion: injection confused in any config)."""
    found, _, excl = R.t1_counts(run, thr)
    N = np.zeros((len(run.frames), len(lv))); K = {c: np.zeros_like(N) for c in run.cfgs}
    for i, f in enumerate(run.frames):
        snr = run.inj[f][run.inj[f].kind == "single"].snr.values
        for j, l in enumerate(lv):
            sel = (snr == l) & ~excl[f]
            N[i, j] = sel.sum()
            for c in run.cfgs:
                K[c][i, j] = found[c, f][sel].sum()
    return N, K


def snr50s(W, K, N):
    with np.errstate(invalid="ignore", divide="ignore"):
        rate = (W @ K) / (W @ N)
    return np.array([R.snr50(lv, r) for r in np.atleast_2d(rate)])


budgets = np.round(np.exp(np.linspace(np.log(0.1), np.log(30), 25)), 3)
budgets = np.unique(np.concatenate([budgets, [0.3, 1.0, 3.0, 10.0]]))
rows = []
one = np.ones((1, len(run.frames)))
for b in budgets:
    thr = {c: thr_at(c, b) for c in run.cfgs}
    N, K = e1(thr)
    t1 = CE.t1_real(run, thr)
    s = t1[t1.bin.isin(near)].groupby("cfg").k.sum()
    s0 = snr50s(one, K[RAW], N)[0]
    sb0 = snr50s(Wb, K[RAW], N)
    for c in run.cfgs:
        sc = snr50s(one, K[c], N)[0]
        d = 2.5 * np.log10(sb0 / snr50s(Wb, K[c], N))
        d = d[np.isfinite(d)]
        lo, hi = (np.percentile(d, [2.5, 97.5]) if len(d) else (np.nan, np.nan))
        rows.append(dict(cfg=c, budget=b, thr=thr[c], snr50=sc, dmag=2.5 * np.log10(s0 / sc), dmag_lo=lo, dmag_hi=hi,
                         found=int(s[c]), dfound=int(s[c] - s[RAW])))
    print(f"budget {b:6.2f}/MP done", flush=True)
T = pd.DataFrame(rows)
T.to_csv(OUT / "runs" / a.run / f"roc_{a.fa}.csv", index=False)

# equal completeness: the budget each config needs to reach a given depth / number of real stars
def budget_for(c, col, target, up):
    g = T[T.cfg == c].sort_values("budget")
    ok = g[col] <= target if not up else g[col] >= target
    return float(g.budget[ok].iloc[0]) if ok.any() else np.inf      # smallest budget on the grid that reaches it

ref = T[T.budget == 1.0].set_index("cfg")
eq = []
for c in run.cfgs:
    eq.append(dict(cfg=c,
                   fa_for_raw_snr50=budget_for(c, "snr50", ref.snr50[RAW], False),
                   fa_for_ours_snr50=budget_for(c, "snr50", ref.snr50.get("none+starlet_k4", np.nan), False),
                   fa_for_raw_found=budget_for(c, "found", ref.found[RAW], True),
                   fa_for_ours_found=budget_for(c, "found", ref.found.get("none+starlet_k4", 10 ** 9), True)))
E = pd.DataFrame(eq)
E.to_csv(OUT / "runs" / a.run / f"roc_equal_{a.fa}.csv", index=False)
pd.set_option("display.width", 220)
show = T[T.budget.isin([0.3, 1.0, 3.0, 10.0])]
print(show.pivot(index="cfg", columns="budget", values="dmag").round(2).to_string())
print(show.pivot(index="cfg", columns="budget", values="found").to_string())
print(E.to_string(index=False))
