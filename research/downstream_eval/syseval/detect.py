"""Downstream detector: photutils DAOStarFinder, fixed parameters for every configuration.

fwhm = 5.4 px; min_separation is set explicitly (photutils 3.x defaults to 2.5 * fwhm, which would merge every pair
closer than 13.5 px). Scores are in units of a robust NOISE estimate sigma_n (MAD of the high-passed image), not the
tutorial's global sigma-clipped std, because a sky gradient inflates that std and would cut the raw image's
candidate list short. Each row also carries g2n = std_global / sigma_n, so the tutorial operating point
"threshold = 5 * std_global" is `score >= 5 * g2n`.
`fwhm=None` uses the fixed 5.4 px; the "auto" protocol passes the FWHM measured on the image itself
(standard DAOStarFinder usage: the kernel should match the stars in the image being searched).
`negative=True` runs the same detector on the inverted image (false-alarm estimate; only detections far from real
stars are used, since the zero-sum DAOFIND kernel makes rings around inverted stars)."""
import numpy as np
import pandas as pd
import cv2
from astropy.stats import sigma_clipped_stats
from photutils.detection import DAOStarFinder

from .config import P


def noise_sigma(L):
    hp = L - cv2.GaussianBlur(L, (0, 0), 8.0)
    s = hp[::3, ::3]
    return float(1.4826 * np.median(np.abs(s - np.median(s))))


def dao_detect(L, negative=False, fwhm=None):
    data = -L if negative else L
    _, med, std = sigma_clipped_stats(data[::2, ::2], sigma=3.0, maxiters=5)
    sig = noise_sigma(L)
    t = DAOStarFinder(threshold=P.det_low * sig, fwhm=fwhm or P.dao_fwhm, min_separation=P.dao_min_separation)(data - med)
    if t is None or len(t) == 0:
        return pd.DataFrame(dict(x=[], y=[], score=[], g2n=[]))
    score = P.det_low * 10 ** (-0.4 * np.asarray(t["daofind_mag"], float))
    return pd.DataFrame(dict(x=np.asarray(t["x_centroid"], float), y=np.asarray(t["y_centroid"], float),
                             score=score, g2n=float(std / sig)))
