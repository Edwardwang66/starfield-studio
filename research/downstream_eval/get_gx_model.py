"""Copy GraXpert's deconv-stellar 1.0.0 model to models/ (checked against the frozen SHA-256).
Looks in GraXpert's data folder, or takes --src <model.onnx>."""
import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DST = HERE / "models" / "deconv-stellar-1.0.0" / "model.onnx"
SHA = "c9a8a2a4fa40eaca6c3d62f68d060cbeed3f583ca8d6ec07d5f860957f356bba"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def candidates():
    roots = [Path(os.environ.get(v, "")) for v in ("LOCALAPPDATA", "APPDATA")] + [Path.home()]
    for r in roots:
        g = r / "GraXpert"
        if r and g.exists():
            for p in g.rglob("model.onnx"):
                s = str(p).lower()
                if "deconv" in s and "star" in s and "1.0.0" in s:
                    yield p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="")
    a = ap.parse_args()
    if DST.exists() and sha256(DST) == SHA:
        print(f"model already in place: {DST}")
        return 0
    srcs = [Path(a.src)] if a.src else list(candidates())
    for p in srcs:
        if p.exists() and sha256(p) == SHA:
            DST.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, DST)
            print(f"copied {p} -> {DST} (SHA-256 matches the frozen model)")
            return 0
        print(f"skipped {p}: not found or SHA-256 differs from the frozen deconv-stellar 1.0.0")
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
