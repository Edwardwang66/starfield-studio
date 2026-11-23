"""Load one phone frame as float32 linear RGB plus its origin on the full sensor.

input.tiff (crop of the ProRAW grid) when the paired dataset has it; otherwise the DNG decoded with the dataset
recipe (rawpy linear, camera white balance, no auto-bright, [0, 1]; reproduces input.tiff of IMG_4096 to 3e-8) and
cut to the SAME crop box (run_results.json crop_xywh_on_phone_grid), so every frame covers the matched star field.
(The full 48 mm frames contain cloud banks outside that box, e.g. IMG_4111.)"""
import json

import numpy as np
import tifffile

from .config import DATA, DNG_DIR

_META = None


def _meta():
    global _META
    if _META is None:
        _META = {e["pair_id"][:8]: e for e in json.loads((DATA / "run_results.json").read_text(encoding="utf-8"))}
    return _META


def load_frame(fid):
    """fid = 'IMG_4096'. Returns dict(fid, img, origin, source)."""
    m = _meta()[fid]
    cx, cy, cw, ch = m["crop_xywh_on_phone_grid"]
    p = DATA / m["pair_id"] / "input.tiff"
    if p.exists():
        return dict(fid=fid, img=tifffile.imread(p).astype(np.float32), origin=(cx, cy), source="input.tiff")
    import rawpy
    with rawpy.imread(str(DNG_DIR / f"{fid}.DNG")) as r:
        img = r.postprocess(gamma=(1, 1), no_auto_bright=True, use_camera_wb=True, output_bps=16)
    img = img[cy:cy + ch, cx:cx + cw].astype(np.float32) / 65535.0
    return dict(fid=fid, img=np.ascontiguousarray(img), origin=(cx, cy), source="DNG crop")
