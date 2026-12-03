"""Their analysis/tutorial_threshold.py, unchanged, run on the noise configs.
--fa negsym: inverted-frame peaks come from N(-Y) (scores already in sigma_n of N(Y)) and are divided by the
g2n of N(Y), so both sides are compared against k x the global std of N(Y). Identical to the paper rule for
methods that are odd in sign."""
import os, sys, runpy
from pathlib import Path
HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
EVAL = HERE.parent.parent / "downstream_eval"
sys.path.insert(0, str(EVAL))
import report as R
fa = "paper"
if "--fa" in sys.argv:
    i = sys.argv.index("--fa"); fa = sys.argv[i + 1]; del sys.argv[i:i + 2]
if fa == "negsym":
    _cat = R.Run.cat
    def cat(self, f, cfg, kind):
        if kind != "neg":
            return _cat(self, f, cfg, kind)
        n = _cat(self, f, cfg, "negsym").copy()
        if len(n):
            n["g2n"] = float(_cat(self, f, cfg, "base").g2n.iloc[0])
        return n
    R.Run.cat = cat
sys.argv[0] = str(EVAL / "analysis" / "tutorial_threshold.py")
runpy.run_path(sys.argv[0], run_name="__main__")
