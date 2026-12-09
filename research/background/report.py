"""Collect the *_summary.json files of experiments A, B, C and R into REPORT.md."""
import json
from skybg.config import OUT

NAMES = {"none": "no correction", "poly2": "poly2 (conv.)", "poly2_tps": "P+R: poly2 + thin plate spline (ours)",
         "graxpert": "GraXpert BGE (AI)",
         "v:poly2_tps_deepmask": "variant: P+R with the deep star mask", "v:graxpert_area": "variant: GraXpert, area shrink",
         "v:graxpert_maskmed": "variant: GraXpert, star-masked block-median shrink",
         "v:graxpert_maskmed+poly2": "variant: GraXpert (block median) + poly2"}
ORDER = list(NAMES)


def load(name):
    p = OUT / f"{name}_summary.json"
    return json.load(open(p)) if p.exists() else None


def fmt(x, d=2):
    return "—" if x is None or x != x else f"{x:.{d}f}"


def table(header, rows):
    s = "| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n"
    for r in rows:
        s += "| " + " | ".join(r) + " |\n"
    return s


md = ["# Background experiments (generated)\n", "All numbers are medians. Each percentage is defined in its section.\n"]

gx = OUT / "check_gx.json"
if gx.exists():
    g = json.load(open(gx))
    md.append(f"**GraXpert check**: largest difference between our re-implementation and the official GraXpert 3.2.0a3, "
              f"as a fraction of the sky level: RGB {g['rgb']['max_rel_to_sky']:.1e}, single channel {g['mono']['max_rel_to_sky']:.1e}.\n")

A = load("A")
if A:
    m = A["median"]
    rows = []
    for k in ORDER:
        if k in m["bg_err_rel"]:
            rows.append([NAMES[k], fmt(m["bg_err_rel"][k]), fmt(m["bg_err_sky"][k]), fmt(m["dflux_loc"][k], 3),
                         fmt(m["dflux_raw"][k])])
    md.append(f"## A: simulated star fields ({A['n_cases']} cases)\n")
    md.append("Background error = std(B_est - B_true), divided by the injected variation (std) or by the sky level. "
              "Flux change = |F_est - F_ref| / F_ref, with F_ref measured on I - B_true; "
              "'annulus' subtracts a local annulus, 'aperture' is the plain aperture sum (Table 4 uses this one).\n")
    md.append(table(["Method", "Background error % (of variation)", "Background error % (of sky)", "Flux change % (annulus)",
                     "Flux change % (aperture)"], rows))
    fam = A["by_family_bg_err_rel"]; fams = list(fam.keys())
    rows = [[NAMES[k]] + [fmt(fam[f].get(k)) for f in fams] for k in ORDER if k in fam[fams[0]]]
    md.append("\nBackground error by family (% of variation):\n\n" + table(["Method"] + fams, rows))

B = load("B")
if B:
    m = B["median"]
    rows = [[NAMES[k], fmt(m["err"][k]), fmt(m["err_sky"][k])] for k in ORDER if k in m["err"]]
    md.append(f"\n## B: gradients injected into our phone frames ({B['n_frames']} frames, {B['n_cases']} cases per method)\n")
    md.append("Error = std((B_after - B_before) - G), divided by std(G) or by the sky level.\n")
    md.append(table(["Method", "Error % (of gradient)", "Error % (of sky)"], rows))
    fam = B["by_family_err"]; fams = list(fam.keys())
    rows = [[NAMES[k]] + [fmt(fam[f].get(k)) for f in fams] for k in ORDER if k in fam[fams[0]]]
    md.append("\nError by gradient family (% of gradient):\n\n" + table(["Method"] + fams, rows))

R = load("R")
if R:
    m = R["median"]
    rows = [[NAMES[k], fmt(m["train_amp"][k]), fmt(m["offset_amp"][k]), fmt(m["grid24_amp"][k]),
             fmt(m["train_rms"][k]), fmt(m["offset_rms"][k]), fmt(m["loo_rms"].get(k))] for k in ORDER if k in m["train_amp"]]
    md.append(f"\n## R: sky variation left on the real frames ({R['n_frames']} frames)\n")
    md.append("Amplitude = (max - min) of the cell levels / sky level; RMS = std of the cell levels / sky level. "
              "'fit cells': the 144 cells used for fitting; 'offset cells': 11 x 11 cells shifted by half a cell, never "
              "used for fitting; 'leave one out': error of predicting each cell with that cell removed.\n")
    md.append(table(["Method", "Amplitude, fit cells", "Amplitude, offset cells", "Amplitude, 24x24", "RMS, fit cells",
                     "RMS, offset cells", "RMS, leave one out"], rows))
    md.append("\n![Corrected frame for each method](fig2_repro.png)\n")

C = load("C")
if C:
    m = C["median"]
    rows = [[NAMES[k], fmt(m["C0_agree_std"][k]), fmt(m["C0_r"][k]), fmt(m["C0_phone_flat"][k]), fmt(m["C0_canon_flat"][k]),
             fmt(m["C1_noflat_resid"][k]), fmt(m["C1_noflat_r"][k]), fmt(m["C1_flat_resid"][k]), fmt(m["C1_flat_r"][k])]
            for k in ORDER if k in m["C0_agree_std"]]
    import pandas as pd
    cp = pd.read_csv(OUT / "C_pairs.csv")
    n_eff = int(cp[cp.n_cells > 0].pair.nunique())
    md.append(f"\n## C: phone against Canon ({n_eff} pairs with usable cells; 12x12 cells inside the fully valid rectangle)\n")
    md.append("C0: corrected phone cell levels and Canon target cell levels, each divided by its median; std (%) of the "
              "difference and correlation r. C1 (variant): both cameras flat-fielded with self-calibrated flats, Canon from "
              "target_noisy cell means; the phone background estimate is compared with the Canon sky by a gain + offset "
              "fit, residual in % of the Canon sky. In C1 the 'no correction' row compares the raw phone data.\n")
    md.append(table(["Method", "C0 difference std %", "C0 r", "C0 phone flatness %", "C0 Canon flatness %",
                     "C1 no flat, residual %", "C1 no flat, r", "C1 flat, residual %", "C1 flat, r"], rows))
fl = OUT / "flats.json"
if fl.exists():
    f = json.load(open(fl))
    md.append(f"\nSelf-calibrated flats: phone from {f['n_phone']} frames, centre ({f['phone']['cx']:.0f}, {f['phone']['cy']:.0f}), "
              f"falloff {f['phone_profile_pct']}; Canon from {f['n_canon']} frames, centre fixed at the frame centre, falloff "
              f"{f['canon_profile_pct']} (r in units of each frame's half diagonal, % relative to the centre).\n")

(OUT / "REPORT.md").write_text("\n".join(md), encoding="utf-8")
print("written", OUT / "REPORT.md")
