"""One entry point for every experiment in the report. Run it with uv from this folder (research/repro/):

    uv run reproduce.py check             # is the dataset in place? is the GraXpert model in place?
    uv run reproduce.py model             # get the GraXpert deconvolution model (needed by the blur module)
    uv run reproduce.py smoke             # one test frame through the chain (~1 min on a GPU, ~12 min on 2 CPU cores)
    uv run reproduce.py chain             # Table 6: restoration chains B, B+N, B+N+I, B+I (12 test frames)
    uv run reproduce.py noise             # Table 3, noise rows: starlet (conv.), starlet per scale (ours)
    uv run reproduce.py blur-symmetric    # Discussion: deconvolution re-scored with the symmetric false-alarm rule
    uv run reproduce.py main              # Table 3, background and blur rows; Table 5 inputs
    uv run reproduce.py background        # Table 4 (columns A and B): background accuracy with known truth
    uv run reproduce.py compare           # compare everything you ran with the reference numbers in results/
    uv run reproduce.py all               # check, model, chain, noise, blur-symmetric, main, background, compare

Outputs go to out/ (set SYSEVAL_OUT to change it); the dataset is read from data/photo_aligned (set SKYBG_DATA).
Each step writes a log to out/logs/. Steps resume: a frame/configuration that is already done is skipped.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent             # research/repro: environment, data/, out/, results/
CODE = REPO.parent                                 # research/: the code
EVAL = CODE / "downstream_eval"
TEAM = CODE / "noise_denoise" / "team_eval"
BG = CODE / "background"            # original background package skybg + background experiments
STANDIN = CODE / "skybg_standin"     # re-implemented skybg used by the noise, gx72 and chain runs
DATA = Path(os.environ.get("SKYBG_DATA", REPO / "data" / "photo_aligned"))
OUT = Path(os.environ.get("SYSEVAL_OUT", REPO / "out"))
MODEL = EVAL / "models" / "deconv-stellar-1.0.0" / "model.onnx"
BGE_MODEL = EVAL / "models" / "bge-1.0.1" / "model.onnx"
LOGS = OUT / "logs"

TEST = [f"IMG_{i}" for i in (4119, 4120, 4121, 4122, 4127, 4129, 4130, 4131, 4132, 4134, 4135, 4144)]
CANON = [f"IMG_{i}" for i in (4119, 4120, 4121, 4127, 4130, 4131, 4135, 4144)]   # test frames with a usable Canon frame
CANON_VAL = [f"IMG_{i}" for i in (4109, 4114, 4115, 4117)]                          # also in the Canon truth catalogue
BG_FRAMES = [f"IMG_{i}" for i in (4094, 4096, 4097, 4098, 4100, 4102, 4103, 4105, 4109, 4110, 4114, 4115, 4117, 4120,
                                  4121, 4132, 4135, 4137, 4138, 4144)]            # background experiments B, C, R

# Noise configurations of Table 3. The residual CNN rows (cnn_s*, cnnflux_s*) need the trained checkpoints and
# PyTorch; they are not part of the default reproduction (see README, "Residual CNN").
NOISE_CFGS = "none,starletw_k5,starlet_k4,gauss"
CHAIN_CFGS = "none+none,pr+none,pr+starlet_k4,pr+starlet_k4.gxflux,pr+gxflux"


def env(extra=None):
    e = dict(os.environ)
    e.update({k: str(v) for k, v in (extra or {}).items()})
    e.setdefault("SKYBG_DATA", str(DATA))
    e.setdefault("SYSEVAL_OUT", str(OUT))
    e.setdefault("SYSEVAL_DML_DEVICE", "0")       # DirectML GPU index (Windows); CPU elsewhere
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONWARNINGS"] = "ignore"
    return e


def step(name, script, *args, extra_env=None):
    """Run one script with the current interpreter (the uv environment), tee its output to out/logs/<name>.log."""
    LOGS.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-W", "ignore", str(script), *map(str, args)]
    print(f"\n=== {name} ===\n$ {' '.join(cmd[3:])}", flush=True)
    t0 = time.time()
    with open(LOGS / f"{name}.log", "w", encoding="utf-8") as log:
        p = subprocess.Popen(cmd, cwd=script.parent if script.parent.name != "analysis" else script.parents[1],
                             env=env(extra_env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
        for line in p.stdout:
            sys.stdout.write(line)
            log.write(line)
        p.wait()
    if p.returncode:
        sys.exit(f"step '{name}' failed (exit {p.returncode}); see {LOGS / (name + '.log')}")
    print(f"--- {name}: {time.time() - t0:.0f} s", flush=True)


# ----------------------------------------------------------------------------- checks
def frame_dirs():
    if not (DATA / "run_results.json").exists():
        return {}
    return {d.name[:8]: d for d in DATA.iterdir() if d.is_dir() and d.name.startswith("IMG_")}


def cmd_check(_a=None, quiet=False):
    ok = True
    dirs = frame_dirs()
    print(f"dataset: {DATA}")
    if not dirs:
        print("  MISSING: run_results.json and the IMG_xxxx__463Axxxx folders. See data/README.md.")
        ok = False
    else:
        miss = [f for f in TEST if f not in dirs or not (dirs[f] / "input.tiff").exists()]
        miss_c = [f for f in CANON if f in dirs and not (dirs[f] / "target_noisy.tiff").exists()]
        print(f"  {len(dirs)} pair folders; test frames present: {len(TEST) - len(miss)}/12"
              + (f" (missing {', '.join(miss)})" if miss else ""))
        if miss_c:
            print(f"  missing target_noisy.tiff (Canon check E2) for {', '.join(miss_c)}")
        ok &= not miss
    print(f"GraXpert deconvolution model: {'found' if MODEL.exists() else 'MISSING (run: uv run reproduce.py model)'}")
    print(f"GraXpert BGE model (background row of Table 3, Table 4): "
          f"{'found' if BGE_MODEL.exists() else 'missing (run: uv run reproduce.py model)'}")
    try:
        import onnxruntime as ort
        print(f"ONNX Runtime {ort.__version__}, providers: {', '.join(ort.get_available_providers())}")
    except ImportError:
        print("onnxruntime not installed: run `uv sync`")
        ok = False
    print(f"outputs: {OUT}")
    if not ok and not quiet:
        sys.exit(1)
    return ok


def need_data(frames=TEST):
    dirs = frame_dirs()
    miss = [f for f in frames if f not in dirs]
    if miss:
        sys.exit(f"dataset not found or incomplete in {DATA} (missing {', '.join(miss)}). See data/README.md.")


def need_model():
    if not MODEL.exists():
        sys.exit("GraXpert deconvolution model missing: run `uv run reproduce.py model` first.")


# ----------------------------------------------------------------------------- steps
def cmd_model(a):
    """Copy GraXpert's deconv-stellar 1.0.0 (blur) and BGE 1.0.1 (background) models into
    research/downstream_eval/models (SHA-256 checked). If GraXpert has never downloaded them, run the GraXpert CLI once
    (through uvx) on a small crop, which downloads them."""
    which = getattr(a, "which", "all")
    src = ["--src", a.src] if getattr(a, "src", "") else []
    if which != "all" or src:
        r = subprocess.run([sys.executable, str(EVAL / "get_gx_model.py"), "--which", which if which != "all" else "deconv", *src],
                           cwd=EVAL, env=env())
        if r.returncode:
            sys.exit("the file given with --src is not the frozen model" if src else "model not found")
        return
    if subprocess.run([sys.executable, str(EVAL / "get_gx_model.py"), "--which", "all"], cwd=EVAL, env=env()).returncode == 0:
        return
    need_data(["IMG_4144"])
    step("gx_probe", EVAL / "make_gx_probe.py")
    if not shutil.which("uvx"):
        sys.exit("uvx not found: install uv (https://docs.astral.sh/uv/) or pass --which deconv|bge --src <model.onnx>")
    extra = "graxpert[directml]" if sys.platform == "win32" else "graxpert"
    probe = EVAL / "out" / "gx_probe.fits"
    for cmd, ver, model in (("deconv-stellar", "1.0.0", MODEL), ("background-extraction", "1.0.1", BGE_MODEL)):
        if model.exists():
            continue
        print(f"\n=== GraXpert CLI ({extra}) downloads {cmd} {ver} ===", flush=True)
        subprocess.run(["uvx", "--python", "3.12", "--prerelease", "allow", "--from", extra, "graxpert", str(probe),
                        "-cli", "-cmd", cmd, "-ai_version", ver, "-output", str(EVAL / "out" / f"gx_probe_{cmd}")], cwd=EVAL)
    r = subprocess.run([sys.executable, str(EVAL / "get_gx_model.py"), "--which", "all"], cwd=EVAL, env=env())
    if not MODEL.exists():
        sys.exit("could not find the deconvolution model GraXpert downloaded; pass it with --which deconv --src <model.onnx>")
    if r.returncode:
        print("BGE model not found: the GraXpert BGE background row is skipped (pass it with --which bge --src <model.onnx>)")


def cmd_canon(_a=None, out=None, repro=STANDIN):
    """Canon truth catalogue for E2 (real stars confirmed by the Canon frame), built from 8 test and 4 val frames.
    The phone SNR of each truth star uses the sky model of the skybg package, so the truth set depends on it:
    stand-in (noise, gx72, chain runs) 859 stars at phone SNR 2-10; original package (main run) 887 stars.
    For the stand-in, if some of the 12 frames are not downloaded, the reference catalogue in results/canon is used."""
    out = Path(out or OUT)
    dst = out / "canon"
    if (dst / "summary.json").exists():
        print(f"Canon truth already in {dst}")
        return
    dirs = frame_dirs()
    if all(f in dirs and (dirs[f] / "target_noisy.tiff").exists() for f in CANON + CANON_VAL):
        step(f"canon_truth{'' if repro == STANDIN else '_main'}", EVAL / "analysis" / "canon_truth.py",
             extra_env={"SKYBG_REPRO": repro, "SYSEVAL_OUT": out})
    elif repro == STANDIN:
        dst.mkdir(parents=True, exist_ok=True)
        for f in (REPO / "results" / "canon").iterdir():
            shutil.copy2(f, dst / f.name)
        print(f"Canon frames not all present: copied the reference Canon truth catalogue to {dst}")
    else:
        sys.exit("the Canon truth of the main run needs target_noisy.tiff of IMG_4109, 4114, 4115, 4117 and of the 8 "
                 "Canon test frames; download them (data/README.md)")


def cmd_smoke(a):
    need_data([a.frame])
    need_model()
    step("smoke", EVAL / "run_chain.py", "--frames", a.frame, "--run", "chain_smoke", "--workers", 1)
    compare_smoke(a.frame)


def cmd_chain(a):
    need_data()
    need_model()
    cmd_canon()
    step("chain_run", EVAL / "run_chain.py", "--split", "test", "--run", "chain", "--workers", a.workers)
    for fa in ("paper", "negsym"):
        extra = [] if fa == "paper" else ["--fa", "negsym"]
        step(f"chain_report_{fa}", TEAM / "report_n.py", "--run", "chain", "--split", "test", *extra)
        step(f"chain_e2_{fa}", TEAM / "e2_n.py", "--run", "chain", "--fa", fa)


def cmd_noise(a):
    need_data()
    cmd_canon()
    cfgs = NOISE_CFGS + (",cnn_s0,cnn_s1,cnn_s2,cnnflux_s0_sig2,cnnflux_s1_sig2,cnnflux_s2_sig2" if a.with_cnn else "")
    step("noise_run", TEAM / "run_n.py", "--split", "test", "--N", cfgs, "--run", "noise72", "--workers", a.workers)
    for fa in ("paper", "negsym"):
        extra = [] if fa == "paper" else ["--fa", "negsym"]
        step(f"noise_report_{fa}", TEAM / "report_n.py", "--run", "noise72", "--split", "test", *extra)
        step(f"noise_e2_{fa}", TEAM / "e2_n.py", "--run", "noise72", "--fa", fa)
        tcfgs = ",".join("none+" + c for c in cfgs.split(","))
        step(f"noise_tutorial_{fa}", TEAM / "tutorial_n.py", "--run", "noise72", "--split", "test", *extra,
             "--cfgs", tcfgs, "--out", OUT / "runs" / "noise72" / f"tutorial_threshold{'' if fa == 'paper' else '_negsym'}.csv")
    step("noise_roc", TEAM / "roc_n.py", "--run", "noise72", "--fa", "negsym")
    purity("noise72")


def purity(run):
    """Canon check without an inverted frame (purity.csv, purity_topn.csv)."""
    if not (OUT / "canon_full").exists():
        step("purity_canon", TEAM / "purity_n.py", "--canon")
    step(f"{run}_purity", TEAM / "purity_n.py", "--run", run)


def cmd_blur_symmetric(a):
    need_data()
    need_model()
    cmd_canon()
    step("gx72_run", TEAM / "run_i.py", "--split", "test", "--I", "none,wglob,gxdec,gxflux", "--run", "gx72",
         "--workers", a.workers)
    for fa in ("paper", "negsym"):
        extra = [] if fa == "paper" else ["--fa", "negsym"]
        step(f"gx72_report_{fa}", TEAM / "report_n.py", "--run", "gx72", "--split", "test", *extra)
        step(f"gx72_e2_{fa}", TEAM / "e2_n.py", "--run", "gx72", "--fa", fa)
    purity("gx72")


def cmd_main(a):
    """Table 3, background and blur rows, and the fixed-kernel run of Table 5, with the original background package
    (research/background/skybg). Outputs go to out/main/ (its own Canon truth: the sky model differs from the
    stand-in). GraXpert BGE runs if its model is in place (`reproduce.py model`)."""
    need_data()
    need_model()
    om = OUT / "main"
    E = {"SKYBG_REPRO": BG, "SYSEVAL_OUT": om, "SKYBG_GX_MODEL": BGE_MODEL}
    cmd_canon(out=om, repro=BG)
    B = "none,poly2,gx,pr" if BGE_MODEL.exists() else "none,poly2,pr"
    if "gx" not in B:
        print("GraXpert BGE model missing: the gx background row is skipped")
    step("main_background_run", EVAL / "run.py", "--split", "test", "--B", B, "--I", "none", "--run", "test",
         "--workers", a.workers, extra_env=E)
    step("main_background_report", EVAL / "report.py", "--run", "test", "--split", "test", extra_env=E)
    step("main_blur_run", EVAL / "run.py", "--split", "test", "--B", "none", "--I", "none,wglob,gxdec,gxflux@2",
         "--run", "dblr_test", "--workers", a.workers, extra_env=E)
    step("main_blur_report", EVAL / "report.py", "--run", "dblr_test", "--split", "test", extra_env=E)
    step("main_canon_eval", EVAL / "analysis" / "canon_eval.py", extra_env=E)
    for run, cfgs in (("test", ",".join(b + "+none" for b in B.split(","))),
                      ("dblr_test", "none+none,none+wglob,none+gxdec,none+gxflux@2")):
        step(f"main_tutorial_{run}", EVAL / "analysis" / "tutorial_threshold.py", "--run", run, "--split", "test",
             "--cfgs", cfgs, "--out", om / "runs" / run / "tutorial_threshold.csv", extra_env=E)


def cmd_background(a):
    """Table 4, columns A (135 simulated skies) and B (gradients injected into 20 of our phone frames), and the
    sky-variation check R; experiment C compares the phone with the Canon (supplementary). Needs the BGE model."""
    if not BGE_MODEL.exists():
        sys.exit("GraXpert BGE model missing: run `uv run reproduce.py model` first.")
    E = {"SKYBG_OUT": OUT / "background", "SKYBG_GX_MODEL": BGE_MODEL}
    step("background_A", BG / "run_A.py", extra_env=E)
    need_data(BG_FRAMES)
    for x in ("B", "C", "R"):
        step(f"background_{x}", BG / f"run_{x}.py", extra_env=E)
    step("background_report", BG / "report.py", extra_env=E)


# ----------------------------------------------------------------------------- comparison with the reference
def compare_smoke(fid):
    """Same frame, same configurations: compare the new per-frame measurements with the reference run."""
    import pandas as pd
    ref = REPO / "results" / "chain" / "reference_frame" / fid / "measurements.csv"
    new = OUT / "runs" / "chain_smoke" / "frames" / fid / "measurements.csv"
    if not ref.exists() or not new.exists():
        return
    r, n = pd.read_csv(ref).set_index("cfg"), pd.read_csv(new).set_index("cfg")
    cols = ["fwhm_auto", "sigma_n", "star_fwhm_major", "star_fwhm_minor", "star_flux_ratio", "bg_flat"]
    print(f"\nSmoke test: per-frame measurements of {fid}, this run vs our run (relative difference)")
    print(f"{'config':22s}" + "".join(f"{c:>22s}" for c in cols))
    worst = 0.0
    for c in r.index.intersection(n.index):
        cells = []
        for k in cols:
            a, b = float(r.loc[c, k]), float(n.loc[c, k])
            rel = abs(b - a) / max(abs(a), 1e-12)
            worst = max(worst, rel)
            cells.append(f"{b:.4g} ({rel:.0e})")
        print(f"{c:22s}" + "".join(f"{x:>22s}" for x in cells))
    print(f"largest relative difference: {worst:.1e} -> "
          f"{'matches our run' if worst < 1e-3 else 'differs from our run: check that uv.lock was used (uv sync)'}")
    print("(Table numbers need all 12 test frames: the equal-false-alarm threshold pools the frames of a run.)")


def cmd_compare(_a=None):
    step("compare", REPO / "tools" / "compare_results.py", "--out", OUT)


def cmd_all(a):
    cmd_check()
    cmd_model(a)
    cmd_canon()
    cmd_chain(a)
    cmd_noise(a)
    cmd_blur_symmetric(a)
    cmd_main(a)
    cmd_background(a)
    cmd_compare()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, hlp in (("check", cmd_check, "check dataset, model and runtime"),
                          ("model", cmd_model, "get the GraXpert deconvolution model"),
                          ("canon", cmd_canon, "Canon truth catalogue for E2"),
                          ("smoke", cmd_smoke, "one frame through the chain, compared with the reference run"),
                          ("chain", cmd_chain, "Table 6: restoration chains"),
                          ("noise", cmd_noise, "Table 3: noise rows"),
                          ("blur-symmetric", cmd_blur_symmetric, "deconvolution under the symmetric false-alarm rule"),
                          ("main", cmd_main, "Table 3: background and blur rows"),
                          ("background", cmd_background, "Table 4: background accuracy with known truth"),
                          ("compare", cmd_compare, "compare out/ with results/"),
                          ("all", cmd_all, "every experiment, then compare")):
        p = sub.add_parser(name, help=hlp)
        p.set_defaults(fn=fn)
        if name in ("chain", "noise", "blur-symmetric", "main", "all"):
            p.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2)),
                           help="parallel frames (each needs about 3 GB of RAM)")
        if name in ("noise", "all"):
            p.add_argument("--with-cnn", action="store_true", help="also run the residual CNN (needs PyTorch + checkpoints)")
        if name in ("model", "all"):
            p.add_argument("--which", default="all", choices=["deconv", "bge", "all"])
            p.add_argument("--src", default="", help="path to an existing model.onnx (with --which deconv or bge)")
        if name == "smoke":
            p.add_argument("--frame", default="IMG_4144")
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
