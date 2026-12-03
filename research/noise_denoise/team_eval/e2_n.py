"""E2 (Canon-confirmed real faint stars) for the noise run, with the teammates' canon_eval.py functions unchanged.
usage: python e2_n.py --run noise72 [--fa paper|negsym]  -> prints per-config counts at phone SNR 2-10, writes CSV"""
import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
TEAM = HERE.parent.parent / "downstream_eval"
sys.path.insert(0, str(TEAM)); sys.path.insert(0, str(TEAM / "analysis"))
import report as R
import canon_eval as CE
from syseval.config import OUT, SPLITS

ap = argparse.ArgumentParser(); ap.add_argument("--run", default="noise72"); ap.add_argument("--fa", default="paper")
a = ap.parse_args()
if a.fa == "negsym":
    _cat = R.Run.cat
    R.Run.cat = lambda self, f, cfg, kind: _cat(self, f, cfg, "negsym" if kind == "neg" else kind)
run = R.Run(a.run, SPLITS["test"]); run.suffix = "_a"
near = ["2-4", "4-6", "6-10"]
rows = []
for mode, thr in CE.thresholds(run).items():
    t1 = CE.t1_real(run, thr)
    t1.to_csv(OUT / "runs" / a.run / f"e2_{a.fa}_{mode}.csv", index=False)
    s = t1[t1.bin.isin(near)]
    n = int(s[s.cfg == "none+none"].n.sum())
    base = s[s.cfg == "none+none"].groupby("fid").k.sum()
    print(f"## {mode} (fa={a.fa}); truth stars at phone SNR 2-10: {n} on {len(CE.truth_frames)} frames")
    for c in run.cfgs:
        pf = s[s.cfg == c].groupby("fid").k.sum()
        d = pf - base
        print(f"  {c:28s} found {int(pf.sum()):4d} ({int(pf.sum() - base.sum()):+d})  frames better/worse {int((d > 0).sum())}/{int((d < 0).sum())}")
