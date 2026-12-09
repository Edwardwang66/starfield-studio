"""Supplementary experiment (after the main test): the deblurring methods with the detector kernel fixed at the
phone's native star width (5.4 px) instead of the FWHM measured on each output.

Motivation: with the measured FWHM (3.2-3.7 px on gxflux) the detector scores a star by its sharp core and largely
ignores the flux gxflux puts back as a broad pedestal; 40 moderately bright real stars fall just under the threshold
(analysis/gxflux_missed.py). Here every configuration, raw included, uses the same 5.4 px kernel.

The frozen config is not edited: this wrapper switches the detector protocol to "fixed" (suffix "") in this process
only and runs run.run_frame frame by frame into out/runs/dblr_test_k54.
usage: uv run python analysis/run_fixed_kernel.py
then:  uv run python report.py --run dblr_test_k54 --split test --protocol fixed
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syseval.config import P, SPLITS

P.det_protocols = ("",)            # fixed 5.4 px kernel only, for this process
import run                         # noqa: E402  (run.py at the project root)

RUN = "dblr_test_k54"
B, I = ["none"], ["none", "gxdec", "gxflux@2"]

if __name__ == "__main__":
    t0 = time.time()
    for fid in SPLITS["test"]:
        _, sec = run.run_frame(fid, B, I, RUN)
        print(f"{fid}: {sec:.0f}s (total {time.time() - t0:.0f}s)", flush=True)
