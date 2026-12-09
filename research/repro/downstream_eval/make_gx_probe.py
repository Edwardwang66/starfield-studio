"""Write a 512 px crop as FITS so the GraXpert CLI can run once and download its model."""
from pathlib import Path

import numpy as np
from astropy.io import fits

from syseval.frames import load_frame

HERE = Path(__file__).resolve().parent
img = load_frame("IMG_4144")["img"]
H, W = img.shape[:2]
c = img[H // 2 - 256:H // 2 + 256, W // 2 - 256:W // 2 + 256]
c = np.clip(c / max(float(np.percentile(c, 99.9)), 1e-6), 0, 1).astype(np.float32)
out = HERE / "out" / "gx_probe.fits"
out.parent.mkdir(parents=True, exist_ok=True)
fits.PrimaryHDU(np.moveaxis(c, -1, 0)).writeto(out, overwrite=True)
print(out)
