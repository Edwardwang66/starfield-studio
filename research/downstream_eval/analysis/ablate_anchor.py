"""Why did v1 show +0.23 mag for background removal and v2 only +0.05?
Re-score the current (v2) catalogues on the 4 Canon frames with v1's operating point:
  v1 rule: threshold for each config = where its Canon-unmatched detections/MP equal raw's at raw's own 5 x global-std threshold.
  v2 rule: inverted-image detections far from stars <= 1/MP.
and a mixed rule (v1 anchor level, but v2's inverted-image false alarms) to separate 'anchor' from 'what counts as false'."""
import json, math, sys
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
sys.path.insert(0, r"E:\253_project\system_eval")
import report as R
from syseval.config import P

V1 = r"E:\253_project\system_eval\out_v1_sep_canon\frames"
FR = {"IMG_4096": "IMG_4096__463A7453", "IMG_4102": "IMG_4102__463A7459",
      "IMG_4109": "IMG_4109__463A7466", "IMG_4117": "IMG_4117__463A7474"}
CFGS = ["none+none", "poly2+none", "gx+none", "pr+none", "none+wglob", "gx+wglob", "none+gxdec"]
RAW = "none+none"

run = R.Run("main", list(FR))
run.suffix = "_a"
run.cfgs = [c for c in run.cfgs if c in CFGS]
ref, box, varea = {}, {}, {}
for f, d in FR.items():
    j1 = json.load(open(f"{V1}\\{d}\\frame.json"))
    j2 = json.load(open(run.dir / "frames" / f / "frame.json"))
    assert j1["origin"] == j2["origin"] and j1["shape"] == j2["shape"], (f, j1, j2)
    x0, y0, w, h = j1["valid"]
    box[f] = (x0, y0, x0 + w, y0 + h)
    varea[f] = w * h / 1e6
    ref[f] = cKDTree(pd.read_csv(f"{V1}\\{d}\\reference.csv")[["x", "y"]].values)


def unmatched(f, cfg):
    b = run.cat(f, cfg, "base")
    x0, y0, x1, y1 = box[f]
    b = b[(b.x >= x0) & (b.x < x1) & (b.y >= y0) & (b.y < y1)]
    d, _ = ref[f].query(b[["x", "y"]].values)
    return b[d > P.match_r]


def thr_at(scores, n_allowed):
    s = np.sort(scores)[::-1]
    return P.det_low if len(s) <= n_allowed else float(s[n_allowed]) + 1e-9


A = sum(varea.values())
# v1 anchor: raw's unmatched density at raw's own 5 x global std
U0 = sum((unmatched(f, RAW).pipe(lambda u: u[u.score >= P.det_default * u.g2n])).shape[0] for f in FR) / A
g2n = {f: float(run.cat(f, RAW, "base").g2n.iloc[0]) for f in FR}
print(f"raw global-std / noise (g2n) per frame: {g2n}")
print(f"v1 anchor = raw unmatched at its 5x global std: {U0:.1f} /MP  (v1 reported 17.7 /MP with its own catalogues)")

thr = {}
thr["v2: inverted far, 1/MP"] = {c: R.eq_threshold(run, c, RAW) for c in run.cfgs}
thr["v1: Canon-unmatched, anchor raw@5σglobal"] = {
    c: thr_at(np.concatenate([unmatched(f, c).score.values for f in FR]), int(U0 * A)) for c in run.cfgs}
# mixed: same inverted-image false alarms as v2, but budget = whatever raw has at its 5x global std threshold
neg_raw = R.far_neg(run, RAW, RAW)
t_raw5 = P.det_default * np.mean(list(g2n.values()))
n_raw5 = int((neg_raw >= t_raw5).sum())
thr["mixed: inverted far, budget = raw@5σglobal"] = {c: thr_at(R.far_neg(run, c, RAW), n_raw5) for c in run.cfgs}
thr["tutorial: each cfg at its own 5σglobal"] = {c: None for c in run.cfgs}

ALL = np.ones(len(run.frames))
rows = []
for name, t in thr.items():
    found, pos, excl = R.t1_counts(run, t)
    res, split, pairs, exp, exc = R.t2_counts(run, t)
    C = R.Counts(run, found, excl, res, pairs, exp)
    raw50 = C.t1(RAW, ALL)[1][0]
    for c in run.cfgs:
        rec, s = C.t1(c, ALL)
        rows.append(dict(rule=name, cfg=c, thr=t[c] if t[c] is not None else float("nan"),
                         rec45=rec[0][2], rec65=rec[0][3], snr50=s[0], dmag=R.dmag(raw50, s[0]),
                         s50=C.t2(c, ALL)[1][0]))
out = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(out.to_string(index=False, float_format=lambda v: f"{v:.2f}"))
