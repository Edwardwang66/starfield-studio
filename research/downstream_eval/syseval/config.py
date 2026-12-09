"""Paths, frame splits and every fixed parameter of the background (B) + blur (I) evaluation.

Change parameters here (and only here) on dev/val frames; freeze them (config_frozen_*.py) before running `test`.
See experiment_plan_background_blur.md.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # research/downstream_eval
REPO = ROOT.parents[1]                              # the repro/ folder
# Every path can be overridden by an environment variable; the defaults follow the repository layout.
OUT = Path(os.environ.get("SYSEVAL_OUT", REPO / "out"))                        # all runs, catalogues and reports
DATA = Path(os.environ.get("SKYBG_DATA", REPO / "data" / "photo_aligned"))    # paired dataset (see data/README.md)
DNG_DIR = Path(os.environ.get("SYSEVAL_DNG", REPO / "data" / "phone_dng"))    # only used if a pair has no input.tiff
# Folder that holds the skybg package. Default: the original background package (research/background), used by
# the main run of Table 3. The noise, gx72 and chain runs used research/skybg_standin (set by their scripts).
REPRO = Path(os.environ.get("SKYBG_REPRO", REPO / "research" / "background"))

# GraXpert BGE 1.0.1 model copied into the project (independent worker processes cannot see %LOCALAPPDATA%)
os.environ.setdefault("SKYBG_GX_MODEL", str(ROOT / "models" / "bge-1.0.1" / "model.onnx"))
if str(REPRO) not in sys.path:
    sys.path.insert(0, str(REPRO))
os.environ.setdefault("SKYBG_ORT_THREADS", "2")

# Time split (<= 4117 development/validation, >= 4119 test). Every phone frame with normal sky is usable because
# both downstream tasks use injected stars as truth (no Canon needed). input.tiff if present, otherwise the DNG.
_F = lambda *ids: [f"IMG_{i}" for i in ids]
SPLITS = {
    "dev": _F(4094, 4095, 4096, 4097, 4098, 4102, 4103, 4105, 4107, 4108),
    "val": _F(4109, 4110, 4111, 4113, 4114, 4115, 4117),
    "test": _F(4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144),
    "cloud": _F(4100, 4125, 4137, 4138),
}

SENSOR_W, SENSOR_H = 4032, 3024     # full iPhone 48 mm frame; crops keep this pixel grid


class P:
    # stars / PSF
    fwhm_phone = 5.4        # px, median phone star FWHM in the manifest (~5.45)
    psf_snr_min = 50.0      # matched-filter SNR of stars used to build a PSF
    psf_snr_fallback = 30.0
    sat_level = 0.8         # any channel above this within 5x5 -> treated as saturated
    psf_isolation = 20.0    # px, no other >=5 sigma peak this close

    # I: star-layer Wiener toward a Gaussian target (mid-term design)
    target_fwhm = 4.5       # mid-term target; 3.5 px tried on val (tune run)
    wiener_k = 0.003        # dev frames 4096/4102: minor-axis FWHM ~4.5 px; re-checked on val
    wiener_mode = "layer"   # filter only the masked star layer S, output Y - S + W(S)
    mask_snr = 5.0          # stars that enter the star layer
    local_min_stars, local_prior, local_feather = 8, 12.0, 256   # mid-term per-frame 2x2 PSF (wloc, not run)
    # I improved (wmap): PSF map pooled over the dev frames on a sensor grid
    psfmap_nx, psfmap_ny = 4, 3       # zones of ~1008 x 1008 px on the 4032 x 3024 sensor
    psfmap_min_stars = 15             # zones with fewer stars borrow the mean of their neighbours
    psfmap_feather = 256              # px, blend width across zone borders
    # I AI (gxdec): GraXpert stellar deconvolution 1.0.0; psfsize = the frame's own measured FWHM
    gxdec_strength = 0.5

    # detector: photutils DAOStarFinder, fixed for every configuration
    det_low = 3.0           # candidates are kept down to this score (sigma_n); every equal-FA threshold seen is >= 3.2
    det_default = 5.0       # tutorial operating point: 5 x global std (score >= 5 * g2n); reported only
    dao_fwhm = 5.4
    det_protocols = ("_a",)   # "_a" = fwhm measured on each output image (standard usage); add "" for fixed 5.4 px
    dao_min_separation = 0.0  # photutils 3.x default is 2.5*fwhm = 13.5 px, which would make close pairs impossible

    # equal-false-alarm operating point (inverted image, far from real stars)
    fa_budget = 1.0         # inverted-image detections per MP allowed; every configuration gets its own threshold
    fa_star_score = 10.0    # real stars = raw-frame detections >= 10 sigma_n ...
    fa_star_radius = 30.0   # ... inverted detections within 30 px of them are kernel/ring effects, not noise

    # scoring
    match_r = 3.0           # T1 single stars
    bright_score = 50.0     # "bright star" for the fragment guardrail
    frag_radius = 25.0

    # T1 injection: single stars
    inj_snr = (2.0, 3.0, 4.5, 6.5, 10.0, 15.0)   # matched-filter SNR on the raw frame (Gaussian 5.4 px filter, MAD noise)
    inj_per_bin = 20
    # T2 injection: close pairs + single controls
    pair_seps = (3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0)
    pair_ratios = (1.0, 1.0 / 3.0)   # secondary / primary flux
    pair_per = 5                     # pairs per (separation, ratio) per frame
    pair_snr = 30.0                  # primary star SNR
    control_n = 40                   # single stars with the summed flux of a pair (half 1:1, half 1:3)
    split_radius = 8.0               # px, >= 2 detections this close to a control = false split
    # placement
    inj_margin = 48
    inj_sep = 40.0          # px between injection sites and from bright stars
    inj_avoid = 15.0        # px from any >=3 sigma peak of the raw frame
    inj_donors = 5          # injected PSF = mean of the nearest bright isolated real stars

    # photometry
    ap_r = 10.0             # total-flux aperture (sharpening moves flux inward; DC gain must stay 1)
    ap_ann = (13.0, 17.0)

    # guardrails (from the plan)
    g_flux = 0.05           # bright-star flux ratio within 1 +- 5 %; injected singles (SNR >= 6.5) per-bin change <= 5 %
    g_centroid = 0.5        # px worse than raw at most
    g_ring = -0.05          # dark ring >= -5 % of peak
    g_split = 0.02          # false-split rate at most raw + 2 percentage points
    g_frag = 1.5            # bright-star fragments at most 1.5 x raw

    seed = 253
