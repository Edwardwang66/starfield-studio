"""Experiment A: simulated star fields with known background (135 cases = 5 families x 27).
Background error  = std(B_est - B_true) / std(B_true)      (% of the injected variation; offset removed)
                    also reported as % of the sky level.
Star flux change  = median over measurable stars of |F_est - F_ref| / F_ref, where F_ref is measured on I - B_true
                    and F_est on I - B_est; with a local annulus ('loc') and as a raw aperture sum ('raw')."""
import os, sys, time, json
os.environ.setdefault("SKYBG_ORT_THREADS", "1")
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

from skybg.config import OUT
from skybg import sim, gx, phot
from skybg.core import star_mask, bg_poly2, bg_poly2_tps

N_CASES = int(os.environ.get("A_CASES", 135))


def methods(I, mask, mask_deep):
    out = {}
    out["poly2"] = bg_poly2(I, mask)
    out["poly2_tps"], lam = bg_poly2_tps(I, mask)
    out["graxpert"] = gx.background(I)
    # variants (not part of the original three)
    out["v:poly2_tps_deepmask"], _ = bg_poly2_tps(I, mask_deep)
    out["v:graxpert_area"] = gx.background(I, shrink="area")
    out["v:graxpert_maskmed"] = gx.background(I, shrink="maskmed", mask=mask_deep)
    out["v:graxpert_maskmed+poly2"] = out["v:graxpert_maskmed"] + bg_poly2(I - out["v:graxpert_maskmed"], mask_deep)
    return out, lam


def run_case(i):
    c = sim.sim_case(i)
    I, Bt = c["I"], c["Btrue"]
    H, W = I.shape
    t0 = time.time()
    mask = star_mask(I)
    mask_deep = star_mask(I, deep=True)
    Bs, lam = methods(I, mask, mask_deep)
    sel = phot.pick_stars(c["cat"], H, W)
    ys, xs = c["cat"][sel, 0], c["cat"][sel, 1]
    ref_loc, ref_raw = phot.measure(I - Bt, ys, xs)
    sub = (slice(None, None, 4), slice(None, None, 4))
    level = float(Bt.mean()); sd_true = float(Bt[sub].std())
    rows = []
    for name, B in Bs.items():
        e = (B - Bt)[sub]
        loc, raw = phot.measure(I - B, ys, xs)
        rows.append(dict(case=i, family=c["kind"], amp=c["amp"], method=name,
                         bg_err_rel=100 * float(e.std()) / sd_true,
                         bg_err_sky=100 * float(e.std()) / level,
                         bg_bias_sky=100 * float(e.mean()) / level,
                         dflux_loc=100 * float(np.median(np.abs(loc - ref_loc) / ref_loc)),
                         dflux_raw=100 * float(np.median(np.abs(raw - ref_raw) / ref_loc)),
                         n_stars=int(len(sel)), mask_frac=float(mask.mean()), tps_smoothing=lam))
    return rows, time.time() - t0


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    rows = []
    with ProcessPoolExecutor(int(os.environ.get("A_WORKERS", 6))) as ex:
        for k, (rr, dt) in enumerate(ex.map(run_case, range(N_CASES))):
            rows += rr
            if k % 15 == 0:
                print(f"A case {k}/{N_CASES} ({dt:.1f}s)", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "A_cases.csv", index=False)
    cols = ["bg_err_rel", "bg_err_sky", "dflux_loc", "dflux_raw"]
    summ = df.groupby("method")[cols].median()
    fam = df.pivot_table(index="method", columns="family", values="bg_err_rel", aggfunc="median")
    print(summ.round(3).to_string()); print(fam.round(2).to_string())
    json.dump(dict(n_cases=N_CASES, median=summ.round(4).to_dict(), mean=df.groupby("method")[cols].mean().round(4).to_dict(),
                   by_family_bg_err_rel=fam.round(3).to_dict()), open(OUT / "A_summary.json", "w"), indent=1)
