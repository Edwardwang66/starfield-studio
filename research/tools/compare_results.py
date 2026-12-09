"""Compare your runs in out/runs/ with the reference results shipped in results/.

    uv run tools/compare_results.py [--out out]

For every run that exists (chain, noise72, gx72) it prints the main numbers of each configuration next to the
reference, then runs tools/check_report_numbers.py on your runs. Runs on other hardware can differ in the last
digit (ONNX Runtime CPU vs DirectML for the GraXpert model; bootstrap intervals are seeded and should match).
"""
import argparse
import subprocess
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
PAIRS = {"chain": "chain", "noise72": "noise", "gx72": "blur_symmetric"}
COLS = [("snr50", 2), ("dmag", 2), ("s50", 2), ("ds50", 2), ("frac6", 2), ("star_flux", 2), ("inj_flux_dev", 3),
        ("frag_ratio", 2)]


def e2(d, fa):
    p = d / f"e2_{fa}_main.csv"
    if not p.exists():
        return {}
    e = pd.read_csv(p)
    return e[e.bin.isin(["2-4", "4-6", "6-10"])].groupby("cfg").k.sum().to_dict()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "out"))
    a = ap.parse_args()
    runs = Path(a.out) / "runs"
    found = False
    for run, ref in PAIRS.items():
        for tag, fa in (("", "paper"), ("_negsym", "negsym")):
            new_p, ref_p = runs / run / f"summary{tag}.csv", REPO / "results" / ref / f"summary{tag}.csv"
            if not new_p.exists():
                continue
            found = True
            N, R = pd.read_csv(new_p).set_index("cfg"), pd.read_csv(ref_p).set_index("cfg")
            En, Er = e2(runs / run, fa), e2(REPO / "results" / ref, fa)
            print(f"\n## {run} ({'symmetric' if fa == 'negsym' else '-D(Y)'} rule): yours / reference")
            print(f"{'config':24s}" + "".join(f"{c:>16s}" for c, _ in COLS) + f"{'E2 found':>12s}")
            worst = 0.0
            for c in N.index:
                if c not in R.index:
                    print(f"{c:24s}  (not in the reference)")
                    continue
                cells = []
                for col, nd in COLS:
                    x, y = float(N.loc[c, col]), float(R.loc[c, col])
                    worst = max(worst, abs(x - y) if col != "snr50" else abs(x - y) / y)
                    cells.append(f"{x:.{nd}f}/{y:.{nd}f}")
                cells.append(f"{En.get(c, float('nan')):.0f}/{Er.get(c, float('nan')):.0f}")
                print(f"{c:24s}" + "".join(f"{x:>16s}" for x in cells[:-1]) + f"{cells[-1]:>12s}")
            print(f"largest difference: {worst:.3f}")
    if not found:
        sys.exit(f"no runs found in {runs}; run `uv run reproduce.py chain` (or noise, blur-symmetric) first")
    print("\n## Numbers printed in the report, recomputed from your runs")
    subprocess.run([sys.executable, str(REPO / "tools" / "check_report_numbers.py"), "--runs", str(runs)])


if __name__ == "__main__":
    main()
