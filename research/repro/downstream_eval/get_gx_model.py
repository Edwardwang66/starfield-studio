"""Copy GraXpert's AI models into models/ (each checked against the SHA-256 frozen before the test run):
  deconv: deconv-stellar 1.0.0, used by the blur module (GraXpert deconvolution, gxflux)
  bge:    background extraction (BGE) 1.0.1, used by the GraXpert BGE background row
Looks in GraXpert's data folder, or takes --src <model.onnx>.

usage: python get_gx_model.py [--which deconv|bge|all] [--src path]   (exit code 1 if a model is still missing)"""
import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = {
    "deconv": dict(dst=HERE / "models" / "deconv-stellar-1.0.0" / "model.onnx",
                   sha="c9a8a2a4fa40eaca6c3d62f68d060cbeed3f583ca8d6ec07d5f860957f356bba", words=("deconv", "star", "1.0.0")),
    "bge": dict(dst=HERE / "models" / "bge-1.0.1" / "model.onnx",
                sha="4ed3ef68c9f44e821ea4e47572770bb9d4d5df447feae3e758d4c0480fca1f03", words=("bge", "1.0.1")),
}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def candidates(words):
    roots = [Path(os.environ[v]) for v in ("LOCALAPPDATA", "APPDATA") if os.environ.get(v)]
    roots += [Path.home(), Path.home() / ".local" / "share", Path.home() / "Library" / "Application Support"]
    for r in roots:
        g = r / "GraXpert"
        if g.exists():
            for p in g.rglob("model.onnx"):
                s = str(p).lower()
                if all(w in s for w in words):
                    yield p


def get(name, src=""):
    m = MODELS[name]
    if m["dst"].exists() and sha256(m["dst"]) == m["sha"]:
        print(f"{name}: in place ({m['dst']})")
        return True
    for p in ([Path(src)] if src else list(candidates(m["words"]))):
        if p.exists() and sha256(p) == m["sha"]:
            m["dst"].parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, m["dst"])
            print(f"{name}: copied {p} -> {m['dst']} (SHA-256 matches the frozen model)")
            return True
        print(f"{name}: skipped {p} (not found, or SHA-256 differs from the frozen model)")
    print(f"{name}: not found")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--which", default="deconv", choices=["deconv", "bge", "all"])
    ap.add_argument("--src", default="", help="an existing model.onnx (only with --which deconv or bge)")
    a = ap.parse_args()
    names = list(MODELS) if a.which == "all" else [a.which]
    ok = [get(n, a.src if len(names) == 1 else "") for n in names]
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
