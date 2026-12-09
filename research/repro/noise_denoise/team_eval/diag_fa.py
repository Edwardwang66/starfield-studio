"""Where are the inverted-image false peaks that set the equal-FA threshold? (border / outside Canon footprint)"""
import os, sys, json
import numpy as np, pandas as pd, cv2
from pathlib import Path
from scipy.spatial import cKDTree
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "downstream_eval"))
os.environ.setdefault("SKYBG_REPRO", str(Path(__file__).resolve().parents[2] / "skybg_standin"))  # skybg used by this run
from syseval.config import DATA, OUT as SYS_OUT
OUT = SYS_OUT / "runs" / "noise72" / "frames"
meta = {e["pair_id"][:8]: e for e in json.load(open(DATA / "run_results.json", encoding="utf-8"))}
cfgs = sys.argv[1:]
for cfg in cfgs:
    rows = []
    for fd in sorted(OUT.iterdir()):
        f = fd.name
        raw = pd.read_csv(fd / "none+none__base_a.csv"); st = raw[raw.score >= 10][["x", "y"]].values
        n = pd.read_csv(fd / f"{cfg}__negsym_a.csv")
        d, _ = cKDTree(st).query(n[["x", "y"]].values); n = n[d > 30].copy()
        H, W = json.load(open(fd / "frame.json"))["shape"]
        vm = cv2.imread(str(DATA / meta[f]["pair_id"] / "valid_mask.png"), 0) > 0
        xi, yi = np.clip(n.x.round().astype(int), 0, W - 1), np.clip(n.y.round().astype(int), 0, H - 1)
        n["border"] = (n.x < 64) | (n.y < 64) | (n.x > W - 64) | (n.y > H - 64)
        n["outside"] = ~vm[yi, xi]
        n["fid"] = f
        rows.append(n)
    n = pd.concat(rows).sort_values("score", ascending=False)
    top = n.head(int(sum(json.load(open(fd / "frame.json"))["area_mp"] for fd in OUT.iterdir())) * 3)
    print(f"{cfg}: top {len(top)} false peaks: border {top.border.mean():.0%}, outside Canon footprint {top.outside.mean():.0%}; "
          f"per frame {top.fid.value_counts().to_dict()}")
