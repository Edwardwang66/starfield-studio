"""Experiment C: background-corrected phone image vs the aligned Canon frame, 144 cells (12 x 12 grid over the
fully valid rectangle `all_valid_rect_xywh_on_phone_grid`).

C0 (reproduction, as described): cell medians of the corrected phone image and of Canon target.tiff, each normalised
    by its median; agreement = std(p - c) (%) and Pearson r; flatness = std of each.
C1 (variant): both devices flat-fielded with self-calibrated flats; Canon from target_noisy.tiff (cell means, unbiased)
    when available; compare the phone BACKGROUND ESTIMATE with the Canon sky by an affine fit (gain + offset free):
    residual RMS in % of the Canon sky level, and Pearson r."""
import os, json
os.environ.setdefault("SKYBG_ORT_THREADS", "4")
import numpy as np, pandas as pd, tifffile

from skybg.config import OUT, DATA, pairs_with
from skybg import gx, flat
from skybg.core import lum, star_mask, grid_stat, bg_poly2, bg_poly2_tps

RR = flat.run_results()
PH_FULL = (3024, 4032)
CANON_HW = (5488, 8222)


def methods(L, mask):
    out = {"none": np.full_like(L, float(np.median(L[~mask])))}
    out["poly2"] = bg_poly2(L, mask)
    out["poly2_tps"], _ = bg_poly2_tps(L, mask)
    out["graxpert"] = gx.background(L)
    return out


def phone_cells_sensor(pid, L, mask):
    x0, y0, _, _ = RR[pid]["crop_xywh_on_phone_grid"]
    v, CY, CX = grid_stat(L, mask, 12)
    ok = np.isfinite(v); lvl = np.nanmedian(v)
    H, W = L.shape
    return dict(u=(CX[ok] / W) * 2 - 1, v=(CY[ok] / H) * 2 - 1, rx=CX[ok] + x0, ry=CY[ok] + y0, val=v[ok] / lvl)


def canon_cells(pid, T, mask, valid):
    x0, y0, _, _ = RR[pid]["crop_xywh_on_phone_grid"]
    v, CY, CX = grid_stat(T, mask | ~valid, 12, valid=valid, min_frac=0.5)
    ok = np.isfinite(v); lvl = np.nanmedian(v)
    H, W = T.shape
    cxn, cyn = flat.canon_coords(RR[pid]["canon_to_phone_homography"], CX[ok] + x0, CY[ok] + y0)
    return dict(u=(CX[ok] / W) * 2 - 1, v=(CY[ok] / H) * 2 - 1, rx=cxn, ry=cyn, val=v[ok] / lvl)


def load_valid(pid):
    from PIL import Image
    p = DATA / pid / "valid_mask.png"
    if p.exists():
        m = np.array(Image.open(p)); m = m[..., 0] if m.ndim == 3 else m
        return m > 127
    return None


def rect_cells(img, mask, pid, stat="median"):
    x, y, w, h = RR[pid]["all_valid_rect_xywh_on_phone_grid"]
    v, _, _ = grid_stat(img[y:y + h, x:x + w], mask[y:y + h, x:x + w], 12, min_frac=0.3, stat=stat)
    return v.ravel()


def affine_resid(b, c):
    ok = np.isfinite(b) & np.isfinite(c)
    A = np.stack([b[ok], np.ones(ok.sum())], 1)
    co, *_ = np.linalg.lstsq(A, c[ok], rcond=None)
    return 100 * float(np.std(c[ok] - A @ co)) / float(np.median(c[ok])), float(np.corrcoef(b[ok], c[ok])[0, 1])


if __name__ == "__main__":
    # ---- self-calibrated flats from every available frame
    ph_frames, ca_frames = [], []
    for pid in pairs_with("input.tiff"):
        L = lum(tifffile.imread(DATA / pid / "input.tiff")); m = star_mask(L)
        ph_frames.append(phone_cells_sensor(pid, L, m))
    for pid in pairs_with("target.tiff"):
        T = lum(tifffile.imread(DATA / pid / "target.tiff"))
        valid = load_valid(pid)
        valid = (T > 0) if valid is None else valid
        ca_frames.append(canon_cells(pid, T, star_mask(T), valid))
    Vp = flat.fit_radial(ph_frames, None, np.hypot(*PH_FULL) / 2,
                         grid=(np.arange(1500, 2600, 100), np.arange(1000, 2100, 100)))
    Vc = flat.fit_radial(ca_frames, (CANON_HW[1] / 2, CANON_HW[0] / 2), np.hypot(*CANON_HW) / 2)
    flats = dict(phone=Vp, canon=Vc, n_phone=len(ph_frames), n_canon=len(ca_frames))
    for k, mdl in (("phone", Vp), ("canon", Vc)):
        prof = {f"r={r}": round(100 * (mdl['p1'] * r * r + mdl['p2'] * r ** 4), 2) for r in (0.25, 0.5, 0.75)}
        print(k, "flat centre", (round(mdl["cx"]), round(mdl["cy"])), "falloff %", prof)
        flats[k + "_profile_pct"] = prof
    json.dump(flats, open(OUT / "flats.json", "w"), indent=1)

    rows = []
    for pid in pairs_with("input.tiff", "target.tiff"):
        img = tifffile.imread(DATA / pid / "input.tiff")
        L = lum(img); H, W = L.shape
        x0, y0, _, _ = RR[pid]["crop_xywh_on_phone_grid"]
        T = lum(tifffile.imread(DATA / pid / "target.tiff"))
        valid = load_valid(pid); valid = (T > 0) if valid is None else valid
        mp = star_mask(L); mc = star_mask(T) | ~valid
        both = mp | mc
        c_raw = rect_cells(T, both, pid)
        cn = c_raw / np.nanmedian(c_raw)
        # flats on the full grids
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        Vph = flat.V(Vp, xx + x0, yy + y0).astype(np.float32)
        cx_, cy_ = flat.canon_coords(RR[pid]["canon_to_phone_homography"], (xx + x0).ravel(), (yy + y0).ravel())
        Vca = flat.V(Vc, cx_, cy_).reshape(H, W).astype(np.float32)
        noisy = DATA / pid / "target_noisy.tiff"
        if noisy.exists():
            Tn = lum(tifffile.imread(noisy)); c_fl = rect_cells(Tn / Vca, both, pid, stat="mean"); src = "target_noisy/mean"
        else:
            c_fl = rect_cells(T / Vca, both, pid); src = "target/median"
        Bs = methods(L, mp)
        Bs_fl = methods(L / Vph, mp)
        for m in Bs:
            Y = L - Bs[m] + float(Bs[m].mean())
            p = rect_cells(Y, both, pid); pn = p / np.nanmedian(p)
            ok = np.isfinite(pn) & np.isfinite(cn)
            r0 = dict(pair=pid, method=m, n_cells=int(ok.sum()), canon_src_C1=src,
                      C0_agree_std=100 * float(np.std(pn[ok] - cn[ok])),
                      C0_r=float(np.corrcoef(pn[ok], cn[ok])[0, 1]) if m != "none" or np.std(pn[ok]) > 0 else np.nan,
                      C0_phone_flat=100 * float(np.std(pn[ok])), C0_canon_flat=100 * float(np.std(cn[ok])))
            if m == "none":   # the 'estimate' is the data itself (raw phone cells)
                b_raw = rect_cells(L, both, pid); b_fl = rect_cells(L / Vph, both, pid)
            else:
                b_raw = rect_cells(Bs[m], both, pid); b_fl = rect_cells(Bs_fl[m], both, pid)
            r0["C1_noflat_resid"], r0["C1_noflat_r"] = affine_resid(b_raw, c_raw)
            r0["C1_flat_resid"], r0["C1_flat_r"] = affine_resid(b_fl, c_fl)
            rows.append(r0)
        print(pid, "done", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "C_pairs.csv", index=False)
    cols = ["C0_agree_std", "C0_r", "C0_phone_flat", "C0_canon_flat", "C1_noflat_resid", "C1_noflat_r", "C1_flat_resid", "C1_flat_r"]
    summ = df.groupby("method")[cols].median()
    print(summ.round(3).to_string())
    json.dump(dict(n_pairs=int(df.pair.nunique()), median=summ.round(4).to_dict()), open(OUT / "C_summary.json", "w"), indent=1)
