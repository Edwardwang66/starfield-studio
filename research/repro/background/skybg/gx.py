"""GraXpert AI background extraction, re-implemented line by line from the official
graxpert/background_extraction.py (GraXpert 3.2.0a3, BGE model 1.0.1, fixed weights).
`shrink="linear"` is exactly the official behaviour; "area" / "maskmed" are variants (only the shrink step differs).
check_gx.py verifies the official path against the installed GraXpert."""
import os
import numpy as np, cv2, onnxruntime as ort
from scipy import ndimage as ndi

from .config import GX_MODEL

PAD = 8
_SESSION = None


def session():
    global _SESSION
    if _SESSION is None:
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("SKYBG_ORT_THREADS", "0"))
        _SESSION = ort.InferenceSession(str(GX_MODEL), so, providers=["CPUExecutionProvider"])
    return _SESSION


def gaussian_kernel(sigma=1.0, truncate=4.0):  # same as GraXpert
    k = round(sigma * truncate)
    k = k - 1 if k % 2 == 0 else k
    return (k, k)


def masked_block_median(img, mask, n=240):
    """Median of unmasked pixels in an n x n grid of blocks (same anisotropic squeeze as cv2.resize to n x n)."""
    H, W = img.shape[:2]
    by = np.minimum((np.arange(H) * n) // H, n - 1)
    bx = np.minimum((np.arange(W) * n) // W, n - 1)
    lab = (by[:, None] * n + bx[None, :]) + 1
    lab_m = np.where(mask, 0, lab)
    idx = np.arange(1, n * n + 1)
    chans = [img] if img.ndim == 2 else [img[..., c] for c in range(img.shape[2])]
    # ndi.median returns 0 (not NaN) for labels with no pixels -> count unmasked pixels per block explicitly
    counts = np.asarray(ndi.sum(np.ones(lab_m.shape, np.float32), lab_m, idx)).reshape(n, n)
    out = []
    for ch in chans:
        med = np.asarray(ndi.median(ch, lab_m, idx), np.float64).reshape(n, n)
        med[counts < 3] = np.nan
        out.append(_fill_nan(med))
    return np.stack(out, -1).astype(np.float32)


def _fill_nan(a, max_iter=50):
    """Fill fully masked blocks from the median of their finite 3x3 neighbours (iteratively)."""
    a = a.copy()
    for _ in range(max_iter):
        bad = ~np.isfinite(a)
        if not bad.any():
            break
        p = np.pad(a, 1, mode="edge")
        nb = np.stack([p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3)], 0)
        fill = np.nanmedian(np.where(np.isfinite(nb), nb, np.nan), 0)
        a[bad] = fill[bad]
    a[~np.isfinite(a)] = np.nanmedian(a)
    return a


def background(img, smoothing=0.0, shrink="linear", mask=None):
    """img: HxW or HxWxC float32 (linear). Returns background with the same shape."""
    x = img[..., None] if img.ndim == 2 else img
    x = x.astype(np.float32)
    H, W, C = x.shape
    n = 256 - 2 * PAD
    if shrink == "linear":
        s = cv2.resize(x, (n, n), interpolation=cv2.INTER_LINEAR)
    elif shrink == "area":
        s = cv2.resize(x, (n, n), interpolation=cv2.INTER_AREA)
    elif shrink == "maskmed":
        s = masked_block_median(x if C > 1 else x[..., 0], mask, n)
    else:
        raise ValueError(shrink)
    if s.ndim == 2:
        s = s[..., None]
    s = np.pad(s, ((PAD, PAD), (PAD, PAD), (0, 0)), mode="edge")
    med = np.array([np.median(s[..., c]) for c in range(C)], np.float32)
    mad = np.array([np.median(np.abs(s[..., c] - med[c])) for c in range(C)], np.float32)
    z = np.clip((s - med) / mad * 0.04, -1.0, 1.0)
    if C == 1:
        z = np.repeat(z, 3, axis=-1)
    b = session().run(None, {"gen_input_image": z[None].astype(np.float32)})[0][0]
    if C == 1:
        b = b[..., :1]
    b = b / 0.04 * mad + med
    if smoothing != 0:
        sg = smoothing * 20
        b = cv2.GaussianBlur(b, gaussian_kernel(sg), sigmaX=sg, sigmaY=sg)
        if b.ndim == 2:
            b = b[..., None]
    b = b[PAD:-PAD, PAD:-PAD, :]
    b = cv2.GaussianBlur(b, gaussian_kernel(3.0), sigmaX=3.0, sigmaY=3.0)
    b = cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)
    if b.ndim == 2:
        b = b[..., None]
    return b[..., 0] if img.ndim == 2 else b
