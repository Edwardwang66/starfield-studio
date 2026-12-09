"""Verify the re-implemented GraXpert AI path against the official GraXpert installed in ../tools/gx."""
import subprocess, sys, json, numpy as np, tifffile
from skybg.config import DATA, GX_MODEL, OUT, ROOT
from skybg import gx
from skybg.core import lum

pid = sys.argv[1] if len(sys.argv) > 1 else "IMG_4121__463A7478"
img = tifffile.imread(DATA / pid / "input.tiff").astype(np.float32)
tmp = OUT / "tmp"; tmp.mkdir(parents=True, exist_ok=True)
L = lum(img)
np.save(tmp / "gx_in_rgb.npy", img)
np.save(tmp / "gx_in_mono.npy", L[..., None])

official = r'''
import sys, numpy as np, logging
logging.disable(logging.CRITICAL)
from graxpert.background_extraction import extract_background
for tag in ("rgb", "mono"):
    X = np.load(sys.argv[1] + f"/gx_in_{tag}.npy")
    B = extract_background(X.copy(), np.zeros((0, 2)), "AI", 0.0, 1, 25, "thin_plate", 3, "Subtraction", sys.argv[2],
                           progress=None, ai_gpu_acceleration=False)
    np.save(sys.argv[1] + f"/gx_off_{tag}.npy", np.asarray(B, np.float32))
'''
gxpy = ROOT.parent / "tools" / "gx" / "Scripts" / "python.exe"
subprocess.run([str(gxpy), "-c", official, str(tmp), str(GX_MODEL)], check=True)

res = {}
for tag, X in (("rgb", img), ("mono", L)):
    mine = gx.background(X)
    off = np.load(tmp / f"gx_off_{tag}.npy")
    off = off[..., 0] if tag == "mono" else off
    d = np.abs(mine - off)
    res[tag] = dict(max_abs=float(d.max()), max_rel_to_sky=float(d.max() / np.median(off)), shape=list(off.shape))
print(json.dumps(res, indent=1))
json.dump(res, open(OUT / "check_gx.json", "w"), indent=1)
for f in tmp.glob("gx_*.npy"):
    f.unlink()
