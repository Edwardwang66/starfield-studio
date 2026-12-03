"""Builds docs/index.html (the project page). Numbers are those of the paper's Table 3.

usage: python build_page.py
"""
from pathlib import Path

REPO = "https://github.com/Edwardwang66/starfield-studio"

# artifact, method, kind, dm (mag), dstars, ds50 (px), flux of bright stars, guardrails
ROWS = [
    ("Background", "poly2", "conv", 0.07, 49, 0.00, "1.00", "pass"),
    ("Background", "GraXpert BGE", "ai", 0.08, 47, 0.00, "1.00", "pass"),
    ("Background", "P+R", "ours", 0.08, 52, 0.00, "1.00", "pass"),
    ("Noise", "Starlet, white-noise model", "conv", -0.05, -20, 0.00, "1.01", "faint-star flux"),
    ("Noise", "Residual CNN (3 seeds)", "ai", 0.03, 125, -0.86, "0.54", "flux"),
    ("Noise", "Starlet, per-scale noise", "ours", 0.13, 217, -0.11, "1.00", "faint-star flux"),
    ("Blur", "Wiener", "conv", -0.06, 6, -0.04, "1.02", "fragments"),
    ("Blur", "GraXpert deconvolution", "ai", 0.24, 110, 0.73, "0.34", "flux"),
    ("Blur", "gxflux", "ours", 0.19, 61, 0.64, "0.99", "pass"),
]
KIND = {"conv": "Conventional", "ai": "AI", "ours": "Ours"}

# ---------- data for the interactive charts (noise run, symmetric false-alarm rule)
import csv, json
RES = Path(__file__).resolve().parent.parent / "research" / "noise_denoise" / "team_eval" / "results"


def table(name):
    with open(RES / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def col(rows, cfg, key, xkey):
    r = sorted((x for x in rows if x["cfg"] == "none+" + cfg), key=lambda x: float(x[xkey]))
    return [float(x[key]) for x in r]


roc = table("roc_negsym.csv")
rec = table("t1_recovery_negsym.csv")
SEEDS = ("cnn_s0", "cnn_s1", "cnn_s2")
cnn_found = [col(roc, c, "found", "budget") for c in SEEDS]
cnn_rec = [col(rec, c, "recovery", "snr") for c in SEEDS]
DATA = {
    "total": 859,
    "budget": col(roc, "none", "budget", "budget"),
    "found": {
        "raw": col(roc, "none", "found", "budget"),
        "conv": col(roc, "starletw_k5", "found", "budget"),
        "cnn": [round(sum(v) / 3.0, 1) for v in zip(*cnn_found)],
        "cnn_lo": [min(v) for v in zip(*cnn_found)],
        "cnn_hi": [max(v) for v in zip(*cnn_found)],
        "ours": col(roc, "starlet_k4", "found", "budget"),
    },
    "dm": [round(v, 3) for v in col(roc, "starlet_k4", "dmag", "budget")],
    "dm_lo": [round(v, 3) for v in col(roc, "starlet_k4", "dmag_lo", "budget")],
    "dm_hi": [round(v, 3) for v in col(roc, "starlet_k4", "dmag_hi", "budget")],
    "snr": col(rec, "none", "snr", "snr"),
    "rec": {
        "raw": [round(100 * v, 1) for v in col(rec, "none", "recovery", "snr")],
        "conv": [round(100 * v, 1) for v in col(rec, "starletw_k5", "recovery", "snr")],
        "cnn": [round(100 * sum(v) / 3.0, 1) for v in zip(*cnn_rec)],
        "ours": [round(100 * v, 1) for v in col(rec, "starlet_k4", "recovery", "snr")],
    },
}


def bar(v, lo, hi, kind, text):
    zero = 100.0 * (0 - lo) / (hi - lo)
    w = 100.0 * abs(v) / (hi - lo)
    left = zero if v >= 0 else zero - w
    return ('<div class="cell"><span class="num">%s</span><span class="track"><i class="zero" style="left:%.1f%%"></i>'
            '<i class="fill %s" style="left:%.1f%%;width:%.1f%%"></i></span></div>' % (text, zero, kind, left, max(w, 0.6)))


def sgn(v, fmt):
    s = fmt % abs(v)
    if float(s) == 0:
        return s
    return ("+" if v > 0 else "&minus;") + s


body = []
last = None
for art, name, kind, dm, ds, s50, flux, guard in ROWS:
    first = art != last
    last = art
    g = '<span class="ok">pass</span>' if guard == "pass" else '<span class="bad">fails: %s</span>' % guard
    note = '<sup>&dagger;</sup>' if art == "Noise" and first else ""
    body.append(
        '<tr class="%s" data-pass="%s">%s<td class="m"><span class="tag %s">%s</span> %s</td><td>%s</td><td>%s</td><td>%s</td><td class="c">%s</td><td>%s</td></tr>'
        % ("first" if first else "", "1" if guard == "pass" else "0", ('<th rowspan="3" scope="rowgroup">%s%s</th>' % (art, note)) if first else "",
           kind, KIND[kind], name,
           bar(dm, -0.10, 0.30, kind, sgn(dm, "%.2f")), bar(ds, -30, 220, kind, sgn(ds, "%d")),
           bar(s50, -0.90, 0.80, kind, sgn(s50, "%.2f")), flux, g))
TABLE = "\n".join(body)

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Does Image Restoration Help Find Stars?</title>
<meta name="description" content="ECE 253 project: background removal, denoising and deblurring of smartphone night-sky frames, judged by a star detector at equal false alarms.">
<style>
:root{--raw:#9aa3ba;--bg:#0b1020;--panel:#141b30;--line:#27304d;--ink:#e9ecf5;--mute:#a4adc6;--conv:#7fa3d6;--ai:#e0a83a;--ours:#35c495;--bad:#ef7b6c;--ok:#35c495}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
a{color:#9cc4ff}
.wrap{max-width:1080px;margin:0 auto;padding:0 22px}
header{padding:56px 0 26px;text-align:center}
.kicker{color:var(--mute);letter-spacing:.08em;text-transform:uppercase;font-size:13px}
h1{font-size:clamp(30px,5vw,50px);line-height:1.12;margin:.3em 0 .25em}
.sub{font-size:20px;color:var(--mute);max-width:760px;margin:0 auto}
.team{margin:20px 0 6px;font-size:17px}
.team span{display:inline-block;white-space:nowrap;margin:0 10px}
.team small{color:var(--mute)}
.btns{margin-top:18px}
.btn{display:inline-block;margin:4px 6px;padding:9px 18px;border:1px solid var(--line);border-radius:999px;background:var(--panel);color:var(--ink);text-decoration:none;font-size:15px}
.btn:hover{border-color:#5a6aa0}
figure{margin:0}
figure img{display:block;width:100%;height:auto;border-radius:10px}
figure.plot img{background:#fff;padding:10px}
figcaption{color:var(--mute);font-size:15px;margin-top:8px}
section{padding:44px 0;border-top:1px solid var(--line)}
h2{font-size:28px;margin:0 0 6px}
h2 small{display:block;font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);font-weight:600;margin-bottom:4px}
.lead{color:var(--mute);margin:0 0 22px;max-width:820px}
.grid{display:grid;gap:16px}
.g3{grid-template-columns:repeat(3,1fr)}
.g2{grid-template-columns:repeat(2,1fr)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.card h3{margin:0 0 6px;font-size:18px}
.card p{margin:0;color:var(--mute);font-size:15.5px}
.card .big{font-size:30px;font-weight:700;color:var(--ink);line-height:1.2;margin:6px 0 2px}
.eq{font-family:Georgia,"Times New Roman",serif;font-size:26px;text-align:center;margin:8px 0 20px}
.eq b{font-weight:400;font-style:italic}
.eq .B{color:#9cc4ff}.eq .N{color:var(--ai)}.eq .h{color:var(--ours)}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
table{border-collapse:collapse;width:100%;min-width:860px;font-size:15px}
th,td{padding:9px 10px;text-align:left;vertical-align:middle}
thead th{font-size:13px;color:var(--mute);font-weight:600;border-bottom:1px solid var(--line);vertical-align:bottom}
thead th b{display:block;color:var(--ink);font-size:14.5px}
tbody tr.first>*{border-top:1px solid var(--line)}
tbody th{font-size:16px;vertical-align:top;padding-top:12px}
td.c{text-align:center;font-variant-numeric:tabular-nums}
td.m,td:last-child{white-space:nowrap}
.g-ns{grid-template-columns:37fr 63fr}
.raw td{color:var(--mute);font-size:14px}
.tag{display:inline-block;font-size:11.5px;font-weight:700;padding:1px 8px;border-radius:999px;margin-right:6px;color:#0b1020}
.tag.conv,.fill.conv{background:var(--conv)}.tag.ai,.fill.ai{background:var(--ai)}.tag.ours,.fill.ours{background:var(--ours)}
.cell{display:flex;align-items:center;gap:10px}
.num{width:42px;text-align:right;font-variant-numeric:tabular-nums}
.track{position:relative;flex:1;height:10px;min-width:64px;background:#0e1427;border-radius:3px}
.track i{position:absolute;top:0;height:100%;border-radius:2px}
.track .zero{width:1px;background:#6b769a;top:-3px;height:16px}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad)}
.foot{color:var(--mute);font-size:14px;margin-top:10px}
.art h2 .acts{font-size:15px;font-weight:400;color:var(--mute);margin-left:8px}
.stats{margin-bottom:18px}
ul.tight{margin:0;padding-left:20px;color:var(--mute);font-size:15.5px}
pre{background:#0e1427;border:1px solid var(--line);border-radius:10px;padding:14px 16px;overflow-x:auto;font-size:14px;line-height:1.5;color:#cfd6ea}
footer{padding:30px 0 50px;color:var(--mute);font-size:14px;border-top:1px solid var(--line)}
.cmp{position:relative;border-radius:10px;overflow:hidden;line-height:0;--p:50%;background:#000;touch-action:pan-y}
.cmp img{display:block;width:100%;height:100%;object-fit:cover;border-radius:0}
.cmp .top{position:absolute;inset:0;clip-path:inset(0 calc(100% - var(--p)) 0 0)}
.cmp .bar{position:absolute;top:0;bottom:0;left:var(--p);width:2px;margin-left:-1px;background:#fff;pointer-events:none}
.cmp .knob{position:absolute;top:50%;left:var(--p);width:40px;height:40px;margin:-20px 0 0 -20px;border-radius:50%;background:#fff;color:#0b1020;display:grid;place-items:center;font-style:normal;font-weight:700;font-size:20px;line-height:1;pointer-events:none;box-shadow:0 2px 10px rgba(0,0,0,.5)}
.cmp input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize}
.cmp .lab{position:absolute;bottom:10px;padding:3px 10px;background:rgba(0,0,0,.72);border-radius:6px;font-size:13px;line-height:1.5;pointer-events:none}
.cmp .lab.l{left:10px}.cmp .lab.r{right:10px}
.cmp:focus-within .knob{outline:3px solid #9cc4ff}
.explorer h3{font-size:20px}
.explorer>p{margin-bottom:14px}
.patch{display:grid;grid-template-columns:minmax(0,460px) 1fr;gap:22px;align-items:start}
.pick{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.pick>span{width:44px;color:var(--mute);font-size:14px}
.seg{display:flex;flex-wrap:wrap;gap:6px}
.seg button,.legend button{font:inherit;font-size:14px;padding:5px 12px;border-radius:999px;border:1px solid var(--line);background:#0e1427;color:var(--ink);cursor:pointer}
.seg button[aria-pressed=true]{background:var(--ink);color:#0b1020;border-color:var(--ink);font-weight:600}
.legend{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:6px}
.legend button i{display:inline-block;width:14px;height:4px;border-radius:2px;margin-right:7px;vertical-align:middle}
.legend button[aria-pressed=false]{opacity:.4}
.tiles{margin-top:14px;gap:10px}
.tile{background:#0e1427;border:1px solid var(--line);border-left:4px solid var(--c);border-radius:8px;padding:10px 12px}
.tile small{display:block;color:var(--mute);font-size:13px}
.tile b{display:block;font-size:26px;line-height:1.25;font-variant-numeric:tabular-nums}
.tile em{font-style:normal;color:var(--mute);font-size:13.5px}
.g4{grid-template-columns:repeat(4,1fr)}
.chart svg{display:block;width:100%;height:auto;touch-action:pan-y}
.chart .gr{stroke:#27304d;stroke-width:1}
.chart .tk{fill:#a4adc6;font-size:12px}
.chart .ax{fill:#a4adc6;font-size:13px}
.chart .cur{stroke:#e9ecf5;stroke-width:1;stroke-dasharray:3 3}
.chart .mk{stroke:#6b769a;stroke-width:1;stroke-dasharray:5 4}
.sliderrow{display:flex;align-items:center;gap:12px;color:var(--mute);font-size:14px;margin:6px 0 2px}
.sliderrow input{flex:1;accent-color:var(--ours);height:28px}
.say{color:var(--ink) !important;font-size:17px !important;margin:10px 0 0 !important}
.say b{color:var(--ours)}
.controls{margin:0 0 12px}
.check{font-size:15px;color:var(--ink);cursor:pointer}
.check input{width:17px;height:17px;vertical-align:-3px;margin-right:6px;accent-color:var(--ours)}
tr.dim td{opacity:.2}
tbody tr:hover td{background:#1a2340}
.hbars div{display:grid;grid-template-columns:190px 1fr 48px;align-items:center;gap:10px;margin:7px 0;font-size:15px;position:relative}
.hbars i{display:block;height:16px;border-radius:3px}
.hbars b{font-variant-numeric:tabular-nums}
@media(max-width:600px){.cmp .lab{font-size:11px;padding:2px 7px}.cmp .lab.r{bottom:auto;top:10px}.cmp .knob{width:32px;height:32px;margin:-16px 0 0 -16px;font-size:16px}header{padding-top:34px}}
@media(max-width:820px){.patch{grid-template-columns:1fr}.g4{grid-template-columns:repeat(2,1fr)}.hbars div{grid-template-columns:120px 1fr 44px}.g3,.g2,.g-ns{grid-template-columns:1fr}body{font-size:16px}}
</style>
</head>
<body>
<div class="wrap">

<header>
  <div class="kicker">UC San Diego &middot; ECE 253 Digital Image Processing &middot; Fall 2026 &middot; Team 32</div>
  <h1>Does Image Restoration Help Find Stars?</h1>
  <p class="sub">Evaluating background removal, denoising and deblurring of smartphone night-sky frames with a star detector instead of by how the image looks.</p>
  <p class="team"><span>Ke Liu <small>background</small></span> <span>Edward Wang <small>sensor noise</small></span> <span>Junchi Feng <small>optical blur</small></span></p>
  <div class="btns"><a class="btn" href="__REPO__">Code on GitHub</a><a class="btn" href="#results">Results</a><a class="btn" href="#takeaways">Takeaways</a></div>
</header>

<figure>
  <div class="cmp" style="aspect-ratio:2/1">
    <img src="assets/pair_canon.jpg" alt="Canon frame of the star field: hundreds of sharp stars on a dark sky.">
    <div class="top"><img src="assets/pair_phone.jpg" alt="Phone frame of the same field at the same moment: bright, washed out, few stars visible."></div>
    <span class="lab l">iPhone 18 Pro Max &middot; ProRAW, 1 s, ISO 16000</span><span class="lab r">Canon EOS R5 II &middot; reference</span>
    <i class="bar"></i><i class="knob">&harr;</i>
    <input type="range" min="0" max="100" value="50" aria-label="Drag to compare the phone frame with the Canon frame">
  </div>
  <figcaption><b>Drag the handle.</b> One of our pairs, as each camera's own JPEG: the same field at the same moment, on the same pixel grid. The phone frame is dominated by sky background and noise; the Canon frame tells us which faint stars are real.</figcaption>
</figure>

<section>
  <h2><small>The question</small>Three artifacts, one detector</h2>
  <p class="lead">A phone frame of the night sky is starlight that has been blurred, lifted by a sky background and buried in noise. Each of us studies one term.</p>
  <p class="eq"><b>Y</b> = <b class="h">h</b> &lowast; <b>S</b> + <b class="B">B</b> + <b class="N">N</b></p>
  <div class="grid g3">
    <div class="card"><h3 style="color:#9cc4ff">B &middot; Sky background</h3><p>Changes by tens of percent across the frame and inflates any threshold taken from global image statistics.</p></div>
    <div class="card"><h3 style="color:var(--ai)">N &middot; Sensor noise</h3><p>At ISO 16000 the noise is correlated: its blotches are as wide as a star and look like faint stars.</p></div>
    <div class="card"><h3 style="color:var(--ours)">h &middot; Optical blur</h3><p>The lens spreads each star over 5.8&nbsp;px, 2.3 times the Canon reference, and merges close pairs.</p></div>
  </div>
  <p class="lead" style="margin-top:22px">For each artifact we compare a <span class="tag conv">Conventional</span> method, an <span class="tag ai">AI</span> method and one we modified for our data, <span class="tag ours">Ours</span>. All nine go through the same fixed detector, DAOStarFinder.</p>
</section>

<section>
  <h2><small>The protocol</small>How a method is scored</h2>
  <p class="lead">A lower threshold always &ldquo;finds more stars&rdquo;. So every method gets its own threshold, set so that it makes the same number of false detections: 1 per megapixel on the inverted frame, where every detection is false by construction.</p>
  <div class="grid g3">
    <div class="card"><h3>E1 &middot; Injected faint stars</h3><div class="big">&Delta;m</div><p>120 stars of known SNR (2 to 15) are added to each frame before any processing. How much fainter can the detector go, in magnitudes?</p></div>
    <div class="card"><h3>E2 &middot; Real faint stars</h3><div class="big">+ stars</div><p>Stars confirmed by the Canon at phone SNR 2&ndash;10. How many more of them are found than on the raw frame?</p></div>
    <div class="card"><h3>E3 &middot; Injected double stars</h3><div class="big">&Delta;s<sub>50</sub></div><p>80 pairs at separations of 3&ndash;12&nbsp;px. How much closer can two stars be and still be told apart?</p></div>
  </div>
  <div class="grid g2" style="margin-top:16px">
    <div class="card"><h3>Six fidelity guardrails</h3><ul class="tight"><li>bright-star flux stays within 0.95&ndash;1.05</li><li>flux of injected stars changes by at most 5%</li><li>centroid error grows by at most 0.5&nbsp;px</li><li>no dark ring deeper than &minus;5%</li><li>false splits rise by at most 2 points</li><li>extra detections around bright stars stay below 1.5&times; raw</li></ul></div>
    <div class="card"><h3>Data</h3><ul class="tight"><li>iPhone 18 Pro Max, ProRAW, 1&nbsp;s, ISO 16000</li><li>Canon EOS R5 II, 2.5&nbsp;s, ISO 100, triggered at the same time</li><li>one night, one field: Anza-Borrego, 16 November 2026</li><li>10 development, 7 validation and 12 test frames; the test frames are never used for tuning</li><li>background models also checked on 50 public images from four other phones</li></ul></div>
  </div>
</section>

<section id="results">
  <h2><small>Results &middot; 12 test frames</small>Each method alone, against the raw frame</h2>
  <p class="lead">Bars to the right of the tick are gains over raw. A method only counts if it also passes the guardrails.</p>
  <p class="controls"><label class="check"><input type="checkbox" id="onlypass"> Highlight the methods that pass all six guardrails</label></p>
  <div class="tablewrap">
  <table id="restable">
    <thead><tr><th>Artifact</th><th>Method</th><th><b>E1 &middot; depth gain</b>mag, injected faint stars</th><th><b>E2 &middot; real stars</b>found, relative to raw</th><th><b>E3 &middot; pair separation</b>px closer, injected pairs</th><th style="text-align:center"><b>Flux</b>bright stars</th><th><b>Guardrails</b></th></tr></thead>
    <tbody>
    <tr class="raw"><th></th><td class="m">Raw frame</td><td>50% found at SNR 3.88</td><td>148 of 887 found</td><td>s<sub>50</sub> = 4.98 px</td><td class="c">1.00</td><td></td></tr>
__TABLE__
    </tbody>
  </table>
  </div>
  <p class="foot"><sup>&dagger;</sup> The noise rows come from a separate run of the same evaluation code, with false alarms counted on the restored inverted frame D(&minus;Y), and are relative to the raw of that run (50% at SNR 3.82, 163 of 859 Canon stars, s<sub>50</sub> = 4.98 px). E2 uses the 8 test frames with Canon truth. CNN: mean of 3 seeds.</p>
</section>

<section class="art">
  <h2><small>Artifact 1 &middot; Ke Liu</small>Background <span class="acts">acts on the threshold</span></h2>
  <p class="lead">The detector's kernel sums to zero, so a smooth background barely changes star scores. It hurts through the threshold: the gradient inflates the global standard deviation 3.4&times; and residual domes give false peaks.</p>
  <div class="grid g3 stats">
    <div class="card"><div class="big">+0.08 mag</div><p>P+R, a quadratic plus a thin plate spline, at equal false alarms. poly2 and GraXpert BGE are within 0.01&nbsp;mag.</p></div>
    <div class="card"><div class="big">+52 stars</div><p>more real faint stars than raw (200 against 148). All three methods help on 11&ndash;12 of 12 frames.</p></div>
    <div class="card"><div class="big">+0.28 mag</div><p>with the common tutorial threshold from global image statistics: the size of the gain is set by the threshold rule.</p></div>
  </div>
</section>

<section class="art">
  <h2><small>Artifact 2 &middot; Edward Wang</small>Noise <span class="acts">acts on the false peaks</span></h2>
  <p class="lead">The noise blotches are as wide as a star, so the detector's matched filter cannot average them out, and they set the threshold. A denoiser helps only if its noise model is right at the scale of a star.</p>
  <div class="grid g3 stats">
    <div class="card"><div class="big">6&ndash;13&times;</div><p>more noise at star scales (2&ndash;8&nbsp;px) than the textbook white-noise model predicts. Our starlet measures the noise on each scale instead.</p></div>
    <div class="card"><div class="big">+217 stars</div><p>real faint stars found, 380 against 163 (+133%), on 8 of 8 frames, and 0.13&nbsp;mag deeper on injected stars.</p></div>
    <div class="card"><div class="big">37% flux</div><p>is all a faint star (SNR 4.5) keeps after hard thresholding. It finds faint stars but cannot measure them.</p></div>
  </div>
  <div class="grid" style="gap:22px">
    <div class="card explorer">
      <h3>Look at one patch of sky after each denoiser</h3>
      <p>Circles are real faint stars confirmed by the Canon: <b class="ok">green = found</b>, <b class="bad">red = missed</b>. Every method runs at its own threshold with the same false-alarm rate. Pick two methods and drag.</p>
      <div class="patch">
        <div class="cmp" style="aspect-ratio:1/1">
          <img id="pr" src="assets/patch_ours.png" alt="">
          <div class="top"><img id="pl" src="assets/patch_raw.png" alt=""></div>
          <span class="lab l" id="pll"></span><span class="lab r" id="prl"></span>
          <i class="bar"></i><i class="knob">&harr;</i>
          <input type="range" min="0" max="100" value="50" aria-label="Drag to compare the two selected methods">
        </div>
        <div>
          <div class="pick"><span>Left</span><div class="seg" data-side="l"></div></div>
          <div class="pick"><span>Right</span><div class="seg" data-side="r"></div></div>
          <div class="grid g2 tiles" id="ptiles"></div>
        </div>
      </div>
    </div>
    <div class="grid g2 g-ns">
      <figure class="plot"><img src="assets/noise_by_scale.png" alt="Noise per starlet scale relative to a white-noise model: 6 to 13 times higher at scales of 2 to 8 pixels."><figcaption>Why the textbook model fails: the noise is not white.</figcaption></figure>
      <figure class="plot"><img src="assets/noise_e2_flux.png" alt="Left: share of real stars found by phone SNR for each denoiser. Right: flux kept by injected stars against SNR."><figcaption>Real stars found by brightness, and the flux each denoiser leaves in a star.</figcaption></figure>
    </div>
    <div class="card explorer">
      <h3>Change the false-alarm budget</h3>
      <p>The paper allows 1 false detection per megapixel. Is the result an accident of that choice? Drag the slider, or move over the chart.</p>
      <div class="legend" id="blegend"></div>
      <div class="chart" id="bchart"></div>
      <div class="sliderrow"><span>stricter</span><input type="range" id="bslider" min="0" max="28" value="11" aria-label="False alarms allowed per megapixel"><span>looser</span></div>
      <p class="say" id="bsay"></p>
      <div class="grid g4 tiles" id="btiles"></div>
    </div>
    <div class="card explorer">
      <h3>How faint can each method go?</h3>
      <p>Share of injected stars found at each brightness, at 1 false alarm per megapixel. Move over the chart; click a method to hide it.</p>
      <div class="legend" id="rlegend"></div>
      <div class="chart" id="rchart"></div>
      <div class="grid g4 tiles" id="rtiles"></div>
    </div>
    <div class="card explorer">
      <h3>A check that uses no inverted frame</h3>
      <p>Of each method's 50 strongest detections per megapixel, how many have Canon light at the same spot? 5% would by chance.</p>
      <div class="hbars">
        <div><span>Raw</span><i style="width:54%;background:var(--raw)"></i><b>54%</b></div>
        <div><span>Starlet, white noise</span><i style="width:54%;background:var(--conv)"></i><b>54%</b></div>
        <div><span>CNN</span><i style="width:70%;background:var(--ai)"></i><b>70%</b></div>
        <div><span>Starlet, per scale (ours)</span><i style="width:74%;background:var(--ours)"></i><b>74%</b></div>
      </div>
    </div>
  </div>
  <div class="card" style="margin-top:22px"><h3>The false-alarm test must be symmetric</h3><p>Counting false peaks on the inverted output, &minus;D(Y), assumes the method treats positive and negative noise alike. A learned denoiser does not: under that rule our CNN runs at 8&ndash;28 false peaks per megapixel instead of 1 and appears to gain +0.30 to +0.45&nbsp;mag. Restoring the inverted frame, D(&minus;Y), gives it +0.03&nbsp;mag.</p></div>
</section>

<section class="art">
  <h2><small>Artifact 3 &middot; Junchi Feng</small>Blur <span class="acts">acts on the stars themselves</span></h2>
  <p class="lead">Blur lowers the score of faint stars and merges close pairs. Sharpening helps only when it neither adds fragments nor loses flux.</p>
  <div class="grid g3 stats">
    <div class="card"><div class="big">Wiener: no gain</div><p>Sharper stars (4.64&nbsp;px) but no extra depth, and 1.58&times; the fragments around bright stars.</p></div>
    <div class="card"><div class="big">34% flux</div><p>is what GraXpert deconvolution leaves in bright stars. It goes deepest but fails the flux guardrail.</p></div>
    <div class="card"><div class="big">gxflux</div><p>puts the removed flux back: +0.19&nbsp;mag, +61 real stars, pairs 0.64&nbsp;px closer, 99% of the flux. The one deblurring method that passes.</p></div>
  </div>
</section>

<section id="takeaways">
  <h2><small>Takeaways</small>The answer depends on the artifact</h2>
  <div class="grid g2">
    <div class="card"><h3>Background: yes, a little</h3><p>It helps on almost every frame, by 0.07&ndash;0.08&nbsp;mag. How much depends mostly on how the detector sets its threshold.</p></div>
    <div class="card"><h3>Noise: yes for finding, not for measuring</h3><p>With the noise measured per scale, a starlet more than doubles the real faint stars found, at the price of their flux.</p></div>
    <div class="card"><h3>Blur: only with the flux restored</h3><p>The learned deconvolution separates closer pairs and goes deeper, but it must give back the flux it removes.</p></div>
    <div class="card"><h3>Image quality is not detection</h3><p>A background model with 3&ndash;5&times; less error buys no extra depth, sharper Wiener stars find no extra stars, and the same wavelet with the wrong noise model gains nothing. This is why we measure through the detector.</p></div>
  </div>
</section>

<section>
  <h2><small>Code</small>What is in the repository</h2>
  <pre>research/
  downstream_eval/     evaluation protocol: injection, DAOStarFinder, equal false alarms,
                       E1-E3, guardrails; background and blur modules      (Ke Liu)
  noise_denoise/
    denoisers/         starlet denoisers, Canon-target CNN, training       (Edward Wang)
    team_eval/         noise module in the shared evaluation code, results
  noise_low_light/     self-supervised low-light CNN pipeline              (Junchi Feng)
docs/                  this page</pre>
  <p class="foot">The RAW frames are not in the repository. Each folder has its own README with the commands that produce its tables.</p>
</section>

<footer>ECE 253 Team 32, UC San Diego, Fall 2026. Ke Liu, Junchi Feng, Edward Wang.</footer>
</div>
<script>
(function(){
var D=__DATA__;
function $(q,r){return (r||document).querySelector(q)}
function $$(q,r){return Array.prototype.slice.call((r||document).querySelectorAll(q))}
var C={raw:'#9aa3ba',conv:'#7fa3d6',cnn:'#e0a83a',ours:'#35c495'};
var N={raw:'Raw',conv:'Starlet, white noise',cnn:'CNN (3 seeds)',ours:'Starlet, per scale (ours)'};
var K=['raw','conv','cnn','ours'];

/* drag-to-compare */
$$('.cmp').forEach(function(c){var i=$('input',c);function u(){c.style.setProperty('--p',i.value+'%')}i.addEventListener('input',u);u()});

/* guardrail filter */
var cb=$('#onlypass');
if(cb)cb.addEventListener('change',function(){$$('#restable tr[data-pass="0"]').forEach(function(r){r.classList.toggle('dim',cb.checked)});
  $$('#restable tbody th[rowspan]').forEach(function(th){var tr=th.parentNode,n=0,x=tr;for(var k=0;k<3&&x;k++){if(!x.classList.contains('dim'))n++;x=x.nextElementSibling}
    th.setAttribute('rowspan',3)});
});

/* one patch, five views */
var P={raw:['Raw',1],conv:['Starlet, white noise',1],cnn:['CNN',4],ours:['Ours',7],canon:['Canon (truth)',null]};
var PC={raw:C.raw,conv:C.conv,cnn:C.cnn,ours:C.ours,canon:'#f2b84b'};
var sel={l:'raw',r:'ours'};
function tile(c,small,big,em){return '<div class="tile" style="--c:'+c+'"><small>'+small+'</small><b>'+big+'</b><em>'+em+'</em></div>'}
function patch(){
  $('#pl').src='assets/patch_'+sel.l+'.png';$('#pr').src='assets/patch_'+sel.r+'.png';
  $('#pll').textContent=P[sel.l][0];$('#prl').textContent=P[sel.r][0];
  $('#pl').alt='The patch as seen by: '+P[sel.l][0];$('#pr').alt='The patch as seen by: '+P[sel.r][0];
  $$('.seg').forEach(function(g){var side=g.getAttribute('data-side');$$('button',g).forEach(function(b){b.setAttribute('aria-pressed',b.value===sel[side]?'true':'false')})});
  $('#ptiles').innerHTML=['l','r'].map(function(sd){var k=sel[sd],p=P[k];
    return p[1]===null?tile(PC[k],p[0],'15','real faint stars in this patch, confirmed by the Canon'):tile(PC[k],p[0],p[1]+' of 15','real faint stars found')}).join('');
}
$$('.seg').forEach(function(g){var side=g.getAttribute('data-side');
  g.innerHTML=Object.keys(P).map(function(k){return '<button type="button" value="'+k+'">'+P[k][0]+'</button>'}).join('');
  $$('button',g).forEach(function(b){b.addEventListener('click',function(){sel[side]=b.value;patch()})});
});
patch();

/* line chart with a cursor */
function chart(el,o){
  var W=760,H=340,m={l:58,r:18,t:16,b:46},n=o.x.length;
  var xs=o.x.map(function(v){return o.xlog?Math.log(v)/Math.LN10:v}),x0=xs[0],x1=xs[n-1];
  function X(v){return m.l+(v-x0)/(x1-x0)*(W-m.l-m.r)}
  function Y(v){return H-m.b-(v-o.ymin)/(o.ymax-o.ymin)*(H-m.t-m.b)}
  function f(v){return v.toFixed(1)}
  var s='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+o.label+'">';
  o.yticks.forEach(function(t){s+='<line class="gr" x1="'+m.l+'" x2="'+(W-m.r)+'" y1="'+f(Y(t))+'" y2="'+f(Y(t))+'"/><text class="tk" x="'+(m.l-8)+'" y="'+f(Y(t)+4)+'" text-anchor="end">'+t+(o.ysuf||'')+'</text>'});
  o.xticks.forEach(function(t){var xv=X(o.xlog?Math.log(t)/Math.LN10:t);s+='<text class="tk" x="'+f(xv)+'" y="'+(H-m.b+18)+'" text-anchor="middle">'+t+'</text>'});
  s+='<text class="ax" x="'+((m.l+W-m.r)/2)+'" y="'+(H-6)+'" text-anchor="middle">'+o.xlabel+'</text>';
  s+='<text class="ax" transform="translate(15,'+((m.t+H-m.b)/2)+') rotate(-90)" text-anchor="middle">'+o.ylabel+'</text>';
  if(o.mark!=null){var mx=X(xs[o.mark]);s+='<line class="mk" x1="'+f(mx)+'" x2="'+f(mx)+'" y1="'+m.t+'" y2="'+(H-m.b)+'"/><text class="tk" x="'+f(mx+6)+'" y="'+(m.t+10)+'">'+o.marklabel+'</text>'}
  o.series.forEach(function(se){
    s+='<g data-k="'+se.k+'">';
    if(se.lo){var a=se.hi.map(function(v,i){return f(X(xs[i]))+','+f(Y(v))}),b=se.lo.map(function(v,i){return f(X(xs[i]))+','+f(Y(v))}).reverse();
      s+='<polygon points="'+a.concat(b).join(' ')+'" fill="'+se.c+'" opacity=".22"/>'}
    s+='<polyline fill="none" stroke="'+se.c+'" stroke-width="'+(se.k==='ours'?3.2:2.2)+'" stroke-linejoin="round" points="'+se.y.map(function(v,i){return f(X(xs[i]))+','+f(Y(v))}).join(' ')+'"/>';
    s+='<circle r="5" fill="'+se.c+'" stroke="#0b1020" stroke-width="2"/></g>'});
  s+='<line class="cur" y1="'+m.t+'" y2="'+(H-m.b)+'"/></svg>';
  el.innerHTML=s;
  var svg=$('svg',el),cur=$('.cur',svg);
  function set(i){var x=f(X(xs[i]));cur.setAttribute('x1',x);cur.setAttribute('x2',x);
    o.series.forEach(function(se){var c=$('g[data-k="'+se.k+'"] circle',svg);c.setAttribute('cx',x);c.setAttribute('cy',f(Y(se.y[i])))})}
  function near(e){var r=svg.getBoundingClientRect(),px=(e.clientX-r.left)/r.width*W,b=0,d=1e9;
    xs.forEach(function(v,i){var dd=Math.abs(X(v)-px);if(dd<d){d=dd;b=i}});return b}
  svg.addEventListener('pointermove',function(e){o.on(near(e))});
  svg.addEventListener('pointerdown',function(e){o.on(near(e))});
  return {set:set,show:function(k,on){$('g[data-k="'+k+'"]',svg).style.display=on?'':'none'}};
}
function legend(el,ch,after){
  var vis={};K.forEach(function(k){vis[k]=true});
  el.innerHTML=K.map(function(k){return '<button type="button" value="'+k+'" aria-pressed="true"><i style="background:'+C[k]+'"></i>'+N[k]+'</button>'}).join('');
  $$('button',el).forEach(function(b){b.addEventListener('click',function(){var k=b.value;vis[k]=!vis[k];b.setAttribute('aria-pressed',vis[k]?'true':'false');ch.show(k,vis[k]);after()})});
  return vis;
}

/* false-alarm budget */
var bi=11,bs=$('#bslider'),bvis;
var bch=chart($('#bchart'),{x:D.budget,xlog:true,ymin:0,ymax:600,yticks:[0,100,200,300,400,500,600],xticks:[0.1,0.3,1,3,10,30],
  xlabel:'false alarms allowed per megapixel',ylabel:'real faint stars found (of '+D.total+')',label:'Real faint stars found against the false-alarm budget, for raw, the conventional starlet, the CNN and our starlet',
  mark:11,marklabel:'budget in the paper',
  series:[{k:'raw',c:C.raw,y:D.found.raw},{k:'conv',c:C.conv,y:D.found.conv},{k:'cnn',c:C.cnn,y:D.found.cnn,lo:D.found.cnn_lo,hi:D.found.cnn_hi},{k:'ours',c:C.ours,y:D.found.ours}],
  on:function(i){bi=i;bs.value=i;bud()}});
function sg(v){return (v>=0?'+':'&minus;')+Math.abs(v).toFixed(2)}
function bud(){
  bch.set(bi);var b=D.budget[bi],raw=D.found.raw[bi],o=D.found.ours[bi];
  $('#bsay').innerHTML='At <b>'+(b<1?b.toFixed(2):b.toFixed(1))+'</b> false alarm'+(b===1?'':'s')+' per megapixel'+(bi===11?' (the paper&rsquo;s budget)':'')+', our starlet finds <b>'+Math.round(o)+'</b> real faint stars, <b>'+(o/raw).toFixed(1)+'&times;</b> the raw frame&rsquo;s '+Math.round(raw)+', and goes <b>'+sg(D.dm[bi])+' mag</b> ['+sg(D.dm_lo[bi])+', '+sg(D.dm_hi[bi])+'] on injected stars.';
  $('#btiles').innerHTML=K.filter(function(k){return bvis[k]}).map(function(k){var v=D.found[k][bi];
    return tile(C[k],N[k],Math.round(v),k==='raw'?'stars found':(v/raw).toFixed(1)+'&times; raw'+(k==='cnn'?', seeds '+D.found.cnn_lo[bi]+'&ndash;'+D.found.cnn_hi[bi]:''))}).join('');
}
bvis=legend($('#blegend'),bch,function(){bud()});
bs.addEventListener('input',function(){bi=+bs.value;bud()});bud();

/* recovery of injected stars by brightness */
var ri=2,rvis;
var rch=chart($('#rchart'),{x:D.snr,xlog:true,ymin:0,ymax:100,yticks:[0,25,50,75,100],ysuf:'%',xticks:D.snr,
  xlabel:'brightness of the injected star (SNR on the raw frame)',ylabel:'injected stars found',label:'Share of injected stars found against their SNR, for raw, the conventional starlet, the CNN and our starlet',
  series:K.map(function(k){return {k:k,c:C[k],y:D.rec[k]}}),on:function(i){ri=i;recov()}});
function recov(){rch.set(ri);
  $('#rtiles').innerHTML=K.filter(function(k){return rvis[k]}).map(function(k){return tile(C[k],N[k],Math.round(D.rec[k][ri])+'%','of stars at SNR '+D.snr[ri])}).join('')}
rvis=legend($('#rlegend'),rch,function(){recov()});recov();
})();
</script>
</body>
</html>
"""

out = HTML.replace("__DATA__", json.dumps(DATA, separators=(",", ":"))).replace("__TABLE__", TABLE).replace("__REPO__", REPO)
Path(__file__).with_name("index.html").write_text(out, encoding="utf-8", newline="\n")
print("index.html", len(out), "chars")
