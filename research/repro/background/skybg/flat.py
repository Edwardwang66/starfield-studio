"""Self-calibrated flats from the existing frames (no new data).
Joint model over frames k and star-masked cells c (values normalised by the frame's median):
    v_kc = plane_k(u, v) + p1 r^2 + p2 r^4,   V(r) = 1 + p1 r^2 + p2 r^4
The rig was re-aimed between frames, so the sky gradient changes while the vignetting stays fixed on the sensor."""
import json
import numpy as np

from .config import DATA


def run_results():
    return {r["pair_id"]: r for r in json.load(open(DATA / "run_results.json"))}


def fit_radial(frames, centre, rnorm, grid=None):
    """frames: list of dict(u, v, rx, ry, val) arrays (u, v = plane coordinates in [-1, 1]; rx, ry = radial coords).
    centre: (cx, cy) or None -> grid search over `grid`. Returns dict(p1, p2, cx, cy, rss)."""
    def solve(cx, cy):
        rows, rhs = [], []
        F = len(frames)
        for k, f in enumerate(frames):
            r2 = ((f["rx"] - cx) ** 2 + (f["ry"] - cy) ** 2) / rnorm ** 2
            blk = np.zeros((len(r2), 3 * F))
            blk[:, 3 * k] = 1; blk[:, 3 * k + 1] = f["u"]; blk[:, 3 * k + 2] = f["v"]
            rows.append(np.column_stack([blk, r2, r2 ** 2])); rhs.append(f["val"])
        A = np.vstack(rows); b = np.concatenate(rhs)
        co, *_ = np.linalg.lstsq(A, b, rcond=None)
        return co[-2:], float(np.sum((b - A @ co) ** 2))
    if centre is not None:
        (p, rss), (cx, cy) = solve(*centre), centre
    else:
        best = None
        for cx in grid[0]:
            for cy in grid[1]:
                p, rss = solve(cx, cy)
                if best is None or rss < best[1]:
                    best = (p, rss, cx, cy)
        p, rss, cx, cy = best
    return dict(p1=float(p[0]), p2=float(p[1]), cx=float(cx), cy=float(cy), rnorm=float(rnorm), rss=rss)


def V(model, rx, ry):
    r2 = ((rx - model["cx"]) ** 2 + (ry - model["cy"]) ** 2) / model["rnorm"] ** 2
    return 1 + model["p1"] * r2 + model["p2"] * r2 ** 2


def canon_coords(H, x_phone_full, y_phone_full):
    """Map full-phone-grid coordinates to full-res Canon pixel coordinates with the inverse homography H (canon->phone)."""
    Hi = np.linalg.inv(np.array(H))
    p = Hi @ np.stack([x_phone_full, y_phone_full, np.ones_like(x_phone_full)])
    return p[0] / p[2], p[1] / p[2]
