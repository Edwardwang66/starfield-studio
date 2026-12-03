"""Their report.py, unchanged, with one switch: --fa negsym reads the 'negsym' catalogue (N(-Y)) wherever
report.py reads the inverted-image catalogue. Default --fa paper = their rule (-N(Y))."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("SKYBG_REPRO", str(HERE / "skybg_stub"))
os.environ.setdefault("SKYBG_DATA", "D:/ece253_star_data/photo_aligned")
os.environ.setdefault("SYSEVAL_OUT", str(HERE.parent / "out"))
sys.path.insert(0, str(HERE.parent.parent / "downstream_eval"))
import report as R

fa = "paper"
if "--fa" in sys.argv:
    i = sys.argv.index("--fa"); fa = sys.argv[i + 1]; del sys.argv[i:i + 2]
if fa == "negsym":
    _cat = R.Run.cat
    R.Run.cat = lambda self, f, cfg, kind: _cat(self, f, cfg, "negsym" if kind == "neg" else kind)
    # write to a separate tag so both rules coexist
    _wr, _fig = R.write_report, R.figures
    R.write_report = lambda run, S, R1, R2, RAW, anchor, sel, tag="", protocol="auto": _wr(run, S, R1, R2, RAW, anchor, sel, tag + "_negsym", protocol)
    R.figures = lambda run, S, R1, R2, RAW, sel, tag="": _fig(run, S, R1, R2, RAW, sel, tag + "_negsym")
    _to_csv = R.pd.DataFrame.to_csv
    def to_csv(self, path=None, *a, **k):
        if path is not None and str(path).endswith(".csv") and "runs" in str(path):
            path = str(path)[:-4] + "_negsym.csv"
        return _to_csv(self, path, *a, **k)
    R.pd.DataFrame.to_csv = to_csv
border = 0
if "--border" in sys.argv:
    i = sys.argv.index("--border"); border = float(sys.argv[i + 1]); del sys.argv[i:i + 2]
if border > 0:
    import json as _j
    _cat2 = R.Run.cat
    def cat_b(self, f, cfg, kind):
        df = _cat2(self, f, cfg, kind)
        if kind not in ("neg", "negsym") or len(df) == 0:
            return df
        H, W = _j.load(open(self.dir / "frames" / f / "frame.json"))["shape"]
        return df[(df.x >= border) & (df.y >= border) & (df.x < W - border) & (df.y < H - border)]
    R.Run.cat = cat_b
    for name in ("write_report", "figures"):
        pass
    _to_csv2 = R.pd.DataFrame.to_csv
    def to_csv2(self, path=None, *a, **k):
        if path is not None and str(path).endswith(".csv") and "runs" in str(path):
            path = str(path)[:-4] + f"_b{int(border)}.csv"
        return _to_csv2(self, path, *a, **k)
    R.pd.DataFrame.to_csv = to_csv2
    _wr2, _fig2 = R.write_report, R.figures
    R.write_report = lambda run, S, R1, R2, RAW, anchor, sel, tag="", protocol="auto": _wr2(run, S, R1, R2, RAW, anchor, sel, tag + f"_b{int(border)}", protocol)
    R.figures = lambda run, S, R1, R2, RAW, sel, tag="": _fig2(run, S, R1, R2, RAW, sel, tag + f"_b{int(border)}")
R.main()
