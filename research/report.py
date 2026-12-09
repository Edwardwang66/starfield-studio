"""Score a run written by run.py (plan: experiment_plan_background_blur.md).

T1 faint-star detection (injected single stars) and T2 close-pair resolution (injected pairs), both with the same
DAOStarFinder at an equal false-alarm rate estimated on the inverted image; guardrails; per-frame bootstrap.
Writes out/runs/<run>/REPORT.md, summary.csv, t1_recovery.csv, t2_resolution.csv, per_frame.csv, figures.

usage:  uv run python report.py --run main --split dev,val [--select]
        uv run python report.py --run tune --split val --raw pr+none
"""
import argparse
import json
import math
import sys

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from syseval.config import OUT, SPLITS, P

NBOOT = 1000


class Run:
    def __init__(self, run, frames):
        self.dir = OUT / "runs" / run
        fd = self.dir / "frames"
        self.frames = [f for f in frames if (fd / f / "measurements.csv").exists()]
        self.meas = pd.concat([pd.read_csv(fd / f / "measurements.csv") for f in self.frames], ignore_index=True)
        self.cfgs = list(dict.fromkeys(self.meas.cfg))
        self.inj = {f: pd.read_csv(fd / f / "injections.csv") for f in self.frames}
        self.flux = {f: pd.read_csv(fd / f / "inj_flux.csv") for f in self.frames}
        self.area = {f: json.load(open(fd / f / "frame.json"))["area_mp"] for f in self.frames}
        self._c = {}

    suffix = ""          # "" = fixed fwhm protocol, "_a" = auto fwhm protocol

    def cat(self, f, cfg, kind):
        k = (f, cfg, kind)
        if k not in self._c:
            self._c[k] = pd.read_csv(self.dir / "frames" / f / f"{cfg}__{kind}{self.suffix}.csv")
        return self._c[k]


# ----------------------------------------------------------------------------- operating point

def far_neg(run, cfg, raw):
    """Inverted-image scores far from real stars (raw detections >= fa_star_score), pooled over frames."""
    out = []
    for f in run.frames:
        n = run.cat(f, cfg, "neg")
        st = run.cat(f, raw, "base")
        st = st[st.score >= P.fa_star_score][["x", "y"]].values
        if len(n) and len(st):
            d, _ = cKDTree(st).query(n[["x", "y"]].values)
            n = n[d > P.fa_star_radius]
        out.append(n.score.values)
    return np.sort(np.concatenate(out))[::-1]


def eq_threshold(run, cfg, raw):
    """Lowest threshold at which the far-from-star inverted-image detections stay within fa_budget per MP."""
    s = far_neg(run, cfg, raw)
    n_allowed = int(math.floor(P.fa_budget * sum(run.area.values()) + 1e-9))
    return P.det_low if len(s) <= n_allowed else float(s[n_allowed]) + 1e-9


def cut(df, t):
    """Detections above threshold t (sigma_n units), or above the tutorial 5 x global std when t is None."""
    if t is None:
        return df[df.score >= P.det_default * df.g2n] if len(df) else df
    return df[df.score >= t]


# ----------------------------------------------------------------------------- matching helpers

def match_singles(xy, det):
    """One-to-one, detections in descending score claim the nearest unclaimed injection within match_r."""
    found = np.zeros(len(xy), bool)
    pos = np.full((len(xy), 2), np.nan)
    if len(det) == 0 or len(xy) == 0:
        return found, pos
    tree = cKDTree(xy)
    dd, _ = tree.query(det[["x", "y"]].values, distance_upper_bound=P.match_r)
    for x, y in det[np.isfinite(dd)].sort_values("score", ascending=False)[["x", "y"]].values:
        idx = [j for j in tree.query_ball_point([x, y], P.match_r) if not found[j]]
        if idx:
            j = min(idx, key=lambda k: math.hypot(xy[k, 0] - x, xy[k, 1] - y))
            found[j] = True
            pos[j] = (x, y)
    return found, pos


def near_any(points, det, r):
    if len(det) == 0 or len(points) == 0:
        return np.zeros(len(points), bool)
    d, _ = cKDTree(det[["x", "y"]].values).query(points, distance_upper_bound=r)
    return np.isfinite(d)


def snr50(levels, rec):
    lv, r = np.asarray(levels, float), np.asarray(rec, float)
    if not np.isfinite(r).all() or r[-1] < 0.5:
        return np.nan
    if r[0] >= 0.5:
        return lv[0]
    i = max(k for k in range(len(r) - 1) if r[k] < 0.5)
    t = (0.5 - r[i]) / max(r[i + 1] - r[i], 1e-9)
    return float(np.exp(np.log(lv[i]) + t * (np.log(lv[i + 1]) - np.log(lv[i]))))


def s50(seps, frac):
    s, fr = np.asarray(seps, float), np.asarray(frac, float)
    if not np.isfinite(fr).all() or fr[-1] < 0.5:
        return np.nan
    if fr[0] >= 0.5:
        return s[0]
    i = max(k for k in range(len(fr) - 1) if fr[k] < 0.5)
    t = (0.5 - fr[i]) / max(fr[i + 1] - fr[i], 1e-9)
    return float(s[i] + t * (s[i + 1] - s[i]))


# ----------------------------------------------------------------------------- T1 / T2 per frame counts

def t1_counts(run, thr):
    """Per (cfg, frame): found flags and positions of single injections; exclusion = confused in any cfg."""
    found, pos = {}, {}
    excl = {f: np.zeros(int((run.inj[f].kind == "single").sum()), bool) for f in run.frames}
    for cfg in run.cfgs:
        for f in run.frames:
            S = run.inj[f][run.inj[f].kind == "single"]
            xy = S[["x", "y"]].values
            di = run.cat(f, cfg, "inj")
            db = run.cat(f, cfg, "base")
            found[cfg, f], pos[cfg, f] = match_singles(xy, cut(di, thr[cfg]))
            excl[f] |= near_any(xy, cut(db, thr[cfg]), P.match_r)
    return found, pos, excl


def t2_counts(run, thr):
    """Per (cfg, frame): resolved flag per pair site, split flag per control; exclusions shared by all cfgs."""
    res, split = {}, {}
    pairs, ctrls = {}, {}
    for f in run.frames:
        T = run.inj[f]
        a = T[(T.kind == "pair") & (T.comp == 0)].set_index("site")
        b = T[(T.kind == "pair") & (T.comp == 1)].set_index("site").loc[a.index]
        pairs[f] = dict(p0=a[["x", "y"]].values, p1=b[["x", "y"]].values, sep=a.sep.values, ratio=a.ratio.values,
                        mid=(a[["x", "y"]].values + b[["x", "y"]].values) / 2)
        ctrls[f] = T[T.kind == "control"][["x", "y"]].values
    exp = {f: np.zeros(len(pairs[f]["sep"]), bool) for f in run.frames}
    exc = {f: np.zeros(len(ctrls[f]), bool) for f in run.frames}
    for cfg in run.cfgs:
        for f in run.frames:
            pr = pairs[f]
            di = cut(run.cat(f, cfg, "inj"), thr[cfg])
            db = cut(run.cat(f, cfg, "base"), thr[cfg])
            r = np.clip(0.4 * pr["sep"], 1.0, 2.0)
            n = len(pr["sep"])
            if len(di):
                ti = cKDTree(di[["x", "y"]].values)
                c0 = ti.query_ball_point(pr["p0"], r)
                c1 = ti.query_ball_point(pr["p1"], r)
                res[cfg, f] = np.array([any(u != v for u in a_ for v in b_) for a_, b_ in zip(c0, c1)], bool)
                split[cfg, f] = ti.query_ball_point(ctrls[f], P.split_radius, return_length=True) >= 2
            else:
                res[cfg, f] = np.zeros(n, bool)
                split[cfg, f] = np.zeros(len(ctrls[f]), bool)
            if len(db):
                tb = cKDTree(db[["x", "y"]].values)
                exp[f] |= tb.query_ball_point(pr["mid"], pr["sep"] / 2 + 3, return_length=True) > 0
                exc[f] |= tb.query_ball_point(ctrls[f], P.split_radius, return_length=True) > 0
    return res, split, pairs, exp, exc


# ----------------------------------------------------------------------------- pooled metrics on count matrices

class Counts:
    """Per-frame count matrices, so pooled / per-frame / bootstrap metrics are matrix products."""
    def __init__(self, run, found, excl, res, pairs, exp):
        self.nf = len(run.frames)
        lv = np.array(P.inj_snr)
        seps = np.array(P.pair_seps)
        keys = (None,) + tuple(P.pair_ratios)
        self.N1 = np.zeros((self.nf, len(lv)))
        self.K1 = {c: np.zeros((self.nf, len(lv))) for c in run.cfgs}
        self.N2 = {r: np.zeros((self.nf, len(seps))) for r in keys}
        self.K2 = {(c, r): np.zeros((self.nf, len(seps))) for c in run.cfgs for r in keys}
        for i, f in enumerate(run.frames):
            snr = run.inj[f][run.inj[f].kind == "single"].snr.values
            ok = ~excl[f]
            for j, l in enumerate(lv):
                sel = (snr == l) & ok
                self.N1[i, j] = sel.sum()
                for c in run.cfgs:
                    self.K1[c][i, j] = found[c, f][sel].sum()
            pr = pairs[f]
            for r in keys:
                rsel = np.ones(len(pr["sep"]), bool) if r is None else np.isclose(pr["ratio"], r)
                for j, sp in enumerate(seps):
                    sel = (pr["sep"] == sp) & ~exp[f] & rsel
                    self.N2[r][i, j] = sel.sum()
                    for c in run.cfgs:
                        self.K2[c, r][i, j] = res[c, f][sel].sum()

    @staticmethod
    def _rate(W, K, N):
        num, den = W @ K, W @ N
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(den > 0, num / den, np.nan)

    def t1(self, c, W):
        R = self._rate(np.atleast_2d(W), self.K1[c], self.N1)
        return R, np.array([snr50(P.inj_snr, r) for r in R])

    def t2(self, c, W, ratio=None):
        R = self._rate(np.atleast_2d(W), self.K2[c, ratio], self.N2[ratio])
        return R, np.array([s50(P.pair_seps, r) for r in R])


def dmag(a, b):
    return 2.5 * np.log10(a / b) if np.isfinite(a) and np.isfinite(b) else np.nan


# ----------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="main")
    ap.add_argument("--split", default="dev,val")
    ap.add_argument("--frames", default="")
    ap.add_argument("--raw", default="none+none", help="reference configuration for deltas and the FA anchor")
    ap.add_argument("--select", action="store_true", help="apply the pre-registered selection rule")
    ap.add_argument("--protocol", default="auto", choices=["fixed", "auto"],
                    help="detector fwhm: fixed 5.4 px, or measured on each output image (standard usage)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    frames = a.frames.split(",") if a.frames else [f for s in a.split.split(",") for f in SPLITS[s]]
    run = Run(a.run, frames)
    run.suffix = "_a" if a.protocol == "auto" else ""
    tag = "" if a.protocol == "auto" else "_fixed"
    RAW = a.raw
    assert RAW in run.cfgs, f"{RAW} not in run"
    rng = np.random.default_rng(P.seed)

    anchor = P.fa_budget
    thr_eq = {c: eq_threshold(run, c, RAW) for c in run.cfgs}
    thr_def = {c: None for c in run.cfgs}           # None = tutorial 5 x global std, per catalogue (5 * g2n)
    ops = {"eq": thr_eq, "default": thr_def}

    out, rec_rows, res_rows, pf_rows = [], [], [], []
    T = {}
    for op, thr in ops.items():
        found, pos, excl = t1_counts(run, thr)
        res, split, pairs, exp, exc = t2_counts(run, thr)
        T[op] = (found, pos, excl, res, split, pairs, exp, exc)

    found, pos, excl, res, split, pairs, exp, exc = T["eq"]
    C = Counts(run, found, excl, res, pairs, exp)
    nf = len(run.frames)
    ALL = np.ones(nf)
    EYE = np.eye(nf)
    WB = np.array([np.bincount(rng.integers(0, nf, nf), minlength=nf) for _ in range(NBOOT)], float)
    base1 = {c: (C.t1(c, ALL)[0][0], C.t1(c, ALL)[1][0]) for c in run.cfgs}
    base2 = {c: (C.t2(c, ALL)[0][0], C.t2(c, ALL)[1][0]) for c in run.cfgs}
    raw_b1, raw_b2 = C.t1(RAW, WB)[1], C.t2(RAW, WB)[1]
    raw_f1, raw_f2 = C.t1(RAW, EYE)[1], C.t2(RAW, EYE)[1]
    with np.errstate(invalid="ignore", divide="ignore"):
        boots = {c: dict(dm=2.5 * np.log10(raw_b1 / C.t1(c, WB)[1]), ds=raw_b2 - C.t2(c, WB)[1]) for c in run.cfgs}
        perf = {c: (2.5 * np.log10(raw_f1 / C.t1(c, EYE)[1]), raw_f2 - C.t2(c, EYE)[1]) for c in run.cfgs}

    # bright stars for the fragment guardrail (raw positions)
    bright = {f: run.cat(f, RAW, "base") for f in run.frames}
    bright = {f: b[b.score >= P.bright_score][["x", "y"]].values for f, b in bright.items()}

    def fragments(cfg):
        n = 0
        for f in run.frames:
            db = run.cat(f, cfg, "base")
            db = db[db.score >= thr_eq[cfg]]
            if len(db) and len(bright[f]):
                d, _ = cKDTree(bright[f]).query(db[["x", "y"]].values)
                n += int(((d > 3) & (d <= P.frag_radius)).sum())
        return n

    frag_raw = max(fragments(RAW), 1)
    fd, _, xd, rd, _, pd_, ed, _ = T["default"]
    CD = Counts(run, fd, xd, rd, pd_, ed)
    for c in run.cfgs:
        m = run.meas[run.meas.cfg == c]
        rec, sn = base1[c]
        frac, sp = base2[c]
        sn_raw, sp_raw = base1[RAW][1], base2[RAW][1]
        # per-frame deltas
        d1s, d2s = perf[c]
        for f, d1, d2 in zip(run.frames, d1s, d2s):
            pf_rows.append(dict(cfg=c, fid=f, dmag=d1, ds50=d2))
        better1, worse1 = int(np.nansum(d1s > 0.02)), int(np.nansum(d1s < -0.02))
        better2, worse2 = int(np.nansum(d2s > 0.1)), int(np.nansum(d2s < -0.1))
        # guardrails
        ratios = []
        for f in run.frames:
            S = run.inj[f][run.inj[f].kind == "single"].reset_index(drop=True)
            fx = run.flux[f]
            ok = np.abs(fx[RAW].values) > 0
            ratios.append(pd.DataFrame(dict(snr=S.snr.values[ok], r=(fx[c].values / fx[RAW].values)[ok])))
        ratios = pd.concat(ratios)
        flux_dev = max(abs(ratios[ratios.snr == lv].r.median() - 1) for lv in P.inj_snr if lv >= 6.5)
        e_c, e_r = [], []
        for f in run.frames:
            S = run.inj[f][run.inj[f].kind == "single"][["x", "y"]].values
            both = found[c, f] & found[RAW, f] & ~excl[f]
            e_c.append(np.hypot(*(pos[c, f][both] - S[both]).T))
            e_r.append(np.hypot(*(pos[RAW, f][both] - S[both]).T))
        e_c, e_r = np.concatenate(e_c), np.concatenate(e_r)
        cen_c = float(np.median(e_c)) if len(e_c) else np.nan
        cen_r = float(np.median(e_r)) if len(e_r) else np.nan
        sr = lambda cc: (sum(split[cc, f][~exc[f]].sum() for f in run.frames) /
                         max(sum((~exc[f]).sum() for f in run.frames), 1))
        split_c, split_r = sr(c), sr(RAW)
        fr_ratio = fragments(c) / frag_raw
        star_flux = float(m.star_flux_ratio.mean())
        ring = float(m.star_ring.mean())
        guards = {
            "star flux": abs(star_flux - 1) <= P.g_flux,
            "inj. flux": flux_dev <= P.g_flux,
            "centroid": (not np.isfinite(cen_c)) or cen_c - cen_r <= P.g_centroid,
            "dark ring": ring >= P.g_ring,
            "false splits": split_c - split_r <= P.g_split,
            "fragments": fr_ratio <= P.g_frag,
        }
        bdm, bds = boots[c]["dm"], boots[c]["ds"]
        i6 = P.pair_seps.index(6.0)
        dm_v = dmag(sn_raw, sn)
        ds_v = sp_raw - sp if np.isfinite(sp_raw) and np.isfinite(sp) else np.nan
        dfrac6 = frac[i6] - base2[RAW][0][i6]
        row = dict(cfg=c, B=c.split("+")[0], I=c.split("+")[1], thr_eq=thr_eq[c],
                   snr50=sn, dmag=dm_v, dmag_lo=np.nanpercentile(bdm, 2.5), dmag_hi=np.nanpercentile(bdm, 97.5),
                   t1_better=better1, t1_worse=worse1,
                   s50=sp, ds50=ds_v, ds50_lo=np.nanpercentile(bds, 2.5), ds50_hi=np.nanpercentile(bds, 97.5),
                   frac6=frac[i6], dfrac6=dfrac6, t2_better=better2, t2_worse=worse2,
                   s50_r1=C.t2(c, ALL, P.pair_ratios[0])[1][0],
                   s50_r3=C.t2(c, ALL, P.pair_ratios[1])[1][0],
                   star_flux=star_flux, inj_flux_dev=flux_dev, cen=cen_c, cen_raw=cen_r, ring=ring,
                   split=split_c, split_raw=split_r, frag_ratio=fr_ratio,
                   guards_ok=all(guards.values()), guards_fail=", ".join(k for k, v in guards.items() if not v),
                   fwhm_major=float(m.star_fwhm_major.mean()), fwhm_minor=float(m.star_fwhm_minor.mean()),
                   bg_flat=float(m.bg_flat.mean()), sec=float((m.t_B + m.t_I).mean()))
        # default 5-sigma supplement
        row["snr50_5s"] = CD.t1(c, ALL)[1][0]
        row["s50_5s"] = CD.t2(c, ALL)[1][0]
        row["v_t1"] = ("deeper" if dm_v >= 0.10 and better1 > worse1 else "shallower" if dm_v <= -0.10 else "≈") \
            if np.isfinite(dm_v) else "—"
        row["v_t2"] = ("sharper" if ds_v >= 0.5 and dfrac6 >= 0.10 else "blurrier" if ds_v <= -0.5 else "≈") \
            if np.isfinite(ds_v) else "—"
        out.append(row)
        for lv, r_ in zip(P.inj_snr, rec):
            rec_rows.append(dict(cfg=c, snr=lv, recovery=r_))
        for s_, fr_ in zip(P.pair_seps, frac):
            res_rows.append(dict(cfg=c, sep=s_, ratio="all", resolved=fr_))
        for ratio in P.pair_ratios:
            for s_, fr_ in zip(P.pair_seps, C.t2(c, ALL, ratio)[0][0]):
                res_rows.append(dict(cfg=c, sep=s_, ratio=f"{ratio:.2f}", resolved=fr_))

    S = pd.DataFrame(out)
    S.to_csv(run.dir / f"summary{tag}.csv", index=False)
    pd.DataFrame(rec_rows).to_csv(run.dir / f"t1_recovery{tag}.csv", index=False)
    pd.DataFrame(res_rows).to_csv(run.dir / f"t2_resolution{tag}.csv", index=False)
    pd.DataFrame(pf_rows).to_csv(run.dir / f"per_frame{tag}.csv", index=False)

    sel = None
    if a.select:
        bc = S[(S.I == "none") & (S.B != "none") & S.guards_ok].sort_values("dmag", ascending=False)
        b_star = bc.B.iloc[0] if len(bc) else "none"
        ic = S[(S.B == b_star) & (S.I != "none") & S.guards_ok].sort_values(["ds50", "dfrac6"], ascending=False)
        i_star = ic.I.iloc[0] if len(ic) else "none"
        sel = dict(B=b_star, I=i_star, final=f"{b_star}+{i_star}", frames=run.frames,
                   rule="B: best dmag among I=none rows passing guardrails; I: best ds50 among B*+I rows passing guardrails")
        json.dump(sel, open(run.dir / f"selection{tag}.json", "w"), indent=1, ensure_ascii=False)

    figures(run, S, pd.DataFrame(rec_rows), pd.DataFrame(res_rows), RAW, sel, tag)
    write_report(run, S, pd.DataFrame(rec_rows), pd.DataFrame(res_rows), RAW, anchor, sel, tag, a.protocol)
    print((run.dir / f"REPORT{tag}.md").read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- output

def f_(x, nd=2):
    return "—" if x is None or (isinstance(x, (float, np.floating)) and not np.isfinite(x)) else f"{x:.{nd}f}"


def figures(run, S, R1, R2, RAW, sel, tag=""):
    b_star = sel["B"] if sel else ("pr" if "pr+none" in run.cfgs else RAW.split("+")[0])
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.5))
    for cfg in [c for c in run.cfgs if c.endswith("+none")]:
        r = R1[R1.cfg == cfg]
        axs[0].plot(r.snr, r.recovery, "o-", lw=2.2 if cfg == RAW else 1.2, color="k" if cfg == RAW else None, label=cfg)
    axs[0].set_xscale("log")
    axs[0].set_xticks(P.inj_snr)
    axs[0].set_xticklabels([f"{v:g}" for v in P.inj_snr])
    axs[0].minorticks_off()
    axs[0].axhline(0.5, color="grey", ls=":")
    axs[0].set_xlabel("injected star SNR on the raw frame")
    axs[0].set_ylabel("recovered fraction")
    axs[0].set_title("T1 faint-star detection (background methods, equal false alarms)")
    axs[0].legend(fontsize=8)
    for cfg in [c for c in run.cfgs if c.startswith(b_star + "+")] + ([RAW] if not RAW.startswith(b_star + "+") else []):
        r = R2[(R2.cfg == cfg) & (R2.ratio == "all")]
        axs[1].plot(r.sep, r.resolved, "o-", lw=2.2 if cfg == RAW else 1.2, color="k" if cfg == RAW else None, label=cfg)
    axs[1].axhline(0.5, color="grey", ls=":")
    axs[1].set_xlabel("pair separation (px)")
    axs[1].set_ylabel("resolved fraction")
    axs[1].set_title("T2 close-pair resolution (blur methods, equal false alarms)")
    axs[1].legend(fontsize=8)
    for ax in axs:
        ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(run.dir / f"fig_t1_t2{tag}.png", dpi=130)
    plt.close(fig)


def write_report(run, S, R1, R2, RAW, anchor, sel, tag="", protocol="auto"):
    Si = S.set_index("cfg")
    L = ["# Background + blur: downstream evaluation (generated)", "",
         f"Frames ({len(run.frames)}): {', '.join(f[4:] for f in run.frames)}",
         f"Reference: `{RAW}`. Detector: DAOStarFinder (fwhm {'= measured FWHM of bright stars in each output' if protocol == 'auto' else 'fixed 5.4 px'}, "
         f"min_separation {P.dao_min_separation:g}).",
         f"Equal false alarms: inverted-frame detections away from real stars (beyond {P.fa_star_radius:g} px of ≥{P.fa_star_score:g}σ reference stars) ≤ {anchor:g} per MP; "
         "scores in units of the robust noise σ_n; each threshold is thr_eq in summary.csv.",
         "Δm = 2.5·log10(SNR50_ref / SNR50_cfg), positive = fainter stars found; Δs50 = s50_ref − s50_cfg (px), positive = closer pairs resolved. "
         "Brackets: 95% interval, bootstrap over frames.", ""]
    if sel:
        L += [f"**Selection (pre-registered rule)**: B* = `{sel['B']}`, I* = `{sel['I']}`, system = `{sel['final']}`.", ""]

    def table(rows, title):
        out = [f"## {title}", "",
               "| Config | T1 SNR50 | T1 Δm mag [95%] | frames better/worse | T2 s50 px | T2 Δs50 px [95%] | resolved at 6 px | frames better/worse | Guardrails | Verdict T1 / T2 |",
               "|---|---|---|---|---|---|---|---|---|---|"]
        for c in rows:
            r = Si.loc[c]
            out.append(f"| {c} | {f_(r.snr50)} | {f_(r.dmag)} [{f_(r.dmag_lo)}, {f_(r.dmag_hi)}] | {r.t1_better}/{r.t1_worse} | "
                       f"{f_(r.s50)} | {f_(r.ds50)} [{f_(r.ds50_lo)}, {f_(r.ds50_hi)}] | {f_(r.frac6)} | {r.t2_better}/{r.t2_worse} | "
                       f"{'pass' if r.guards_ok else '✗ ' + r.guards_fail} | {'reference' if c == RAW else r.v_t1 + ' / ' + r.v_t2} |")
        return out + [""]

    b_rows = [c for c in run.cfgs if c.endswith("+none")]
    b_star = sel["B"] if sel else ("pr" if "pr+none" in run.cfgs else RAW.split("+")[0])
    i_rows = [c for c in run.cfgs if c.startswith(b_star + "+")]
    i_rows0 = [c for c in run.cfgs if c.startswith("none+") and c not in b_rows]
    L += table(b_rows, "Background modules (I = none): T1 first")
    L += table(i_rows, f"Blur modules (B = {b_star}): T2 first")
    if i_rows0 and b_star != "none":
        L += table(["none+none"] + i_rows0 if "none+none" in run.cfgs else i_rows0, "Blur modules (B = none: does the conclusion depend on upstream?)")
    L += table(run.cfgs, "All configurations")
    L += ["## Guardrails and diagnostics", "",
          "| Config | Bright-star flux | Max injected-flux change | Centroid error / ref px | Dark ring | False splits / ref | Fragments ×raw | Bright-star FWHM major/minor | Background P90−P10 % | s/frame |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in run.cfgs:
        r = Si.loc[c]
        L.append(f"| {c} | {f_(r.star_flux, 3)} | {f_(100 * r.inj_flux_dev, 1)}% | {f_(r.cen)} / {f_(r.cen_raw)} | "
                 f"{f_(100 * r.ring, 1)}% | {f_(100 * r.split, 1)}% / {f_(100 * r.split_raw, 1)}% | {f_(r.frag_ratio)} | "
                 f"{f_(r.fwhm_major)} / {f_(r.fwhm_minor)} | {f_(r.bg_flat, 1)} | {f_(r.sec, 1)} |")
    L += ["", "## T1 recovery (equal false alarms) by injected SNR", "",
          "| Config | " + " | ".join(f"SNR {v:g}" for v in P.inj_snr) + " |", "|---|" + "---|" * len(P.inj_snr)]
    for c in run.cfgs:
        L.append(f"| {c} | " + " | ".join(f_(v) for v in R1[R1.cfg == c].recovery) + " |")
    L += ["", "## T2 resolved fraction (equal false alarms, both ratios) by separation", "",
          "| Config | " + " | ".join(f"{s:g} px" for s in P.pair_seps) + " | s50 (1:1) | s50 (1:3) |",
          "|---|" + "---|" * (len(P.pair_seps) + 2)]
    for c in run.cfgs:
        L.append(f"| {c} | " + " | ".join(f_(v) for v in R2[(R2.cfg == c) & (R2.ratio == "all")].resolved) +
                 f" | {f_(Si.loc[c].s50_r1)} | {f_(Si.loc[c].s50_r3)} |")
    L += ["", "## Supplement: tutorial usage (threshold = 5 × global sigma-clipped std; not used for decisions)", "", "| Config | T1 SNR50 @5σ | T2 s50 @5σ |", "|---|---|---|"]
    for c in run.cfgs:
        L.append(f"| {c} | {f_(Si.loc[c].snr50_5s)} | {f_(Si.loc[c].s50_5s)} |")
    L += ["", f"![T1 and T2](fig_t1_t2{tag}.png)", ""]
    (run.dir / f"REPORT{tag}.md").write_text(chr(10).join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
