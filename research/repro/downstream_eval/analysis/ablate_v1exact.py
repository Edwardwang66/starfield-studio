"""v1 exactly: threshold = k x (each image's own global std); raw at k = 5; every other config's k set so its pooled
Canon-unmatched density equals raw's. Compared with the same budget but one threshold in noise (sigma_n) units."""
import json, sys
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
sys.path.insert(0, r"E:\253_project\system_eval")
import report as R
from syseval.config import P

V1 = r"E:\253_project\system_eval\out_v1_sep_canon\frames"
FR = {"IMG_4096": "IMG_4096__463A7453", "IMG_4102": "IMG_4102__463A7459",
      "IMG_4109": "IMG_4109__463A7466", "IMG_4117": "IMG_4117__463A7474"}
CFGS = ["none+none", "poly2+none", "gx+none", "pr+none", "gx+wglob", "none+gxdec"]
RAW = "none+none"
run = R.Run("main", list(FR))
run.suffix = "_a"
run.cfgs = [c for c in run.cfgs if c in CFGS]
ref, box, varea = {}, {}, {}
for f, d in FR.items():
    x0, y0, w, h = json.load(open(f"{V1}\\{d}\\frame.json"))["valid"]
    box[f], varea[f] = (x0, y0, x0 + w, y0 + h), w * h / 1e6
    ref[f] = cKDTree(pd.read_csv(f"{V1}\\{d}\\reference.csv")[["x", "y"]].values)
A = sum(varea.values())


def unmatched(f, cfg):
    b = run.cat(f, cfg, "base")
    x0, y0, x1, y1 = box[f]
    b = b[(b.x >= x0) & (b.x < x1) & (b.y >= y0) & (b.y < y1)]
    d, _ = ref[f].query(b[["x", "y"]].values)
    return b[d > P.match_r]


_cut = R.cut
def cut(df, t):                      # ("k", k): per-image threshold k x global std  (score is in sigma_n units)
    if isinstance(t, tuple):
        return df[df.score >= t[1] * df.g2n] if len(df) else df
    return _cut(df, t)
R.cut = cut

n0 = sum(int((u.score >= 5 * u.g2n).sum()) for u in (unmatched(f, RAW) for f in FR))
print(f"budget: raw at 5 x its global std -> {n0} unmatched in {A:.2f} MP = {n0 / A:.1f}/MP")
thr_k, thr_s = {}, {}
for c in run.cfgs:
    U = [unmatched(f, c) for f in FR]
    keys = np.sort(np.concatenate([u.score.values / u.g2n.values for u in U]))[::-1]
    thr_k[c] = ("k", 5.0 if c == RAW else float(keys[n0]) + 1e-9)
    sc = np.sort(np.concatenate([u.score.values for u in U]))[::-1]
    thr_s[c] = float(sc[n0]) + 1e-9
g2n = {c: [round(float(run.cat(f, c, "base").g2n.iloc[0]), 2) for f in FR] for c in run.cfgs}
ALL = np.ones(len(run.frames))
rows = []
for name, t in (("v1: k x global std per image", thr_k), ("same budget, one sigma_n threshold", thr_s)):
    found, pos, excl = R.t1_counts(run, t)
    res, split, pairs, exp, exc = R.t2_counts(run, t)
    C = R.Counts(run, found, excl, res, pairs, exp)
    raw50 = C.t1(RAW, ALL)[1][0]
    for c in run.cfgs:
        rec, s = C.t1(c, ALL)
        tk = t[c][1] if isinstance(t[c], tuple) else t[c]
        per_frame = [round(tk * g, 1) for g in g2n[c]] if isinstance(t[c], tuple) else [round(tk, 1)] * 4
        rows.append(dict(rule=name, cfg=c, g2n=g2n[c], thr_sigma_n_per_frame=per_frame, rec45=rec[0][2],
                         rec65=rec[0][3], snr50=s[0], dmag=R.dmag(raw50, s[0])))
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 60)
print(pd.DataFrame(rows).to_string(index=False, float_format=lambda v: f"{v:.2f}"))
