"""Paths and fixed settings of the background experiments. Data are read in place (not copied).
Every path can be overridden by an environment variable; the defaults follow the repository layout."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]                      # research/repro/background
REPO = ROOT.parent                                              # research/repro/ (holds data/, out/)
OUT = Path(os.environ.get("SKYBG_OUT", REPO / "out" / "background"))
OUT.mkdir(parents=True, exist_ok=True)
DATA = Path(os.environ.get("SKYBG_DATA", REPO / "data" / "photo_aligned"))


def _gx_model():
    """GraXpert BGE 1.0.1: SKYBG_GX_MODEL, else the copy made by `reproduce.py model`, else GraXpert's own folder."""
    if os.environ.get("SKYBG_GX_MODEL"):
        return Path(os.environ["SKYBG_GX_MODEL"])
    local = REPO / "downstream_eval" / "models" / "bge-1.0.1" / "model.onnx"
    if local.exists():
        return local
    return Path(os.environ.get("LOCALAPPDATA", "")) / "GraXpert" / "GraXpert" / "bge-ai-models" / "1.0.1" / "model.onnx"


GX_MODEL = _gx_model()

GRID = 12            # 12 x 12 sampling cells
SEED = 253

# The background experiments B, C and R were run when the dataset held these 20 phone frames. Later pairs are
# left out so that the numbers of the report are reproduced; set SKYBG_ALL_PAIRS=1 to use every pair.
FROZEN_PAIRS = [
    "IMG_4094__463A7451",
    "IMG_4096__463A7453",
    "IMG_4097__463A7454",
    "IMG_4098__463A7455",
    "IMG_4100__463A7457",
    "IMG_4102__463A7459",
    "IMG_4103__463A7460",
    "IMG_4105__463A7462",
    "IMG_4109__463A7466",
    "IMG_4110__463A7467",
    "IMG_4114__463A7471",
    "IMG_4115__463A7472",
    "IMG_4117__463A7474",
    "IMG_4120__463A7477",
    "IMG_4121__463A7478",
    "IMG_4132__463A7489",
    "IMG_4135__463A7492",
    "IMG_4137__463A7494",
    "IMG_4138__463A7495",
    "IMG_4144__463A7501",
]


def pairs_with(*files):
    """Pair folders that contain all the given files (restricted to FROZEN_PAIRS unless SKYBG_ALL_PAIRS=1)."""
    allow = None if os.environ.get("SKYBG_ALL_PAIRS") == "1" else set(FROZEN_PAIRS)
    out = []
    for d in sorted(DATA.glob("IMG_*")):
        if (allow is None or d.name in allow) and all((d / f).exists() for f in files):
            out.append(d.name)
    return out
