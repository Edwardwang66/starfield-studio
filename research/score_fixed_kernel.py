"""Score the fixed-kernel run (analysis/run_fixed_kernel.py, out/runs/dblr_test_k54) the same way as Table 3:
E1/E3 from report.py --protocol fixed (summary_fixed.csv), E2 with the Canon truth exactly as in canon_eval.py,
plus the moderately bright real stars (SNR 6-20) lost and gained against raw.

usage: uv run python report.py --run dblr_test_k54 --split test --protocol fixed
       uv run python analysis/score_fixed_kernel.py   -> out/canon/fixed_kernel.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import report as R
import canon_eval as CE
from syseval.config import OUT, SPLITS

RAW = "none+none"
run = R.Run("dblr_test_k54", SPLITS["test"])
run.suffix = ""                                   # fixed 5.4 px kernel catalogues
thr = {c: R.eq_threshold(run, c, RAW) for c in run.cfgs}
t1 = CE.t1_real(run, thr)
near = ["2-4", "4-6", "6-10"]
found = t1[t1.bin.isin(near)].groupby("cfg").k.sum().to_dict()

# moderately bright real stars (SNR 6-20) lost / gained against raw, as in gxflux_missed.py
lost, gained = {}, {}
for c in run.cfgs:
    lo = ga = 0
    for f in CE.truth_frames:
        T = CE.truth[f]
        T = T[(T.nn_truth > CE.ISO_R) & (T.phone_snr >= 6) & (T.phone_snr < 20)]
        hit = {}
        for cc in (RAW, c):
            d = run.cat(f, cc, "base")
            d = d[d.score >= thr[cc]]
            dd, _ = cKDTree(d[["x", "y"]].values).query(T[["x", "y"]].values)
            hit[cc] = dd <= CE.MATCH_R
        lo += int((hit[RAW] & ~hit[c]).sum())
        ga += int((~hit[RAW] & hit[c]).sum())
    lost[c], gained[c] = lo, ga

summ = pd.read_csv(OUT / "runs" / "dblr_test_k54" / "summary_fixed.csv")
summ = summ[summ.op == "eq"] if "op" in summ.columns else summ
out = {}
for c in run.cfgs:
    r = summ[summ.cfg == c].iloc[0]
    out[c] = dict(threshold=thr[c], E2_found=int(found.get(c, 0)), E2_delta=int(found.get(c, 0) - found[RAW]),
                  lost_6_20=lost[c], gained_6_20=gained[c],
                  **{k: (None if k not in r or pd.isna(r[k]) else
                         (r[k] if isinstance(r[k], (str, bool, np.bool_)) else float(r[k])))
                     for k in ("snr50", "dmag", "dmag_lo", "dmag_hi", "s50", "ds50", "ds50_lo", "ds50_hi", "frac6",
                               "star_flux", "frag_ratio", "split", "guards_ok", "guards_fail", "t1_better",
                               "t2_better")} )
json.dump(out, open(OUT / "canon" / "fixed_kernel.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str, ensure_ascii=False))
