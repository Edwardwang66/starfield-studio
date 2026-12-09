"""Check the numbers printed in the report against the result files in results/ (or in a fresh out/ run).

    uv run tools/check_report_numbers.py                  # reference results shipped in results/
    uv run tools/check_report_numbers.py --runs out/runs  # your own runs (noise72, gx72, chain; out/main, out/background)

Each line: where the number appears in the report, the value printed there, the value recomputed from the CSV
files (rounded the same way), and OK / DIFF. The background and blur rows of Table 3 are checked when your own
main run is present (`reproduce.py main` writes out/main).
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
E2_BINS = ("2-4", "4-6", "6-10")          # Canon stars at phone SNR 2-10
SEEDS = [f"none+cnn_s{i}" for i in range(3)]
FLUX_SEEDS = [f"none+cnnflux_s{i}_sig2" for i in range(3)]


class Run:
    def __init__(self, d):
        self.d = Path(d)

    def csv(self, name):
        return pd.read_csv(self.d / name)

    def s(self, cfg, col, fa="negsym"):
        S = self.csv(f"summary{'_negsym' if fa == 'negsym' else ''}.csv").set_index("cfg")
        return float(S.loc[cfg, col])

    def tut(self, cfg, col, fa="negsym"):
        S = self.csv(f"tutorial_threshold{'_negsym' if fa == 'negsym' else ''}.csv").set_index("cfg")
        return float(S.loc[cfg, col])

    def e2(self, cfg, fa="negsym"):
        e = self.csv(f"e2_{fa}_main.csv")
        e = e[e.bin.isin(E2_BINS)]
        return int(e[e.cfg == cfg].k.sum())

    def e2n(self, cfg="none+none", fa="negsym"):
        e = self.csv(f"e2_{fa}_main.csv")
        return int(e[(e.cfg == cfg) & e.bin.isin(E2_BINS)].n.sum())

    def rec(self, cfg, snr, fa="negsym"):
        r = self.csv(f"t1_recovery{'_negsym' if fa == 'negsym' else ''}.csv")
        return float(r[(r.cfg == cfg) & (r.snr == snr)].recovery.iloc[0])

    def guards(self, cfg, fa="negsym"):
        S = self.csv(f"summary{'_negsym' if fa == 'negsym' else ''}.csv").set_index("cfg")
        g = S.loc[cfg, "guards_fail"]
        return "pass" if not isinstance(g, str) or not g.strip() else g


def mean(xs):
    return sum(xs) / len(xs)


def fmt(v, kind):
    if isinstance(v, str):
        return v
    if kind == "int":
        return f"{int(round(v))}"
    if kind == "pct":
        return f"{100 * v:.0f}%"
    if kind == "pct1":
        return f"{100 * v:.1f}%"
    if kind.startswith("+"):
        return f"{v:+.{int(kind[1:])}f}"
    return f"{v:.{int(kind)}f}"


def checks(noise, gx, chain, bg_dir=None, main_dir=None):
    C = []
    add = lambda where, printed, fn, kind: C.append((where, printed, fn, kind))
    # ---------------------------------------------------------------- Table 4, background accuracy (columns A, B)
    if bg_dir is not None and (bg_dir / "A_summary.json").exists():
        A = json.load(open(bg_dir / "A_summary.json"))["median"]
        Bs = json.load(open(bg_dir / "B_summary.json"))["median"]
        for name, key, a, b, fl in (("poly2", "poly2", "9.08%", "7.71%", "1.40%"),
                                    ("GraXpert BGE", "graxpert", "4.70%", "24.46%", "6.71%"),
                                    ("P+R (ours)", "poly2_tps", "1.72%", "2.36%", "0.66%")):
            add(f"Tab.4 {name}: A, simulated skies", a, lambda k=key: f"{A['bg_err_rel'][k]:.2f}%", "")
            add(f"Tab.4 {name}: B, our phone frames", b, lambda k=key: f"{Bs['err'][k]:.2f}%", "")
            add(f"Tab.4 {name}: star flux change (A)", fl, lambda k=key: f"{A['dflux_raw'][k]:.2f}%", "")
    # ---------------------------------------------------------------- Table 3, background and blur rows (main run)
    if main_dir is not None and (main_dir / "runs" / "test" / "summary.csv").exists():
        bgr, dbl = Run(main_dir / "runs" / "test"), Run(main_dir / "runs" / "dblr_test")
        t1r = lambda rname, c: int((lambda e: e[(e.cfg == c) & e.bin.isin(E2_BINS)].k.sum())(
            pd.read_csv(main_dir / "canon" / f"t1_real_{rname}_main.csv")))
        t = "Tab.3 main run"
        add(f"{t}: raw SNR50", "3.88", lambda: bgr.s("none+none", "snr50", "paper"), "2")
        add(f"{t}: raw SNR50 (tutorial)", "4.63", lambda: bgr.tut("none+none", "snr50", "paper"), "2")
        add(f"{t}: raw Canon stars", "148", lambda: t1r("test", "none+none"), "int")
        for name, run, rname, cfg, dm, tu, e2, ds, f6, flux, g in (
                ("poly2", bgr, "test", "poly2+none", "+0.07", "+0.21", "197", "0.00", "83%", "1.00", "pass"),
                ("GraXpert BGE", bgr, "test", "gx+none", "+0.08", "+0.16", "195", "0.00", "83%", "1.00", "pass"),
                ("P+R", bgr, "test", "pr+none", "+0.08", "+0.28", "200", "0.00", "83%", "1.00", "pass"),
                ("Wiener", dbl, "dblr_test", "none+wglob", "-0.06", "+0.01", "154", "-0.04", "88%", "1.02", "fragments"),
                ("GraXpert deconv.", dbl, "dblr_test", "none+gxdec", "+0.24", "+0.41", "258", "+0.73", "98%", "0.34",
                 "star flux, inj. flux"),
                ("gxflux", dbl, "dblr_test", "none+gxflux@2", "+0.19", "+0.32", "209", "+0.64", "97%", "0.99", "pass")):
            p = f"{t}, {name}"
            add(f"{p}: Δm main", dm, lambda r=run, c=cfg: r.s(c, "dmag", "paper"), "+2")
            add(f"{p}: Δm tutorial", tu, lambda r=run, c=cfg: r.tut(c, "dmag", "paper"), "+2")
            add(f"{p}: Canon stars found", e2, lambda rn=rname, c=cfg: t1r(rn, c), "int")
            add(f"{p}: Δs50", ds, lambda r=run, c=cfg: r.s(c, "ds50", "paper"), "+2" if ds[0] in "+-" else "2")
            add(f"{p}: 6 px resolved", f6, lambda r=run, c=cfg: r.s(c, "frac6", "paper"), "pct")
            add(f"{p}: bright-star flux", flux, lambda r=run, c=cfg: r.s(c, "star_flux", "paper"), "2")
            add(f"{p}: guardrails failed", g, lambda r=run, c=cfg: r.guards(c, "paper"), "")
    # ---------------------------------------------------------------- Table 2, tuning on the validation split
    V = pd.read_csv(REPO.parent / "downstream_eval" / "analysis" / "dblr_val_summary.csv").set_index("cfg")
    t = "Tab.2 (val)"
    for sig, ds in (("1", "+0.97"), ("1.5", "+1.07"), ("2", "+1.07")):
        add(f"{t}: gxflux sigma={sig} px, Δs50", ds, lambda c=f"none+gxflux@{sig}": float(V.loc[c, "ds50"]), "+2")
        add(f"{t}: gxflux sigma={sig} px, guardrails", "pass",
            lambda c=f"none+gxflux@{sig}": "pass" if V.loc[c, "guards_ok"] else V.loc[c, "guards_fail"], "")
    add(f"{t}: 6 px pairs resolved, gxflux sigma 2 vs 1.5", "94% vs 93%",
        lambda: f"{V.loc['none+gxflux@2', 'frac6']:.0%} vs {V.loc['none+gxflux@1.5', 'frac6']:.0%}", "")
    add(f"{t}: single stars split on raw", "1.1%", lambda: float(V.loc["none+none", "split"]), "pct1")
    # ---------------------------------------------------------------- Table 3, noise rows (symmetric rule)
    t = "Tab.3 noise"
    add(f"{t}: raw SNR50 (main)", "3.82", lambda: noise.s("none+none", "snr50"), "2")
    add(f"{t}: raw SNR50 (tutorial)", "4.65", lambda: noise.tut("none+none", "snr50"), "2")
    add(f"{t}: raw Canon stars found / total", "163 / 859", lambda: f"{noise.e2('none+none')} / {noise.e2n()}", "")
    add(f"{t}: raw s50", "4.98", lambda: noise.s("none+none", "s50"), "2")
    add(f"{t}: raw 6 px resolved", "82%", lambda: noise.s("none+none", "frac6"), "pct")
    for name, cfg, vals in (
            ("starlet white noise", "none+starletw_k5",
             dict(dm="-0.05", lo="-0.10", hi="0.00", tu="+0.06", tlo="-0.01", thi="0.11", e2="143", ds="0.00",
                  dslo="-0.12", dshi="0.08", f6="76%", flux="1.01", g="inj. flux")),
            ("starlet per scale (ours)", "none+starlet_k4",
             dict(dm="+0.13", lo="0.08", hi="0.19", tu="+0.36", tlo="0.19", thi="0.48", e2="380", ds="-0.11",
                  dslo="-0.18", dshi="-0.03", f6="78%", flux="1.00", g="inj. flux"))):
        p = f"{t}, {name}"
        add(f"{p}: Δm main", vals["dm"], lambda c=cfg: noise.s(c, "dmag"), "+2")
        add(f"{p}: Δm main 95% low", vals["lo"], lambda c=cfg: noise.s(c, "dmag_lo"), "2")
        add(f"{p}: Δm main 95% high", vals["hi"], lambda c=cfg: noise.s(c, "dmag_hi"), "2")
        add(f"{p}: Δm tutorial", vals["tu"], lambda c=cfg: noise.tut(c, "dmag"), "+2")
        add(f"{p}: Δm tutorial 95% low", vals["tlo"], lambda c=cfg: noise.tut(c, "dmag_lo"), "2")
        add(f"{p}: Δm tutorial 95% high", vals["thi"], lambda c=cfg: noise.tut(c, "dmag_hi"), "2")
        add(f"{p}: Canon stars found", vals["e2"], lambda c=cfg: noise.e2(c), "int")
        add(f"{p}: Δs50", vals["ds"], lambda c=cfg: noise.s(c, "ds50"), "2")
        add(f"{p}: Δs50 95% low", vals["dslo"], lambda c=cfg: noise.s(c, "ds50_lo"), "2")
        add(f"{p}: Δs50 95% high", vals["dshi"], lambda c=cfg: noise.s(c, "ds50_hi"), "2")
        add(f"{p}: 6 px resolved", vals["f6"], lambda c=cfg: noise.s(c, "frac6"), "pct")
        add(f"{p}: bright-star flux", vals["flux"], lambda c=cfg: noise.s(c, "star_flux"), "2")
        add(f"{p}: guardrails failed", vals["g"], lambda c=cfg: noise.guards(c), "")
    p = f"{t}, residual CNN (mean of 3 seeds)"
    add(f"{p}: Δm main", "+0.03", lambda: mean([noise.s(c, "dmag") for c in SEEDS]), "+2")
    add(f"{p}: Δm main, seed range", "-0.01 to +0.08",
        lambda: f"{min(noise.s(c, 'dmag') for c in SEEDS):.2f} to {max(noise.s(c, 'dmag') for c in SEEDS):+.2f}", "")
    add(f"{p}: Δm tutorial", "+0.23", lambda: mean([noise.tut(c, "dmag") for c in SEEDS]), "+2")
    add(f"{p}: Canon stars found", "288", lambda: mean([noise.e2(c) for c in SEEDS]), "int")
    add(f"{p}: Δs50", "-0.86", lambda: mean([noise.s(c, "ds50") for c in SEEDS]), "2")
    add(f"{p}: 6 px resolved", "58%", lambda: mean([noise.s(c, "frac6") for c in SEEDS]), "pct")
    add(f"{p}: bright-star flux", "0.54", lambda: mean([noise.s(c, "star_flux") for c in SEEDS]), "2")
    # ---------------------------------------------------------------- Sec. 5.2 text (noise)
    t = "Sec.5.2"
    add(f"{t}: ours, recovery at SNR 4.5 raw -> ours", "67% -> 92%",
        lambda: f"{noise.rec('none+none', 4.5):.0%} -> {noise.rec('none+starlet_k4', 4.5):.0%}", "")
    add(f"{t}: ours, recovery at SNR 3 raw -> ours", "25% -> 32%",
        lambda: f"{noise.rec('none+none', 3.0):.0%} -> {noise.rec('none+starlet_k4', 3.0):.0%}", "")
    add(f"{t}: ours, SNR50", "3.40", lambda: noise.s("none+starlet_k4", "snr50"), "2")
    add(f"{t}: CNN seeds Δm", "+0.08, +0.01, -0.01", lambda: ", ".join(f"{noise.s(c, 'dmag'):+.2f}" for c in SEEDS), "")
    add(f"{t}: ours, fragments vs raw", "1.30", lambda: noise.s("none+starlet_k4", "frag_ratio"), "2")
    add(f"{t}: starlet white noise, injected flux change", "5.5%", lambda: noise.s("none+starletw_k5", "inj_flux_dev"), "pct1")
    add(f"{t}: CNN + flux restore, Δm (mean of seeds)", "+0.07", lambda: mean([noise.s(c, "dmag") for c in FLUX_SEEDS]), "+2")
    add(f"{t}: CNN + flux restore, extra Canon stars", "+161",
        lambda: mean([noise.e2(c) for c in FLUX_SEEDS]) - noise.e2("none+none"), "+0")
    add(f"{t}: CNN + flux restore, bright-star flux", "0.98", lambda: mean([noise.s(c, "star_flux") for c in FLUX_SEEDS]), "2")
    roc = noise.csv("roc_negsym.csv")
    if {"cfg", "budget"} <= set(roc.columns):
        star_col = "found" if "found" in roc.columns else None
        if star_col:
            for b, raw_v, our_v in ((0.3, "86", "197"), (1.0, "163", "380"), (3.0, "262", "461")):
                def f(b=b):
                    r = roc[roc.budget.round(3) == b].set_index("cfg")[star_col]
                    return f"{int(r['none+none'])} / {int(r['none+starlet_k4'])}"
                add(f"{t}: Canon stars raw / ours at budget {b:g} per MP", f"{raw_v} / {our_v}", f, "")
    # ---------------------------------------------------------------- Discussion: −D(Y) rule for the CNN
    t = "Sec.6"
    add(f"{t}: CNN Δm under the -D(Y) rule (mean of seeds)", "+0.37",
        lambda: mean([noise.s(c, "dmag", "paper") for c in SEEDS]), "+2")
    add(f"{t}: CNN extra Canon stars under -D(Y), range", "290 to 397",
        lambda: f"{min(noise.e2(c, 'paper') for c in SEEDS) - noise.e2('none+none', 'paper')} to "
                f"{max(noise.e2(c, 'paper') for c in SEEDS) - noise.e2('none+none', 'paper')}", "")
    pt = noise.csv("purity_topn.csv")
    sup = lambda T, c: float(T[(T.cfg == c) & (T.n_per_mp == 50)].supported.iloc[0])
    add(f"{t}: Canon-supported share, 50 strongest per MP: raw / conv. / ours", "54% / 54% / 74%",
        lambda: " / ".join(f"{sup(pt, c):.0%}" for c in ("none+none", "none+starletw_k5", "none+starlet_k4")), "")
    add(f"{t}: Canon-supported share, 50 strongest per MP: CNN seeds", "69-70%",
        lambda: f"{min(sup(pt, c) for c in SEEDS):.0%}-{max(sup(pt, c) for c in SEEDS):.0%}".replace("%-", "-"), "")
    pg = gx.csv("purity_topn.csv")
    add(f"{t}: Canon-supported share, 50 strongest per MP: Wiener / GraXpert / gxflux", "49% / 49% / 50%",
        lambda: " / ".join(f"{sup(pg, c):.0%}" for c in ("none+wglob", "none+gxdec", "none+gxflux")), "")
    eq = noise.csv("roc_equal_negsym.csv").set_index("cfg")
    add(f"{t.replace('6', '5.2')}: budget ours needs for raw's 163 stars / raw needs for our 380", "0.26 / 24",
        lambda: f"{eq.loc['none+starlet_k4', 'fa_for_raw_found']:.2f} / {eq.loc['none+none', 'fa_for_ours_found']:.0f}", "")
    # symmetric recheck of the deconvolution (gx72): the paragraph is in main.tex behind \ifgxcheck (off in the PDF)
    t = "Sec.6 (\\ifgxcheck)"
    add(f"{t}: Wiener Δm, symmetric vs -D(Y)", "-0.05 vs -0.06 (main run)",
        lambda: f"{gx.s('none+wglob', 'dmag'):+.2f} vs -0.06 (main run)", "")
    add(f"{t}: GraXpert Δm symmetric [95%]", "-0.03 [-0.10, 0.04]",
        lambda: f"{gx.s('none+gxdec', 'dmag'):+.2f} [{gx.s('none+gxdec', 'dmag_lo'):.2f}, {gx.s('none+gxdec', 'dmag_hi'):.2f}]", "")
    add(f"{t}: GraXpert Δm under -D(Y) in the same rerun", "+0.29", lambda: gx.s("none+gxdec", "dmag", "paper"), "+2")
    add(f"{t}: GraXpert extra Canon stars, symmetric / -D(Y)", "-63 / +86",
        lambda: f"{gx.e2('none+gxdec') - gx.e2('none+none'):+d} / "
                f"{gx.e2('none+gxdec', 'paper') - gx.e2('none+none', 'paper'):+d}", "")
    add(f"{t}: gxflux Δm symmetric [95%]", "-0.04 [-0.13, 0.03]",
        lambda: f"{gx.s('none+gxflux', 'dmag'):+.2f} [{gx.s('none+gxflux', 'dmag_lo'):.2f}, {gx.s('none+gxflux', 'dmag_hi'):.2f}]", "")
    add(f"{t}: gxflux Δm under -D(Y) in the same rerun", "+0.22", lambda: gx.s("none+gxflux", "dmag", "paper"), "+2")
    add(f"{t}: Δs50 GraXpert / gxflux, symmetric", "+0.58 / +0.64",
        lambda: f"{gx.s('none+gxdec', 'ds50'):+.2f} / {gx.s('none+gxflux', 'ds50'):+.2f}", "")
    # ---------------------------------------------------------------- Table 6 and Sec. 5.4 (chain)
    for fa, rule in (("paper", "main rule"), ("negsym", "symmetric rule")):
        t = f"Tab.6 {rule}"
        raw_snr, raw_e2 = ("3.82", "163") if fa == "paper" else ("3.55", "200")
        add(f"{t}: raw SNR50", raw_snr, lambda fa=fa: chain.s("none+none", "snr50", fa), "2")
        add(f"{t}: raw Canon stars", raw_e2, lambda fa=fa: chain.e2("none+none", fa), "int")
        add(f"{t}: raw s50", "4.98", lambda fa=fa: chain.s("none+none", "s50", fa), "2")
        rows = {"paper": [("B", "pr+none", "+0.07", "200 (+37)", "0.00", "pass"),
                          ("B+N", "pr+starlet_k4", "+0.18", "435 (+272)", "-0.11", "inj. flux, fragments"),
                          ("B+N+I", "pr+starlet_k4.gxflux", "+0.24", "419 (+256)", "+0.54",
                           "inj. flux, false splits, fragments"),
                          ("B+I", "pr+gxflux", "+0.28", "235 (+72)", "+0.71", "pass")],
                "negsym": [("B", "pr+none", "-0.01", "199 (-1)", "0.00", "pass"),
                           ("B+N", "pr+starlet_k4", "+0.11", "436 (+236)", "-0.11", "inj. flux"),
                           ("B+N+I", "pr+starlet_k4.gxflux", "-0.04", "269 (+69)", "+0.49", "inj. flux"),
                           ("B+I", "pr+gxflux", "-0.07", "121 (-79)", "+0.70", "pass")]}[fa]
        for name, cfg, dm, e2, ds, g in rows:
            add(f"{t}, {name}: Δm", dm, lambda c=cfg, fa=fa: chain.s(c, "dmag", fa), "+2")
            add(f"{t}, {name}: Canon stars found (Δ)", e2,
                lambda c=cfg, fa=fa: f"{chain.e2(c, fa)} ({chain.e2(c, fa) - chain.e2('none+none', fa):+d})", "")
            add(f"{t}, {name}: Δs50", ds, lambda c=cfg, fa=fa: chain.s(c, "ds50", fa), "+2" if ds[0] in "+-" else "2")
            add(f"{t}, {name}: guardrails failed", g, lambda c=cfg, fa=fa: chain.guards(c, fa), "")
    t = "Sec.5.4"
    for name, cfg, dm, ds in (("B+N", "pr+starlet_k4", "[0.12, 0.26]", None),
                              ("B+I", "pr+gxflux", "[0.20, 0.36]", "[0.53, 0.93]"),
                              ("B+N+I", "pr+starlet_k4.gxflux", "[0.19, 0.30]", "[0.39, 0.71]")):
        add(f"{t}: {name} Δm 95%", dm,
            lambda c=cfg: f"[{chain.s(c, 'dmag_lo', 'paper'):.2f}, {chain.s(c, 'dmag_hi', 'paper'):.2f}]", "")
        if ds:
            add(f"{t}: {name} Δs50 95%", ds,
                lambda c=cfg: f"[{chain.s(c, 'ds50_lo', 'paper'):.2f}, {chain.s(c, 'ds50_hi', 'paper'):.2f}]", "")
    add(f"{t}: recovery at SNR 4.5, B+N+I vs B+I", "94% vs 84%",
        lambda: f"{chain.rec('pr+starlet_k4.gxflux', 4.5, 'paper'):.0%} vs {chain.rec('pr+gxflux', 4.5, 'paper'):.0%}", "")
    add(f"{t}: recovery at SNR 2 and 3, B+N+I vs B+I", "9%, 48% vs 15%, 52%",
        lambda: f"{chain.rec('pr+starlet_k4.gxflux', 2.0, 'paper'):.0%}, {chain.rec('pr+starlet_k4.gxflux', 3.0, 'paper'):.0%} vs "
                f"{chain.rec('pr+gxflux', 2.0, 'paper'):.0%}, {chain.rec('pr+gxflux', 3.0, 'paper'):.0%}", "")
    add(f"{t}: fragments B+N / B+N+I (x raw)", "1.52 / 1.73",
        lambda: f"{chain.s('pr+starlet_k4', 'frag_ratio', 'paper'):.2f} / {chain.s('pr+starlet_k4.gxflux', 'frag_ratio', 'paper'):.2f}", "")
    add(f"{t}: false splits B+N+I vs raw", "2.7% vs 0.6%",
        lambda: f"{chain.s('pr+starlet_k4.gxflux', 'split', 'paper'):.1%} vs {chain.s('none+none', 'split', 'paper'):.1%}", "")
    add(f"{t}: B+I bright-star flux", "0.99", lambda: chain.s("pr+gxflux", "star_flux", "paper"), "2")
    add(f"{t}: B+N injected-flux loss (max over bins)", "38%", lambda: chain.s("pr+starlet_k4", "inj_flux_dev", "paper"), "pct")
    add(f"{t}: B+N SNR50 under both rules", "3.22 / 3.22",
        lambda: f"{chain.s('pr+starlet_k4', 'snr50', 'paper'):.2f} / {chain.s('pr+starlet_k4', 'snr50', 'negsym'):.2f}", "")
    return C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="", help="folder with noise72/, gx72/, chain/ (default: the reference results/)")
    a = ap.parse_args()
    if a.runs:
        base = Path(a.runs)
        noise, gx, chain = Run(base / "noise72"), Run(base / "gx72"), Run(base / "chain")
        bg_dir, main_dir = base.parent / "background", base.parent / "main"
    else:
        R = REPO / "results"
        noise, gx, chain = Run(R / "noise"), Run(R / "blur_symmetric"), Run(R / "chain")
        bg_dir, main_dir = R / "background", None
    n_ok = n_diff = n_err = 0
    w = 70
    print(f"{'where in the report':{w}s} {'report':>24s} {'files':>24s}")
    for where, printed, fn, kind in checks(noise, gx, chain, bg_dir, main_dir):
        try:
            v = fmt(fn(), kind) if kind else fn()
        except Exception as e:            # missing file or configuration in a partial run
            print(f"{where:{w}s} {printed:>24s} {'(not available: ' + type(e).__name__ + ')':>24s}  SKIP")
            n_err += 1
            continue
        same = v.replace("+", "").replace("−", "-") == printed.replace("+", "").replace("−", "-") \
            or (v.lstrip("+-") == printed.lstrip("+-") == "0.00")
        n_ok += same
        n_diff += not same
        print(f"{where:{w}s} {printed:>24s} {v:>24s}  {'OK' if same else 'DIFF'}")
    print(f"\n{n_ok} match, {n_diff} differ, {n_err} not available")
    return 1 if n_diff else 0


if __name__ == "__main__":
    sys.exit(main())
