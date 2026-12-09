"""Why does gxflux miss some moderately bright real stars (phone SNR 6-20) that the raw frame finds?

On the 8 test frames with Canon truth, take the isolated Canon-confirmed stars of phone SNR 6-20 that the raw
catalogue finds and the gxflux catalogue misses (main equal-false-alarm threshold, 3 px match; same rule as
canon_eval.py). Recompute the gxflux output, run DAOStarFinder on it with the protocol settings and again with its
shape filters opened (sharpness and roundness limits removed), and report for each missed star whether it comes
back, with its sharpness, roundness and score. Score units and threshold are those of the protocol.

usage: uv run python analysis/gxflux_missed.py  -> out/canon/gxflux_missed.csv, gxflux_missed.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from photutils.detection import DAOStarFinder
from scipy.spatial import cKDTree
from astropy.stats import sigma_clipped_stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import report as R
from syseval.config import OUT, P, SPLITS
from syseval.detect import noise_sigma
from syseval.frames import load_frame
from syseval.modules import i_gxflux
from syseval.stars import lum

CAN = OUT / "canon"
RAW, GXF = "none+none", "none+gxflux@2"
MATCH_R, ISO_R = 3.0, 10.0


def dao(L, fwhm, open_shape):
    _, med, _ = sigma_clipped_stats(L[::2, ::2], sigma=3.0, maxiters=5)
    sig = noise_sigma(L)
    kw = dict(sharplo=-np.inf, sharphi=np.inf, roundlo=-np.inf, roundhi=np.inf) if open_shape else {}
    t = DAOStarFinder(threshold=P.det_low * sig, fwhm=fwhm, min_separation=P.dao_min_separation, **kw)(L - med)
    return pd.DataFrame(dict(x=np.asarray(t["x_centroid"], float), y=np.asarray(t["y_centroid"], float),
                             score=P.det_low * 10 ** (-0.4 * np.asarray(t["daofind_mag"], float)),
                             sharp=np.asarray(t["sharpness"], float), round1=np.asarray(t["roundness1"], float),
                             round2=np.asarray(t["roundness2"], float)))


def main():
    run = R.Run("dblr_test", SPLITS["test"])
    run.suffix = "_a"
    thr = {c: R.eq_threshold(run, c, RAW) for c in (RAW, GXF)}
    frames = [f for f in json.load(open(CAN / "summary.json"))["frames"] if f in SPLITS["test"]]
    rows = []
    for f in frames:
        T = pd.read_csv(CAN / f"{f}.csv")
        T = T[(T.nn_truth > ISO_R) & (T.phone_snr >= 6) & (T.phone_snr < 20)]
        xy = T[["x", "y"]].values
        found = {}
        for c in (RAW, GXF):
            d = run.cat(f, c, "base")
            d = d[d.score >= thr[c]]
            dd, _ = cKDTree(d[["x", "y"]].values).query(xy)
            found[c] = dd <= MATCH_R
        miss = T[found[RAW] & ~found[GXF]]
        if not len(miss):
            continue
        fr = load_frame(f)
        out = i_gxflux(fr["img"], {})
        fw = float(run.meas[(run.meas.fid == f) & (run.meas.cfg == GXF)].fwhm_auto.iloc[0])
        L = lum(out)
        for tag, open_shape in (("protocol", False), ("open", True)):
            d = dao(L, fw, open_shape)
            dd, ii = cKDTree(d[["x", "y"]].values).query(miss[["x", "y"]].values)
            for k, (i, r) in enumerate(miss.iterrows()):
                hit = dd[k] <= MATCH_R
                rows.append(dict(fid=f, star=i, phone_snr=r.phone_snr, mode=tag, detected=bool(hit),
                                 above_thr=bool(hit and d.score.iloc[ii[k]] >= thr[GXF]),
                                 score=float(d.score.iloc[ii[k]]) if hit else np.nan,
                                 sharp=float(d.sharp.iloc[ii[k]]) if hit else np.nan,
                                 round1=float(d.round1.iloc[ii[k]]) if hit else np.nan,
                                 round2=float(d.round2.iloc[ii[k]]) if hit else np.nan, fwhm=fw))
        print(f, len(miss), "missed", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(CAN / "gxflux_missed.csv", index=False)
    o = df[df["mode"] == "open"]
    p = df[df["mode"] == "protocol"]
    summ = dict(n_missed=int(len(o)), threshold=dict(raw=thr[RAW], gxflux=thr[GXF]),
                protocol_detected=int(p.detected.sum()), protocol_above_thr=int(p.above_thr.sum()),
                open_detected=int(o.detected.sum()), open_above_thr=int(o.above_thr.sum()),
                open_sharp_gt1=int((o.sharp > 1.0).sum()), open_round_out=int(((o.round1.abs() > 1) | (o.round2.abs() > 1)).sum()),
                open_sharp_median=float(o.sharp.median()), fwhm_used=sorted(set(np.round(df.fwhm, 2))))
    json.dump(summ, open(CAN / "gxflux_missed.json", "w"), indent=1)
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
