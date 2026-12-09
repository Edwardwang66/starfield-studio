"""Image panels for the ICASSP-format paper (written to E:/253_project/final_report_icassp/figures/).

teaser_noise.png        ISO 16000 sky noise, raw ProRAW test frame 4120 (linear, stretched)
bg_demo_*.png           background removal on a phone JPEG with a strong light-pollution gradient (sky part only,
                        linearised from sRGB, processed with the same three methods, shown back in sRGB);
                        bg_model_*.png the estimated background of each method, one grey scale
t1_snr*.png             one injected single star per SNR level on raw frame 4120, circle green = found / red =
                        missed by the raw detector at the main equal-false-alarm threshold
t2_sep*.png             one injected 1:1 pair per separation, raw frame 4120 (no markers)
canon_phone.png,        a 160 px region: raw phone frame with Canon-confirmed stars (phone SNR 2-10) circled
canon_ref.png           green found / red missed at the main threshold, and the same region in the Canon frame
paper_figs.json         stretches, positions, counts

usage: uv run python analysis/paper_figs.py [--bg-only]     (--bg-only: just the background demo panels)
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import tifffile
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syseval.config import DATA, OUT, P
from syseval.frames import load_frame, _meta
from syseval.inject import make_injection
from syseval.modules import B_METHODS
from syseval.stars import lum, mad_sigma

FID = "IMG_4120"
DST = Path(r"E:\253_project\final_report_icassp\figures")
JPEG = Path(r"E:\253_project\final_report_icassp\src_images\user_phone_orion.jpg")
DEMO = Path(r"E:\ece253\dataset\photo") / "\u624b\u673a" / "IMG_4027.JPG"  # phone photo folder on the original machine
GREEN, RED, CYAN = (60, 200, 60), (60, 60, 230), (230, 200, 40)          # BGR


def asinh(L, lo, hi, a=10):
    x = np.clip((L - lo) / (hi - lo), 0, None)
    return np.clip(np.arcsinh(a * x) / np.arcsinh(a), 0, 1)


def up(D, k):
    im = np.round(np.clip(D, 0, 1) * 255).astype(np.uint8)
    return cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)


def to_bgr(g):
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)


def main():
    DST.mkdir(parents=True, exist_ok=True)
    info = {}

    # ---------------- background demo on the phone JPEG (sky only)
    # the largest centred square of sky that ends 40 px above the brightest row (the horizon glow), downsampled 2x
    # when it is larger than 2000 px; rule fixed before looking at the method outputs.
    # --demo img4027 uses IMG_4027 (the midterm photo); the default is the user's Orion photo of Fig. 1a.
    from PIL import ImageOps
    src = DEMO if "--demo" in sys.argv and sys.argv[sys.argv.index("--demo") + 1] == "img4027" else JPEG
    rgb = np.asarray(ImageOps.exif_transpose(Image.open(src)).convert("RGB")).astype(np.float32) / 255.0
    rows = rgb.mean(axis=(1, 2))
    peak = int(np.argmax(rows))
    side = min(rgb.shape[1], peak - 40)
    x0 = (rgb.shape[1] - side) // 2
    step = 2 if side > 2000 else 1
    sky = srgb_to_lin(rgb[peak - 40 - side:peak - 40, x0:x0 + side][::step, ::step]).astype(np.float32)
    info["bg_demo_source"] = dict(file=str(src), crop_side=side, peak_row=peak, step=step)
    ctx = {"origin": (0, 0), "fid": "jpeg"}
    outs = {"raw": sky}
    for k in ("poly2", "gx", "pr"):
        outs[k] = B_METHODS[k](sky, dict(ctx))
    gain = 1.0 / float(np.percentile(lum(sky), 99.5))
    for k, im in outs.items():
        Image.fromarray(np.round(lin_to_srgb(im * gain * 0.85) * 255).astype(np.uint8)).save(DST / f"bg_demo_{k}.png")
    models = {k: lum(sky) - lum(outs[k]) for k in ("poly2", "gx", "pr")}
    lo_m = min(float(np.percentile(m, 0.5)) for m in models.values())
    hi_m = max(float(np.percentile(m, 99.5)) for m in models.values())
    for k, m in models.items():
        Image.fromarray(np.round(np.clip((m - lo_m) / (hi_m - lo_m), 0, 1) * 255).astype(np.uint8)).save(DST / f"bg_model_{k}.png")
    # sky flatness of the demo outputs: P90 - P10 of 12 x 12 cell medians / median
    def spread(L):
        H, W = L.shape
        cells = [np.median(L[i * H // 12:(i + 1) * H // 12, j * W // 12:(j + 1) * W // 12]) for i in range(12) for j in range(12)]
        return float(100 * (np.percentile(cells, 90) - np.percentile(cells, 10)) / np.median(cells))
    info["bg_demo_spread_percent"] = {k: spread(lum(v)) for k, v in outs.items()}
    # vertical sky profile (row medians), normalised by the image median
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"raw": ("#5f5e5a", "--", "Raw"), "poly2": ("#2a78d6", "-", "poly2"), "gx": ("#eb6834", "-", "GraXpert"),
           "pr": ("#1baf7a", "-", "P+R")}
    # tall and narrow: it sits beside the 2 x 2 image grid in a single-column figure; legend above the axes
    fig, ax = plt.subplots(figsize=(1.25, 2.45))
    for k, im in outs.items():
        r = np.median(lum(im), axis=1)
        ax.plot(r / np.median(r), np.arange(len(r)), color=col[k][0], ls=col[k][1], lw=1.4, label=col[k][2])
    ax.invert_yaxis()
    ax.set_xlabel("sky / median", fontsize=7)
    ax.set_ylabel("image row (px)", fontsize=7, labelpad=1)
    ax.tick_params(labelsize=6, pad=1.5)
    ax.grid(color="#e6e5e0", lw=0.6)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    ax.legend(fontsize=5.5, frameon=False, loc="lower center", bbox_to_anchor=(0.42, 1.0), ncol=2,
              handlelength=1.3, columnspacing=0.7, handletextpad=0.4, borderaxespad=0.2)
    fig.tight_layout(pad=0.2)
    fig.savefig(DST / "bg_demo_profile.png", dpi=300)
    plt.close(fig)
    if "--bg-only" in sys.argv:
        print(json.dumps(info, indent=1))
        return

    # ---------------- raw test frame, injections, catalogues
    fr = load_frame(FID)
    raw = fr["img"]
    inj, tab = make_injection(raw, P.seed + int(FID[4:8]))
    Lr, Li = lum(raw), lum(inj)
    med, sig = float(np.median(Lr)), float(mad_sigma(Lr[::3, ::3] - cv2.GaussianBlur(Lr, (0, 0), 8)[::3, ::3]))
    S = pd.read_csv(OUT / "runs" / "test" / "summary.csv").set_index("cfg")
    thr = float(S.loc["none+none", "thr_eq"])
    fd = OUT / "runs" / "test" / "frames" / FID
    det_inj = pd.read_csv(fd / "none+none__inj_a.csv")
    det_inj = det_inj[det_inj.score >= thr][["x", "y"]].values
    det_base = pd.read_csv(fd / "none+none__base_a.csv")
    det_base = det_base[det_base.score >= thr][["x", "y"]].values
    info.update(frame=FID, main_threshold_sigma_n=thr, pixel_noise=sig, sky=med)

    # teaser: sky noise crop (centre of the frame)
    H, W = Lr.shape
    cy, cx = H // 2 + 150, W // 2 - 300
    c = Lr[cy - 48:cy + 48, cx - 48:cx + 48]
    cv2.imwrite(str(DST / "teaser_noise.png"), up(asinh(c, med - 3 * sig, med + 25 * sig, 5), 4))
    info["teaser_noise_center"] = [cx, cy]

    # T1: one injected single per SNR level
    singles = tab[tab.kind == "single"]
    t1 = []
    for lv in P.inj_snr:
        s = singles[singles.snr == lv]
        # pick the one farthest from any raw detection, so the crop shows only the injected star
        d = np.array([np.min(np.hypot(*(det_base - (x, y)).T)) for x, y in s[["x", "y"]].values])
        row = s.iloc[int(np.argmax(d))]
        x, y = int(round(row.x)), int(round(row.y))
        h = 14
        cl = Li[y - h:y + h, x - h:x + h]
        b0 = float(np.median(np.r_[cl[:4].ravel(), cl[-4:].ravel(), cl[:, :4].ravel(), cl[:, -4:].ravel()]))
        crop = asinh(cl, b0 - 3 * sig, b0 + 40 * sig, 8)          # local sky as black level
        im = to_bgr(up(crop, 8))
        found = bool(np.min(np.hypot(*(det_inj - (row.x, row.y)).T)) <= 3.0)
        cc = (int((row.x - (x - h) + 0.5) * 8), int((row.y - (y - h) + 0.5) * 8))
        cv2.circle(im, cc, 44, GREEN if found else RED, 3, cv2.LINE_AA)
        cv2.imwrite(str(DST / f"t1_snr{lv:g}.png"), im)
        t1.append(dict(snr=lv, x=float(row.x), y=float(row.y), found_raw=found))
    info["t1_examples"] = t1

    # T2: one injected 1:1 pair per separation
    pairs = tab[(tab.kind == "pair") & np.isclose(tab.ratio, 1.0)]
    t2 = []
    for sep in (3.0, 4.0, 5.0, 6.0, 8.0):
        q = pairs[pairs.sep == sep]
        site = q.site.iloc[0]
        pq = q[q.site == site][["x", "y"]].values
        mx, my = pq.mean(0)
        x, y = int(round(mx)), int(round(my))
        h = 14
        cl = Li[y - h:y + h, x - h:x + h]
        b0 = float(np.median(np.r_[cl[:4].ravel(), cl[-4:].ravel(), cl[:, :4].ravel(), cl[:, -4:].ravel()]))
        crop = asinh(cl, b0 - 3 * sig, b0 + 120 * sig, 8)
        im = to_bgr(up(crop, 8))                            # no markers: the pair itself is the content
        cv2.imwrite(str(DST / f"t2_sep{int(sep)}.png"), im)
        t2.append(dict(sep=sep, x=float(mx), y=float(my)))
    info["t2_examples"] = t2

    # Canon cross-match: raw phone crop and Canon crop with Canon-confirmed stars
    T = pd.read_csv(OUT / "canon" / f"{FID}.csv")
    T = T[(T.nn_truth > 10) & (T.phone_snr >= 2) & (T.phone_snr < 20)]
    xy = T[["x", "y"]].values
    hit = np.array([bool(len(det_base) and np.min(np.hypot(*(det_base - p).T)) <= 3.0) for p in xy])
    can = lum(tifffile.imread(DATA / _meta()[FID]["pair_id"] / "target.tiff").astype(np.float32))
    fy_, fx_ = np.nonzero(can != 0)
    c0x, c0y = fx_.mean(), fy_.mean()                     # Canon stars are compact only near its optical centre
    best, bc = -1, None
    for gx in range(200, W - 200, 20):                       # 200 px window with both found and missed stars
        for gy in range(200, H - 200, 20):
            if np.hypot(gx - c0x, gy - c0y) > 450:
                continue
            m = (np.abs(xy[:, 0] - gx) < 96) & (np.abs(xy[:, 1] - gy) < 96)
            f, n = int(hit[m].sum()), int((~hit[m]).sum())
            score = min(f, n) * 10 + f + n
            if score > best:
                best, bc = score, (gx, gy)
    gx, gy = bc
    h = 100
    cl = Lr[gy - h:gy + h, gx - h:gx + h]
    pc = to_bgr(up(asinh(cl, float(np.median(cl)) - 3 * sig, float(np.median(cl)) + 40 * sig, 8), 3))
    C = can[gy - h:gy + h, gx - h:gx + h]
    cc_ = to_bgr(up(asinh(C, np.median(C), np.percentile(C, 99.7), 8), 3))
    nf = nm = 0
    for (x, y) in xy:
        if abs(x - gx) >= h - 4 or abs(y - gy) >= h - 4:
            continue
        found = bool(len(det_base) and np.min(np.hypot(*(det_base - (x, y)).T)) <= 3.0)
        nf += found
        nm += not found
        u, v = int((x - (gx - h) + 0.5) * 3), int((y - (gy - h) + 0.5) * 3)
        for im in (pc, cc_):
            cv2.circle(im, (u, v), 18, GREEN if found else RED, 3, cv2.LINE_AA)
    cv2.imwrite(str(DST / "canon_phone.png"), pc)
    cv2.imwrite(str(DST / "canon_ref.png"), cc_)
    info["canon_example"] = dict(center=[gx, gy], size=2 * h, found=nf, missed=nm)
    json.dump(info, open(DST / "paper_figs.json", "w"), indent=1)
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
