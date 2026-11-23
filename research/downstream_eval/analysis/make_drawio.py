"""Write the paper's pipeline flowchart as an editable draw.io file (thumbnails embedded as PNG data).

Four coloured regions, left to right: input -> restoration modules -> detection -> downstream evaluation.
The injected copy (orange, E1 and E3) and the original frame (dark, E2) go through the same module; the modules
are evaluated one at a time, so they are drawn in parallel, with merged arrows in and out.
E:/253_project/final_report_icassp/figures/fig_pipeline.drawio
Open it in draw.io (desktop or app.diagrams.net) to edit; export to PDF for the paper:
  draw.io.exe -x -f pdf --crop -o fig_pipeline.pdf fig_pipeline.drawio
"""
import base64
import io
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image

FIG = Path(r"E:\253_project\final_report_icassp\figures")
OUT = FIG / "fig_pipeline.drawio"
FONT = "fontFamily=Helvetica;"


def img64(name, size):
    im = Image.open(FIG / name).convert("RGB")
    im.thumbnail((size, size))
    b = io.BytesIO()
    im.save(b, format="PNG", optimize=True)
    return base64.b64encode(b.getvalue()).decode()


cells = []
_id = [1]


def nid():
    _id[0] += 1
    return f"c{_id[0]}"


def q(html):
    return escape(html, {chr(34): "&quot;"})


def box(x, y, w, h, html, fill="#FFFFFF", stroke="#555555", extra="", size=22, sw=2):
    i = nid()
    style = (f"rounded=1;whiteSpace=wrap;html=1;arcSize=7;fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
             f"{FONT}fontSize={size};align=center;verticalAlign=middle;{extra}")
    cells.append(f'<mxCell id="{i}" value="{q(html)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def region(x, y, w, h, fill, stroke, title, subtitle=""):
    """Coloured background panel with its title at the top."""
    i = nid()
    style = (f"rounded=1;whiteSpace=wrap;html=1;arcSize=3;fillColor={fill};strokeColor={stroke};strokeWidth=1.5;"
             f"{FONT}fontSize=25;fontStyle=1;align=center;verticalAlign=top;spacingTop=6;")
    label = f"{title}" + (f"<br><span style='font-size:19px;font-weight:normal;color:#555555'>{subtitle}</span>" if subtitle else "")
    cells.append(f'<mxCell id="{i}" value="{q(label)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def image(x, y, w, h, name, label="", px=240):
    i = nid()
    style = (f"shape=image;html=1;imageAspect=0;aspect=fixed;verticalLabelPosition=bottom;verticalAlign=top;"
             f"{FONT}fontSize=21;imageBorder=#888888;image=data:image/png,{img64(name, px)};")
    cells.append(f'<mxCell id="{i}" value="{q(label)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def edge(s, t, dashed=False, color="#555555", exit_=(1, 0.5), entry=(0, 0.5), points=(), arrow=True):
    """Orthogonal connector. exit_ / entry = None leaves that end free (used at junction points)."""
    i = nid()
    style = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=2.5;strokeColor={color};"
             f"{'endArrow=block;endFill=1;endSize=7;' if arrow else 'endArrow=none;'}{'dashed=1;' if dashed else ''}")
    if exit_ is not None:
        style += f"exitX={exit_[0]};exitY={exit_[1]};exitDx=0;exitDy=0;"
    if entry is not None:
        style += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    geo = (f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>' if points
           else '<mxGeometry relative="1" as="geometry"/>')
    cells.append(f'<mxCell id="{i}" style="{style}" edge="1" parent="1" source="{s}" target="{t}">{geo}</mxCell>')
    return i


def junction(x, y):
    """Invisible point where arrows merge or split."""
    i = nid()
    style = ("shape=waypoint;fillStyle=solid;size=1;pointerEvents=1;points=[];fillColor=none;strokeColor=none;"
             "resizable=0;rotatable=0;perimeter=centerPerimeter;snapToPoint=1;")
    cells.append(f'<mxCell id="{i}" value="" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x - 10}" y="{y - 10}" width="20" height="20" as="geometry"/></mxCell>')
    return i


def text(x, y, w, h, html, size=18):
    i = nid()
    style = f"text;html=1;whiteSpace=wrap;align=center;verticalAlign=middle;{FONT}fontSize={size};"
    cells.append(f'<mxCell id="{i}" value="{q(html)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


B, N, I, D, J, Y = "#2A78D6", "#7A7A75", "#1BAF7A", "#8E44AD", "#EB6834", "#C98500"
O = "#2C3E50"                     # the original (uninjected) frame's path
G = "#555555"                     # both copies together
TOP, H = 40, 455
# Every frame is processed twice with the same setting: an injected copy (orange; scored by E1 and E3 against the
# injection list) and the original frame (dark; scored by E2 against the Canon truth, and its inverted image sets the
# noise-based false-alarm threshold). The restoration modules are evaluated one at a time, so they are drawn in
# parallel: the two copies merge into one arrow into the modules, and split again after the detector.
Y_MID = 266                       # height of the merged path into the detector
Y_INJ, Y_ORG = 188, 335           # heights of the two paths after detection

# ---- 1. input (orange)
region(10, TOP, 360, H, "#FFF3EC", "#F2B896", "1  Input")
raw = image(24, 198, 125, 128, "thumb_raw.png", "<b>iPhone<br>ProRAW</b>", 260)
inj = box(175, 82, 180, 212, "<b>Injected copy</b>", fill="#FFFFFF", stroke=J, sw=2.5,
          extra="verticalAlign=top;spacingTop=6;", size=22)
image(188, 120, 72, 72, "t1_snr10.png", "faint", 160)
image(272, 120, 72, 72, "t2_sep5.png", "double", 160)
text(178, 230, 174, 58, "<i>into the noisy frame</i><br><b>→ E1, E3</b>", size=17)
org = box(175, 308, 180, 128, "<b>Original frame</b><br><i>no injection</i><br><b>→ E2</b> real faint stars<br>"
          "<b>→</b> noise, false alarms", fill="#FFFFFF", stroke=O, sw=2.5, size=17)
edge(raw, inj, color=J)
edge(raw, org, color=O)

# ---- 2. restoration modules (grey), one at a time
region(395, TOP, 625, H, "#EFEFEC", "#C4C4BE", "2  Restoration modules",
       "one module at a time, others off: conventional · AI · ours")
mods, ys = [], []
for k, (y, col, head, line) in enumerate((
        (118, B, "B · background", "poly2  ·  GraXpert BGE  ·  <b>P+R</b> (ours)"),
        (222, N, "N · noise", "<font color='#D0021B'>[conv.]  ·  [AI]  ·  [ours]</font>"),
        (326, I, "I · blur", "Wiener  ·  GraXpert  ·  <b>gxflux</b> (ours)"))):
    mods.append(box(455, y, 535, 88, f"<b><font color='{col}' style='font-size:22px'>{head}</font></b><br>{line}",
                    fill="#FFFFFF", stroke=col, sw=2.5, size=21))
    ys.append(y + 44)
# the two copies merge into one arrow, which splits to the three modules
j0 = junction(385, Y_MID)
edge(inj, j0, color=J, entry=None, arrow=False, points=((385, 188),))
edge(org, j0, color=O, entry=None, arrow=False, points=((385, 372),))
for m, yc in zip(mods, ys):
    edge(j0, m, color=G, exit_=None, points=((425, Y_MID), (425, yc)))

# ---- 3. detection (purple)
region(1050, TOP, 250, H, "#F5EDF9", "#CDB0DD", "3  Detection")
det = box(1070, 150, 210, 225, "<b><font style='font-size:24px'>DAOStarFinder</font></b><br><br>one fixed detector,<br>"
          "run on each copy", fill="#FFFFFF", stroke=D, sw=2.5, size=20)
fa = box(1070, 392, 210, 92, "<b>Equal false alarms</b><br>inverted original,<br>≤ 1 per MP", fill="#FFFFFF", stroke=D,
         extra="dashed=1;", size=18)
# the three module outputs merge into one arrow into the detector
j1 = junction(1012, Y_MID)
for m, yc in zip(mods, ys):
    edge(m, j1, color=G, entry=None, arrow=False, points=((1012, yc),))
edge(j1, det, color=G, exit_=None, entry=(0, (Y_MID - 150) / 225))
edge(fa, det, color=D, exit_=(0.5, 0), entry=(0.5, 1))

# ---- 4. downstream evaluation (yellow)
region(1320, TOP, 480, H, "#FFF7E0", "#E6C467", "4  Downstream evaluation", "does restoration help find stars?")
ev = {}
for key, y, crop, txt, col in (
        ("E1", 114, "t1_snr4p5.png", "<b>E1</b>  Injected faint stars<br><i>depth Δm</i>", J),
        ("E3", 192, "t2_sep5.png", "<b>E3</b>  Injected double stars<br><i>separation Δs<sub>50</sub></i>", J),
        ("E2", Y_ORG - 35, "canon_phone.png", "<b>E2</b>  Real faint stars<br><i>confirmed by Canon</i>", O)):
    ev[key] = box(1335, y, 320, 70, txt, fill="#FFFFFF", stroke=col, sw=2, extra="align=left;spacingLeft=72;", size=20)
    image(1341, y + 6, 58, 58, crop, "", 140)
# where the truth of each evaluation comes from
lst = box(1680, 126, 105, 124, "<b>truth:</b><br>injection<br>list", fill="#FFFFFF", stroke=J, extra="dashed=1;", size=18)
can = image(1676, 292, 112, 86, "canon_ref.png", "<b>truth:</b> Canon", 220)
edge(lst, ev["E1"], color=J, dashed=True, exit_=(0, 0.25), entry=(1, 0.5))
edge(lst, ev["E3"], color=J, dashed=True, exit_=(0, 0.83), entry=(1, 0.5))
edge(can, ev["E2"], color=O, dashed=True, exit_=(0, 0.5), entry=(1, 0.5))
box(1335, 412, 450, 72, "<b>Fidelity guardrails</b><br>star flux · position · dark ring · false splits · fragments",
    fill="#FFFFFF", stroke="#666666", extra="dashed=1;", size=18)
# detector -> evaluations: the injected copy's catalogue goes to E1 and E3, the original's to E2
xf = 1310
r_inj, r_org = (Y_INJ - 150) / 225, (Y_ORG - 150) / 225
edge(det, ev["E1"], color=J, exit_=(1, r_inj), points=((xf, Y_INJ), (xf, 149)))
edge(det, ev["E3"], color=J, exit_=(1, r_inj), points=((xf, Y_INJ), (xf, 227)))
edge(det, ev["E2"], color=O, exit_=(1, r_org))

xml = ('<mxfile host="app.diagrams.net"><diagram id="pipeline" name="pipeline">'
       '<mxGraphModel dx="1800" dy="560" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" '
       'page="0" pageScale="1" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
       + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
OUT.write_text(xml, encoding="utf-8")
print(OUT, len(xml) // 1024, "KB")
