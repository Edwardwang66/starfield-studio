"""Background estimates where the truth is known, for the paper's background figure (rows A and B).

A: simulated star field with a light-dome background (repro experiment A, case 63)
B: real phone frame + an injected light-dome gradient G (repro experiment B, IMG_4098, dome draw 0)
Both cases are the dome-family case whose errors for all three methods are closest to the dome medians
(sum of |log(err / median)|), chosen from results/background/{A,B}_cases.csv.

Each case is regenerated exactly as the repro scripts do (same seeds and draw order), so its errors must equal the
values in the case tables; the script checks that. Panels: the true background (A) or the injected gradient (B),
and each method's estimate (A) or estimated change (B), all minus their mean, on one diverging colour scale per row.

usage (from research/): uv run python downstream_eval/analysis/bg_examples.py
-> out/figures/bg_ab/*.png, bg_ab.json
"""
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]          # research/repro/
REPRO = REPO / "background"
sys.path.insert(0, str(REPRO))
import cv2
import matplotlib
import numpy as np
import pandas as pd
import tifffile

matplotlib.use("Agg")
from matplotlib import cm

from skybg import gx, sim
from skybg.config import DATA, pairs_with
from skybg.core import bg_poly2, bg_poly2_tps, lum, star_mask

DST = Path(os.environ.get("SYSEVAL_OUT", REPO / "out")) / "figures" / "bg_ab"
A_CASE = 63
B_PAIR, B_FAM, B_DRAW = "IMG_4098__463A7455", "dome", 0
METHODS = ("poly2", "graxpert", "poly2_tps")
SUB = (slice(None, None, 4), slice(None, None, 4))


def estimates(L, mask):
    return {"poly2": bg_poly2(L, mask), "poly2_tps": bg_poly2_tps(L, mask)[0], "graxpert": gx.background(L)}


def save(arr, vmax, name, width=420):
    a = np.clip(0.5 + 0.5 * (arr - arr.mean()) / vmax, 0, 1)
    rgb = (cm.RdBu_r(a)[..., :3] * 255).astype(np.uint8)
    h = int(round(width * arr.shape[0] / arr.shape[1]))
    rgb = cv2.resize(rgb, (width, h), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(DST / f"{name}.png"), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))


def main():
    DST.mkdir(parents=True, exist_ok=True)
    A_tab = pd.read_csv(REPO / "results" / "background" / "A_cases.csv")
    B_tab = pd.read_csv(REPO / "results" / "background" / "B_cases.csv")
    info = {}

    # ---- A: simulated field, true background known
    c = sim.sim_case(A_CASE)
    I, Bt = c["I"], c["Btrue"]
    assert c["kind"] == "dome"
    Bs = estimates(I, star_mask(I))
    sd = float(Bt[SUB].std())
    vmax = float(np.abs(Bt - Bt.mean()).max())
    save(Bt, vmax, "A_truth")
    info["A"] = dict(case=A_CASE, family=c["kind"], err={})
    for m in METHODS:
        err = 100 * float((Bs[m] - Bt)[SUB].std()) / sd
        ref = float(A_tab[(A_tab.case == A_CASE) & (A_tab.method == m)].bg_err_rel.iloc[0])
        assert abs(err - ref) < 0.05, (m, err, ref)
        info["A"]["err"][m] = err
        save(Bs[m], vmax, f"A_{m}")

    # ---- B: real phone frame + injected gradient G, scored on the estimated change
    frames = pairs_with("input.tiff")
    k = frames.index(B_PAIR)
    L = lum(tifffile.imread(DATA / B_PAIR / "input.tiff"))
    H, W = L.shape
    mask = star_mask(L)
    level = float(np.median(L[~mask]))
    rng = np.random.default_rng(5000 + k)               # same draw order as run_B.py
    G = None
    for fam in sim.FAMILIES:
        for r in range(6):
            amp = rng.uniform(0.2, 0.8)
            s = sim.shape(fam, H, W, rng)
            if fam == B_FAM and r == B_DRAW:
                G = (level * amp * (s - s.mean())).astype(np.float32)
                break
        if G is not None:
            break
    base, after = estimates(L, mask), estimates(L + G, mask)
    sg = float(G[SUB].std())
    vmax = float(np.abs(G).max())
    save(G, vmax, "B_truth")
    # the phone frame with G added, for the input panel (luminance, asinh stretch)
    J = L + G
    lo, hi = np.percentile(J[::4, ::4], [1, 99.7])
    disp = np.clip(np.arcsinh(10 * np.clip((J - lo) / (hi - lo), 0, None)) / np.arcsinh(10), 0, 1)
    h = int(round(420 * H / W))
    cv2.imwrite(str(DST / "B_input.png"), cv2.resize((disp * 255).astype(np.uint8), (420, h), interpolation=cv2.INTER_AREA))
    info["B"] = dict(pair=B_PAIR, family=B_FAM, draw=B_DRAW, err={})
    for m in METHODS:
        d = after[m] - base[m]
        err = 100 * float((d[SUB] - G[SUB]).std()) / sg
        row = B_tab[(B_tab.pair == B_PAIR) & (B_tab.family == B_FAM) & (B_tab.draw == B_DRAW) & (B_tab.method == m)]
        ref = float(row.err.iloc[0])
        assert abs(err - ref) < 0.05, (m, err, ref)
        info["B"]["err"][m] = err
        save(d, vmax, f"B_{m}")

    json.dump(info, open(DST / "bg_ab.json", "w"), indent=1)
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
