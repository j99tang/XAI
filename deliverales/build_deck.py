"""Build the CAIE presentation from the U of T template deck.

Reads  deliverales/Presentation.pptx  (never modified)
Writes deliverales/CAIE_Presentation.pptx, or the path given as the first argument.
Refuses to overwrite an existing deck unless --force is passed, because the deck is
edited by hand in PowerPoint after it is generated.

Reuses the template's own slides where they still fit (title, tier diagram, CPAS,
experiment design, August table, appendix material) and adds new slides on the
template's layouts. Every number is computed from experiments/results/*/cpas_scores.json.
"""
from __future__ import annotations

import collections
import copy
import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION,
                             XL_MARKER_STYLE, XL_TICK_MARK)
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.text.text import _Paragraph
from pptx.util import Inches, Pt
from scipy.stats import spearmanr, wilcoxon

import tier_diagram          # same folder: draws the slide 4 diagram

ROOT = Path("/Users/metis/Github/XAI")
SRC = ROOT / "deliverales" / "Presentation.pptx"
_args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = Path(_args[0]) if _args else ROOT / "deliverales" / "CAIE_Presentation.pptx"
if OUT.exists() and "--force" not in sys.argv:
    # The deck is edited by hand in PowerPoint after generation; rebuilding would discard that.
    sys.exit(f"{OUT} already exists and may hold hand edits. Pass another output path, or --force to overwrite.")
RES = ROOT / "experiments" / "results"
FIG = ROOT / "docs" / "figures"

# ---- template palette (theme colours + the tints its own diagrams use) -------------
NAVY = RGBColor(0x1E, 0x37, 0x65)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CARD = RGBColor(0xE8, 0xED, 0xF4)
ROWALT = RGBColor(0xF2, 0xF4, 0xF8)
MID = RGBColor(0x84, 0x96, 0xB0)
LIGHT = RGBColor(0xB8, 0xC4, 0xD9)
GRID = RGBColor(0xD9, 0xDE, 0xE7)
GREY = RGBColor(0x5F, 0x6B, 0x7A)
MAGENTA = RGBColor(0xAB, 0x13, 0x68)
GREEN_T, GREEN_X = RGBColor(0xDF, 0xEF, 0xE4), RGBColor(0x0D, 0x53, 0x4D)
RED_T, RED_X = RGBColor(0xFB, 0xE4, 0xE0), RGBColor(0xA9, 0x2B, 0x1B)
NAVY_DIAGRAM = RGBColor(0x1F, 0x38, 0x64)   # the navy the template's diagram shapes use

# ---- data ---------------------------------------------------------------------------
# (label, run folder, released, weights, hosting, short label for chart axes)
MODELS = [
    ("llama-3.1-8b", "openai-meta-llama-llama-3.1-8b-instruct", "2024-07-23", "open", "API", "8b (API)"),
    ("llama3.1:8b", "ollama-llama3.1-8b", "2024-07-23", "open", "local", "8b (local)"),
    ("llama-3.3-70b", "openai-meta-llama-llama-3.3-70b-instruct", "2024-12-06", "open", "API", "llama-70b"),
    ("qwen3-32b", "openai-qwen-qwen3-32b", "2025-04-28", "open", "API", "qwen3-32b"),
    ("qwen3-235b", "openai-qwen-qwen3-235b-a22b-2507", "2025-07-21", "open", "API", "qwen3-235b"),
    ("gpt-5.5", "openai-openai-gpt-5.5", "2026-04-24", "closed", "API", "gpt-5.5"),
    ("qwen3.8-27b", "openai-qwen-qwen3.8-27b", "2026-08-14", "open", "API", "qwen3.8-27b"),
    ("deepseek-v4.1-flash", "openai-deepseek-deepseek-v4.1-flash-1017", "2026-10-17", "open", "API", "deepseek-v4.1"),
]
NEW = {"qwen3.8-27b", "deepseek-v4.1-flash"}          # added in November
PERS = ["operator", "data_scientist", "regulator"]
PLABEL = {"operator": "Operator", "data_scientist": "Data scientist", "regulator": "Compliance officer"}
W = {"D": 0.30, "C": 0.25, "A": 0.25, "R": 0.20}
LAM = 2.0

ROWS = {}
for name, tag, *_ in MODELS:
    rows = json.loads((RES / tag / "cpas_scores.json").read_text())["rows"]
    assert len(rows) == 270, f"{tag}: {len(rows)} rows"
    ROWS[name] = rows


def mean(rows, key="cpas", **where):
    return st.mean(r[key] for r in rows if all(r[k] == v for k, v in where.items()))


def tier(name, t):
    return mean(ROWS[name], tier=t)


def hrate(name, **where):
    return 100 * mean(ROWS[name], "H", tier="C", **where)


def raw_c(name):
    return st.mean(r["cpas"] + LAM * r["H"] for r in ROWS[name] if r["tier"] == "C")


def by_scenario(name, t="C"):
    d = collections.defaultdict(list)
    for r in ROWS[name]:
        if r["tier"] == t:
            d[r["scenario"]].append(r["cpas"])
    return {k: st.mean(v) for k, v in d.items()}


def paired(a, b):
    """Mean difference (b - a) and two-sided Wilcoxon p, paired by scenario (n = 30)."""
    A, B = by_scenario(a), by_scenario(b)
    keys = sorted(A)
    return st.mean(B[k] - A[k] for k in keys), wilcoxon([B[k] for k in keys], [A[k] for k in keys]).pvalue


def fmt_p(p):
    return "< 0.0001" if p < 0.0001 else ("< 0.001" if p < 0.001 else f"{p:.3f}")


ALL = [m[0] for m in MODELS]
A8, B8, C8 = (st.mean(tier(n, t) for n in ALL) for t in "ABC")
for n in ALL:   # the "8 of 8" claim, checked rather than assumed
    A_, C_ = by_scenario(n, "A"), by_scenario(n, "C")
    k = sorted(A_)
    assert wilcoxon([C_[x] for x in k], [A_[x] for x in k]).pvalue < 0.0001, n
_, P_AUG = paired("qwen3-235b", "gpt-5.5")
GAP_AUG = round(tier("gpt-5.5", "C"), 2) - round(tier("qwen3-235b", "C"), 2)   # as the displayed means subtract
_, P_NOV = paired("qwen3.8-27b", "gpt-5.5")
GAP_NOV = round(tier("gpt-5.5", "C"), 2) - round(tier("qwen3.8-27b", "C"), 2)
print(f"tiers over 8 runs: A {A8:.2f}  B {B8:.2f}  C {C8:.2f}")
print(f"Aug gap {GAP_AUG:.2f} p={P_AUG:.5f} | Nov gap {GAP_NOV:.2f} p={P_NOV:.3f}")

# ---- presentation -------------------------------------------------------------------
prs = Presentation(str(SRC))
T = list(prs.slides)                       # template slides, 0-based
L = {l.name: l for l in prs.slide_layouts}
NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _sldnum_donor():
    for sh in T[2].shapes:
        if sh.is_placeholder and sh.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            return copy.deepcopy(sh._element)
    raise RuntimeError("no slide-number placeholder found on template slide 3")


SLDNUM = _sldnum_donor()


def new_slide(layout, title, sub=None, keep=()):
    """Add a slide on a template layout. Unused placeholders are removed, and the
    slide-number placeholder (which python-pptx does not copy) is added back."""
    s = prs.slides.add_slide(L[layout])
    t = s.shapes.title
    t.text = title
    if layout != "Section Header - Simple Caret":
        t.left, t.top, t.width, t.height = Inches(0.42), Inches(0.48), Inches(12.5), Inches(1.08)
    for ph in list(s.placeholders):
        idx = ph.placeholder_format.idx
        if idx == 0 or idx in keep:
            continue
        if idx == 13 and sub is not None:
            ph.text = sub
            ph.left, ph.top, ph.width, ph.height = Inches(0.42), Inches(1.74), Inches(12.5), Inches(0.41)
            continue
        ph._element.getparent().remove(ph._element)
    el = copy.deepcopy(SLDNUM)
    el.nvSpPr.cNvPr.set("id", str(max(sh.shape_id for sh in s.shapes) + 1))
    s.shapes._spTree.append(el)
    return s


def set_notes(slide, bullets):
    slide.notes_slide.notes_text_frame.text = "\n".join("- " + b for b in bullets)


def _apply(run, o, d):
    f = run.font
    f.size = Pt(o.get("size", d["size"]))
    f.bold = o.get("bold", d["bold"])
    f.italic = o.get("italic", False)
    f.color.rgb = o.get("color", d["color"])
    if o.get("font", d.get("font")):
        f.name = o.get("font", d.get("font"))
    if run.text != run.text.strip():
        run._r.t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def fill_tf(tf, paras, size=14, color=NAVY, bold=False, align=PP_ALIGN.LEFT, font=None,
            space_after=0, line_spacing=None):
    """paras: list of str | (str, opts) | [(str, opts), ...] (several runs in one paragraph)."""
    d = {"size": size, "color": color, "bold": bold, "font": font}
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        runs = item if isinstance(item, list) else [item]
        popts = {}
        for r in runs:
            text, o = (r, {}) if isinstance(r, str) else r
            popts.update({k: v for k, v in o.items() if k in ("align", "space_after", "space_before")})
            run = p.add_run()
            run.text = text
            _apply(run, o, d)
        p.alignment = popts.get("align", align)
        p.space_after = Pt(popts.get("space_after", space_after))
        if "space_before" in popts:
            p.space_before = Pt(popts["space_before"])
        if line_spacing:
            p.line_spacing = line_spacing


def text(slide, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP, margin=0.0, **kw):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    fill_tf(tf, paras, **kw)
    return tb


def box(slide, x, y, w, h, fill, paras=None, line=None, shape=MSO_SHAPE.RECTANGLE,
        anchor=MSO_ANCHOR.MIDDLE, margin=0.15, **kw):
    sh = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    sh.shadow.inherit = False
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.06)
    tf.vertical_anchor = anchor
    if paras:
        fill_tf(tf, paras, **kw)
    return sh


def header_bar(slide, x, y, w, label, h=0.36):
    """Navy label bar, the same device as the column headers on the template's
    experiment-design slide."""
    return box(slide, x, y, w, h, NAVY, [label], size=13, color=WHITE, bold=True, margin=0.12)


def caption(slide, x, y, w, s, size=10.5, color=GREY, h=0.3, **kw):
    return text(slide, x, y, w, h, [s], size=size, color=color, **kw)


def table(slide, x, y, col_w, header, rows, size=12, row_h=0.36, head_h=0.4, aligns=None,
          bold_first=True, style=None, head_size=None):
    """Table in the template's own style: navy header, navy text, alternate rows tinted.
    style: {(body_row, col): {"fill":..., "color":..., "bold":...}}; col None = whole row."""
    style = style or {}
    n_c = len(header)
    aligns = aligns or ["l"] + ["r"] * (n_c - 1)
    amap = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}
    gf = slide.shapes.add_table(len(rows) + 1, n_c, Inches(x), Inches(y),
                                Inches(sum(col_w)), Inches(head_h + row_h * len(rows)))
    tbl = gf.table
    for j, wd in enumerate(col_w):
        tbl.columns[j].width = Inches(wd)
    tbl.rows[0].height = Inches(head_h)

    def put(cell, s, fill, color, bold, align, sz):
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Inches(0.09)
        cell.margin_top = cell.margin_bottom = Inches(0.03)
        tf = cell.text_frame
        tf.word_wrap = True
        for k, line in enumerate(str(s).split("\n")):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.alignment = align
            r = p.add_run()
            r.text = line
            r.font.size = Pt(sz)
            r.font.bold = bold
            r.font.color.rgb = color

    for j, hd in enumerate(header):
        put(tbl.cell(0, j), hd, NAVY, WHITE, True, PP_ALIGN.LEFT if aligns[j] == "l" else PP_ALIGN.CENTER,
            head_size or size)
    for i, row in enumerate(rows):
        tbl.rows[i + 1].height = Inches(row_h)
        base = WHITE if i % 2 == 0 else ROWALT
        for j, val in enumerate(row):
            o = {**style.get((i, None), {}), **style.get((i, j), {})}
            put(tbl.cell(i + 1, j), val, o.get("fill", base), o.get("color", NAVY),
                o.get("bold", bold_first and j == 0), amap[aligns[j]], size)
    return gf


def threshold_style(v):
    return {"fill": GREEN_T, "color": GREEN_X} if v >= 3.0 else {"fill": RED_T, "color": RED_X}


# ---- charts -------------------------------------------------------------------------
def style_chart(chart, size=11, legend=True, title=None):
    chart.font.size = Pt(size)
    chart.font.name = "Arial"
    chart.font.color.rgb = NAVY
    chart.has_title = title is not None
    if title:
        tf = chart.chart_title.text_frame
        tf.text = title
        r = tf.paragraphs[0].runs[0]
        r.font.size = Pt(size + 1)
        r.font.bold = True
        r.font.color.rgb = NAVY
        chart.chart_title.include_in_layout = False
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(size)


def style_axes(chart, vmin, vmax, major, numfmt="0.0"):
    va = chart.value_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = vmin, vmax, major
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = GRID
    va.major_gridlines.format.line.width = Pt(0.5)
    va.format.line.fill.background()
    va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.number_format = numfmt
    va.tick_labels.number_format_is_linked = False
    ca = chart.category_axis
    ca.format.line.color.rgb = LIGHT
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.has_major_gridlines = False


def column_chart(slide, x, y, w, h, cats, series, colors, vmax, major, numfmt="0.00",
                 axfmt="0", title=None, legend=True, label_size=10, gap=70, overlap=-10, size=11):
    cd = CategoryChartData()
    cd.categories = cats
    for name, vals in series:
        cd.add_series(name, vals)
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y),
                                Inches(w), Inches(h), cd)
    ch = gf.chart
    style_chart(ch, size=size, legend=legend, title=title)
    style_axes(ch, 0, vmax, major, axfmt)
    plot = ch.plots[0]
    plot.gap_width, plot.overlap = gap, overlap
    for s, c in zip(plot.series, colors):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = c
        s.invert_if_negative = False
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = numfmt, False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(label_size)
    dl.font.color.rgb = NAVY
    return ch


def by_id(slide):
    out = {}

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type == 6:
                walk(sh.shapes)
            else:
                out[sh.shape_id] = sh
                out[sh.name] = sh
    walk(slide.shapes)
    return out


def set_para(par, s):
    """Replace a paragraph's text, keeping the formatting of its first run."""
    runs = par.runs
    if not runs:
        par.add_run().text = s
        return
    runs[0].text = s
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def set_lines(shape, lines):
    """One line per existing paragraph; extra paragraphs are removed, missing ones cloned."""
    tf = shape.text_frame
    paras = list(tf.paragraphs)
    for i, line in enumerate(lines):
        if i >= len(paras):
            clone = copy.deepcopy(paras[-1]._p)
            paras[-1]._p.addnext(clone)
            paras.append(_Paragraph(clone, tf))
        set_para(paras[i], line)
    for p in paras[len(lines):]:
        p._p.getparent().remove(p._p)


def recolor(shape, fill=None, line=None):
    if fill is not None:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is not None:
        shape.line.color.rgb = line


FINAL = []          # slides in deck order


def add(slide, notes):
    set_notes(slide, notes)
    FINAL.append(slide)
    return slide


# =====================================================================================
# MAIN DECK
# =====================================================================================

# ---- 1. Title (template slide 1) ----------------------------------------------------
s = T[0]
sub = next(sh for sh in s.shapes if sh.is_placeholder and sh.placeholder_format.idx == 1)
set_para(sub.text_frame.paragraphs[2], "November 2026")
add(s, ["One sentence: this project turns intrusion-detection alerts on a power grid into explanations that each stakeholder can act on.",
        "Plan: about 15 minutes, a short demo in the middle, questions at the end."])

# ---- 2. Problem ---------------------------------------------------------------------
s = new_slide("Title, Subhead and Content", "XAI explains the model, not the incident",
              "Years of progress in explainable AI, and the output is still context-blind")
header_bar(s, 0.42, 2.25, 6.2, "What an IDS plus XAI produce today")
# scenario 25: the same alert as the demo video (scripts/make_demo_data.py)
code = ["INTRUSION ALERT", "prediction:  attack", "confidence:  1.00", "destination: 10.0.0.3:2404", " ",
        "top SHAP features (toward 'attack'):",
        "  Bwd IAT Min             value=0     SHAP=+0.063",
        "  Flow IAT Min            value=295   SHAP=+0.053",
        "  Packet Length Min       value=0     SHAP=+0.043",
        "  Packet Length Max       value=0     SHAP=+0.036",
        "  Bwd Packet Length Min   value=0     SHAP=+0.035"]
box(s, 0.42, 2.61, 6.2, 2.98, ROWALT, code, anchor=MSO_ANCHOR.MIDDLE, margin=0.22,
    size=12, font="Courier New")
header_bar(s, 7.0, 2.25, 5.92, "What each reader still cannot answer")
qs = [("Operator", "Which device is this, and what do I do now?"),
      ("Data scientist", "What does this pattern mean, and what can it not prove?"),
      ("Compliance officer", "Is this reportable, and by when?")]
for i, (who, q) in enumerate(qs):
    box(s, 7.0, 2.71 + i * 0.98, 5.92, 0.88, CARD,
        [(who, {"bold": True, "size": 14}), (q, {"size": 13})], margin=0.18)
caption(s, 0.42, 5.78, 12.5, "Real output for one test alert (scenario 25, the alert used in the demo): tier A is the first four lines, tier B adds the SHAP list.")
add(s, ["Explainable AI has had real investment. The left panel is what a detector plus SHAP give you today, for one real alert.",
        "It explains the model: which flow features pushed the prediction. It says nothing about the incident. 10.0.0.3 is only an address.",
        "Read the three questions on the right. None of them can be answered from the left panel.",
        "So XAI is not wrong, it is context-blind: it lacks the incident and the power-grid knowledge. That gap is the problem this project addresses."])

# ---- 3. Requirements ----------------------------------------------------------------
s = new_slide("Comparison (Three Columns)", "What the design had to achieve", keep=(16, 17, 18, 19, 20, 21))
cols = [
    (16, 17, "Functional requirements",
     ["Accept any detector's alert and feature attributions through one JSON contract",
      "Resolve the target address to a device by table lookup, never by the LLM",
      "Retrieve grid, attack and compliance context from a knowledge graph",
      "Write one explanation per role, 200 words or fewer"]),
    (18, 19, "Non-functional requirements",
     ["No invented facts: any hallucination is penalised",
      "Deployable without an external API: open weights, on-premises",
      "Independent of the IDS model and of the XAI method",
      "Reproducible: temperature 0, frozen configuration"]),
    (20, 21, "Constraints and trade-offs",
     ["No real utility data, so a synthetic IEEE 14-bus overlay",
      "Flow statistics only, so no protocol-level claims",
      "Binary detector, so the attack class is never asserted",
      "Small local model, so three retrievals per alert instead of one",
      "No domain expert, so an LLM judge; human review is pending"]),
]
for hi, bi, head, items in cols:
    s.placeholders[hi].text = head
    tf = s.placeholders[bi].text_frame
    for k, it in enumerate(items):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = it
        r.font.size = Pt(14)
        p.space_after = Pt(7)
add(s, ["Functional: the layer has to sit after any detector and any XAI method. That is why everything enters through one JSON contract.",
        "Non-functional: no invented facts, and no dependence on an external API, because a substation cannot call out.",
        "Constraints: each one forced a design decision. Example: the small local model's limited context is the reason retrieval runs once per persona.",
        "The last item is the open one: evaluation uses an LLM judge, and human review is still to do."])

# ---- 4. Three tiers (template slide 5; diagram redrawn by tier_diagram.py) ---------
s = T[4]
set_para(s.shapes.title.text_frame.paragraphs[0], "Three tiers: the contextualizer is the new layer")
tier_diagram.clear(s)      # the template's diagram: fictional example, 4.5-8.5 pt text
tier_diagram.draw(s)       # redrawn full width with the real alert, 8-12 pt text
add(s, ["Tiers A and B, in grey, are where most existing work sits: a detector, then feature attribution.",
        "Tier C, in navy, is the contribution: a contextualizer placed after them. Because it only reads their output, it works with any detector and any XAI method.",
        "Inside tier C: six kinds of knowledge documents are built into one knowledge graph with LightRAG. Why LightRAG is in the appendix.",
        "Each persona asks the graph its own question and gets its own explanation: an operator action, a model review, a compliance assessment.",
        "The example is the alert from the problem slide, and the one in the demo: 10.0.0.3 resolves to RTU-2 at Bus 4, with its five breakers.",
        "The output excerpts are condensed from the qwen3.8-27b explanations, the open-weight model the demo uses."])

# ---- 5. CPAS (template slide 8; wording moved off 'accuracy' per the review comment) -
s = T[7]
set_para(s.shapes.title.text_frame.paragraphs[0], "CPAS: a proposed metric for decision-support quality")
body = next(sh for sh in s.shapes if sh.is_placeholder and sh.placeholder_format.idx == 1)
P = body.text_frame.paragraphs
P[0].runs[3].text = ") scores what a reader can do with an explanation:"


def describe(par, desc, keep_runs=None):
    """Replace the description that follows the '(Name):' run."""
    runs = par.runs
    k = next(i for i, r in enumerate(runs) if r.text.strip().endswith("):")) + 1
    runs[k].text = desc
    for r in runs[k + 1:]:
        r._r.getparent().remove(r._r)


describe(P[2], " Is it grounded in the real asset and the evidence, without guessing?")
describe(P[3], " Does it state the physical consequence for the grid?")
describe(P[4], " Is there a specific next step this reader can carry out?")
describe(P[5], " Does it match the deliverable and vocabulary of the role?")
describe(P[6], " Any invented asset, policy or timeline (H = 1) costs λ = 2.0 points.")
describe(P[7], " 0.30, 0.25, 0.25, 0.20, fixed before any run. D, C, A, R are each scored 1 to 5.")
add(s, ["To know whether tier C helps we need a measure of usefulness, not of detection accuracy. CPAS is the metric proposed here for that.",
        "Four dimensions, each scored 1 to 5 and weighted, minus a penalty for hallucination.",
        "D is about grounding, not about guessing the attack class: an honest hedge scores as well as a correct name.",
        "The penalty is deliberately severe. One invented fact costs 2 points, because in a control room a confident false statement is worse than a vague true one.",
        "Weights and penalty were fixed before any run. Scores come from an independent LLM judge; human validation is the next step.",
        "Ranges if asked: D, C, A, R from 1 to 5; H is 0 or 1; CPAS runs from -1.0 to 5.0; 3.0 is the usability threshold."])

# ---- 6. Demo placeholder ------------------------------------------------------------
s = new_slide("Section Header - Simple Caret", "Demo")
tf = s.shapes.title.text_frame
p = tf.add_paragraph()
r = p.add_run()
r.text = "The knowledge graph, then the dashboard: one alert, three explanations"
r.font.size = Pt(16)
r.font.bold = False
p.space_before = Pt(10)
add(s, ["Show the knowledge graph first: devices, buses, breakers, and the rules connected to them.",
        "Then the dashboard: pick an alert, show tier A, tier B, then the three tier C explanations.",
        "It is the alert from slides 2 and 4. Point out the device lookup: 10.0.0.3 becomes RTU-2 without the LLM guessing.",
        "Fallback if the live app fails: the recorded video docs/demo/pipeline_demo_narrated.mp4."])

# ---- 7. Experiment design (template slide 12) ---------------------------------------
s = T[11]
d = by_id(s)
set_para(s.shapes.title.text_frame.paragraphs[0], "Experiment design: what varies and what is controlled")
set_lines(d["Col1Header"], ["What we compare"])
set_lines(d["C1Box0Txt"], ["Tier A", "IDS alert only", "Prediction and confidence score", "No XAI, no context"])
set_lines(d["C1Box1Txt"], ["Tier B", "IDS + XAI", "SHAP feature attributions added", "Still no context"])
set_lines(d["C1Box2Txt"], ["Tier C", "IDS + XAI + contextualizer", "Grid context retrieved per persona", "Role-specific explanation"])
set_lines(d["Col2Header"], ["How we score"])
set_lines(d["C2Step0Txt"], ["30 scenarios × 3 personas × 3 tiers = 270 explanations per model"])
set_lines(d["C2Step1Txt"], ["An independent LLM judge (claude-opus-5) scores each against the CPAS rubric"])
set_lines(d["C2Step2Txt"], ["Three judge passes each; the median score per dimension is kept"])
set_lines(d["C2Step3Txt"], ["Tiers compared with a paired Wilcoxon test over the 30 scenarios"])
set_lines(d["Col3Header"], ["What varies, what is fixed"])
set_lines(d["C3Box0Txt"], ["The one variable", "Contextualizer LLM: 8 models, open and closed weights, local and API"])
set_lines(d["C3Box1Txt"], ["Held constant", "Scenarios, knowledge graph, retrieval settings, judge and scoring formula"])
set_lines(d["C3Box2Txt"], ["Fixed before any run", "Weights 0.30 / 0.25 / 0.25 / 0.20 and penalty λ = 2.0"])
add(s, ["Left: the three tiers switch the layers on one at a time, so any gain can be attributed to one layer.",
        "Middle: 270 explanations per model, each scored three times by an independent judge.",
        "Right: only one thing varies, the contextualizer LLM. Scenarios, graph, retrieval, judge and formula are frozen.",
        "The test is paired by scenario, n = 30 and not 90, because the three personas share one incident."])

# ---- 8. Result overview -------------------------------------------------------------
s = new_slide("Title, Subhead and Content", "Result overview: context does the work",
              "Mean CPAS by tier, averaged over eight contextualizer LLMs")
cards = [
    (CARD, NAVY, "Adding SHAP (tier A to B)", f"{B8 - A8:+.2f}", f"{A8:.2f} to {B8:.2f}. No tier A or B explanation reaches 3.0."),
    (NAVY, WHITE, "Adding grid context (tier B to C)", f"{C8 - B8:+.2f}", f"{B8:.2f} to {C8:.2f}, on a 1 to 5 scale."),
    (CARD, NAVY, "Models where tier C beats tier A", "8 of 8", "Every model, p < 0.0001, paired by scenario (n = 30)."),
]
for i, (fill, col, lab, num, det) in enumerate(cards):
    box(s, 0.42 + i * 4.275, 2.3, 3.95, 2.7, fill,
        [(lab, {"size": 14, "bold": True, "space_after": 4}),
         (num, {"size": 60, "bold": True, "space_after": 2}),
         (det, {"size": 13})], color=col, margin=0.25, anchor=MSO_ANCHOR.TOP).text_frame.margin_top = Inches(0.42)
text(s, 0.42, 5.25, 12.5, 0.4, ["Feature attribution alone leaves the alert unusable. Grid context is what lifts it."],
     size=16, bold=True)
caption(s, 0.42, 5.8, 12.5, "CPAS: four dimensions scored 1 to 5, minus 2.0 per hallucination. 30 scenarios × 3 personas per model and tier.")
add(s, [f"Adding SHAP moves the score by {B8 - A8:.2f}: statistically real, practically nothing. No tier A or B explanation reaches 3.0.",
        f"Adding grid context moves it by {C8 - B8:.2f}. That is the headline.",
        "It holds for all eight models tested, each with p below 0.0001.",
        "This answers the problem slide: attribution alone is not enough; context is what makes the alert usable.",
        "The next slides show how this result was reached, in the order it happened."])

# ---- 9. Frontier model --------------------------------------------------------------
s = new_slide("Title, Subhead and Content", "It works with a frontier model",
              "GPT-5.5 as the contextualizer LLM: CPAS by persona and tier")
g = ROWS["gpt-5.5"]
column_chart(s, 0.42, 2.3, 8.1, 3.7, [PLABEL[p] for p in PERS],
             [(f"Tier {t}", [round(mean(g, tier=t, persona=p), 2) for p in PERS]) for t in "ABC"],
             [LIGHT, MID, NAVY], vmax=5, major=1, size=12, label_size=11)
box(s, 8.85, 2.3, 4.07, 1.6, NAVY,
    [(f"{tier('gpt-5.5', 'C'):.2f}", {"size": 40, "bold": True}),
     (f"Tier C mean CPAS (tier A {tier('gpt-5.5', 'A'):.2f}, tier B {tier('gpt-5.5', 'B'):.2f})", {"size": 13})],
    color=WHITE, margin=0.22)
box(s, 8.85, 4.1, 4.07, 1.6, CARD,
    [(f"{hrate('gpt-5.5'):.0f}%", {"size": 40, "bold": True}),
     ("of tier C explanations contain a hallucination", {"size": 13})], margin=0.22)
add(s, ["I started with a frontier model, to see whether the idea works at all.",
        "Tiers A and B sit near 1.5 for every persona; tier C reaches 3.6 to 4.1.",
        "Look at the operator and the compliance officer: SHAP adds nothing for them. Only the data scientist gains from SHAP, about 0.2.",
        "Only 4% of explanations hallucinate. I was happy with this result.",
        "Then the deployment question: a substation is not going to call a closed model's API. So does it work with models that can run on-premises?"])

# ---- 10. August (template slide 10: its own six-model table, colour-coded) ----------
s = T[9]
s.shapes.title.text_frame.text = "August: the closed model is clearly ahead"
next(sh for sh in s.shapes if sh.is_placeholder and sh.placeholder_format.idx == 13).text_frame.text = \
    "Six contextualizer LLMs, everything else held constant"
gf = next(sh for sh in s.shapes if sh.has_table)
tbl = gf.table
for row in tbl.rows:
    row.height = Inches(0.44)
gf.top = Inches(2.2)
for i in range(1, len(tbl.rows)):
    for j in (1, 2, 3):                       # tier A, B, C columns
        cell = tbl.cell(i, j)
        stl = threshold_style(float(cell.text_frame.text))
        cell.fill.solid()
        cell.fill.fore_color.rgb = stl["fill"]
        for r in cell.text_frame.paragraphs[0].runs:
            r.font.color.rgb = stl["color"]
            r.font.bold = True
text(s, 0.58, 5.42, 12.3, 0.4,
     [f"Best open-weight model 3.29 against the closed model 3.95: a gap of {GAP_AUG:.2f} (p < 0.001, paired by scenario)."],
     size=14, bold=True)
caption(s, 0.58, 5.85, 12.3, "Green: mean CPAS at or above the 3.0 usability threshold. Red: below. H% is the share of tier C explanations with a hallucination.")
add(s, ["In August I repeated the experiment with open-weight models that could run on-premises.",
        "Tier C beats tiers A and B for every model: the pattern generalises. Tiers A and B are red everywhere.",
        "But tier C only turns green at the 70-billion-parameter model, and the best open model was 0.66 behind the closed one, a significant gap.",
        "Hallucination tracks quality: 38% at the bottom, 4% at the top.",
        "At this point the honest conclusion was: it works, but you need the closed model."])

# ---- 11. November -------------------------------------------------------------------
s = new_slide("Title, Subhead and Content", "November: the gap has nearly closed",
              "Two open-weight models released in 2026, same frozen setup")
rows, sty = [], {}
for i, (name, tag, rel, wts, host, _) in enumerate(MODELS):
    c = tier(name, "C")
    rows.append([name + (" (ceiling)" if name == "gpt-5.5" else ""),
                 dt.date.fromisoformat(rel).strftime("%b %Y"), wts, host, f"{c:.2f}", f"{hrate(name):.0f}"])
    sty[(i, 4)] = {**threshold_style(c), "bold": True}
    if name in NEW:
        for j in (0, 1, 2, 3, 5):
            sty[(i, j)] = {"bold": True}
table(s, 0.42, 2.3, [2.3, 1.05, 0.9, 0.85, 0.8, 0.6],
      ["Contextualizer LLM", "Released", "Weights", "Hosting", "Tier C", "H%"],
      rows, size=11.5, row_h=0.37, head_h=0.4, aligns=["l", "l", "l", "l", "r", "r"], style=sty, bold_first=False)
# release date vs score, one point per release (the two llama-3.1-8b runs share weights)
pts = [(n, dt.date.fromisoformat(rel), tier(n, "C"), wts) for n, _, rel, wts, _, _ in MODELS if n != "llama-3.1-8b"]
serial = lambda d_: (d_ - dt.date(1899, 12, 30)).days
cd = XyChartData()
so = cd.add_series("Open weights")
sc = cd.add_series("Closed weights")
for n, d_, v, wts in pts:
    (so if wts == "open" else sc).add_data_point(serial(d_), round(v, 2))
gfc = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(7.1), Inches(2.2), Inches(5.82), Inches(3.5), cd)
ch = gfc.chart
style_chart(ch, size=10, legend=True)
style_axes(ch, 2.0, 4.5, 0.5, "0.0")
xa = ch.category_axis
xa.minimum_scale, xa.maximum_scale, xa.major_unit = serial(dt.date(2024, 4, 1)), serial(dt.date(2027, 2, 1)), 184
xa.tick_labels.number_format, xa.tick_labels.number_format_is_linked = "mmm yyyy", False
POS = {"llama3.1:8b": XL_LABEL_POSITION.RIGHT, "llama-3.3-70b": XL_LABEL_POSITION.ABOVE,
       "qwen3-32b": XL_LABEL_POSITION.BELOW, "qwen3-235b": XL_LABEL_POSITION.ABOVE,
       "gpt-5.5": XL_LABEL_POSITION.ABOVE, "qwen3.8-27b": XL_LABEL_POSITION.LEFT,
       "deepseek-v4.1-flash": XL_LABEL_POSITION.BELOW}
for ser, color, style_, wkind in [(ch.plots[0].series[0], NAVY, XL_MARKER_STYLE.CIRCLE, "open"),
                                  (ch.plots[0].series[1], MAGENTA, XL_MARKER_STYLE.DIAMOND, "closed")]:
    ser.format.line.fill.background()
    ser.marker.style, ser.marker.size = style_, 9
    ser.marker.format.fill.solid()
    ser.marker.format.fill.fore_color.rgb = color
    ser.marker.format.line.color.rgb = color
    names = [n for n, _, _, wts in pts if wts == wkind]
    for k, n in enumerate(names):
        dl = ser.points[k].data_label
        dl.text_frame.text = n
        dl.position = POS[n]
        rr = dl.text_frame.paragraphs[0].runs[0]
        rr.font.size, rr.font.color.rgb = Pt(9), NAVY
rho, prho = spearmanr([serial(d_) for _, d_, _, _ in pts], [v for _, _, v, _ in pts])
text(s, 0.42, 5.76, 12.5, 0.4,
     [f"Best open model 3.76 against the closed model 3.95: a gap of {GAP_NOV:.2f}, no longer resolvable (p = {P_NOV:.3f}). In August it was {GAP_AUG:.2f}."],
     size=14, bold=True)
caption(s, 0.42, 6.15, 12.5, f"Bold rows were added in November. Chart: tier C CPAS against weight-release date, one point per release (Spearman ρ = {rho:.2f}, p = {prho:.3f}, n = {len(pts)}).")
add(s, ["In November I added two open-weight models released in 2026.",
        "Both score above 3.7. qwen3.8-27b is a 27-billion-parameter model under an Apache licence.",
        "The gap to the closed model is now 0.19 and no longer statistically resolvable. That is not proof of parity: it means this study cannot tell them apart.",
        "The chart: newer releases score higher, with one exception. llama-3.3-70b, from December 2024, beats the later qwen3-32b.",
        "Hosting column: only the 8B model actually ran locally. The others ran through an API, so on-premises deployment is the next step, not a result."])

# ---- 12. Persona analysis -----------------------------------------------------------
s = new_slide("Title, Subhead and Content", "The compliance officer is the hardest persona",
              "Tier C by persona: the local 8B model against the frontier model")
cats = [PLABEL[p] for p in PERS]
pair = [("llama3.1:8b (local)", "llama3.1:8b"), ("gpt-5.5", "gpt-5.5")]
column_chart(s, 0.42, 2.2, 6.1, 3.5, cats,
             [(lab, [round(mean(ROWS[n], tier="C", persona=p), 2) for p in PERS]) for lab, n in pair],
             [MID, NAVY], vmax=5, major=1, title="Tier C CPAS", label_size=11)
column_chart(s, 6.82, 2.2, 6.1, 3.5, cats,
             [(lab, [round(hrate(n, persona=p)) for p in PERS]) for lab, n in pair],
             [MID, NAVY], vmax=100, major=20, numfmt="0", title="Explanations with a hallucination (%)", label_size=11)
lo = min(mean(ROWS[n], tier="C", persona="regulator") for n in ALL)
hi = max(mean(ROWS[n], tier="C", persona="regulator") for n in ALL)
text(s, 0.42, 5.72, 12.5, 0.4,
     ["On the 8B model the penalty erases the compliance officer's gain; given a capable model it is among the strongest personas."],
     size=14, bold=True)
caption(s, 0.42, 6.13, 12.5, f"Across the eight models the compliance officer's tier C score ranges from {lo:.2f} to {hi:.2f}, the widest of the three personas.")
add(s, ["The compliance officer has to reason over reporting rules. That is the hardest task in the pipeline.",
        "On the 8B model, 73% of those explanations contain a hallucination, typically a wrong reporting deadline. The penalty erases the gain: 1.49.",
        "On GPT-5.5 it is 3%, and the persona scores 4.11.",
        "The data scientist is the steadiest persona, and the only one that SHAP alone helps.",
        "So this persona is the best single test of whether a model is good enough to deploy."])

# ---- 13. Recap and reflections ------------------------------------------------------
s = new_slide("Comparison (Three Columns)", "Recap and reflections", keep=(16, 17, 18, 19, 20, 21))
cols = [
    (16, 17, "What we found",
     [f"Context, not SHAP, makes an alert usable: {C8 - B8:+.2f} against {B8 - A8:+.2f}",
      "It holds for all eight models (p < 0.0001)",
      f"Open weights are now within {GAP_NOV:.2f} of the closed model (p = {P_NOV:.3f})",
      "Hallucination is what separates models: 38% down to 4%"]),
    (18, 19, "What worked",
     ["One JSON contract keeps the layer independent of detector and XAI method",
      "Device lookup by table: the LLM never guesses the asset",
      "Per-persona retrieval: the reporting rule reaches 30 of 30 contexts, up from 0",
      "Auditing the evaluation first: seven defects caught before paid runs"]),
    (20, 21, "What could be improved",
     ["No human or expert validation of the scores yet",
      "Cascading impact is capped near 3 of 5: the consequence is not given to the model",
      "Only the 8B model ran locally, and it falls below 3.0",
      "One detector, one XAI method, one synthetic grid"]),
]
for hi_, bi, head, items in cols:
    s.placeholders[hi_].text = head
    tf = s.placeholders[bi].text_frame
    for k, it in enumerate(items):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = it
        r.font.size = Pt(14)
        p.space_after = Pt(7)
add(s, ["Recap with the numbers in the first column: context adds 1.58, SHAP adds 0.10; eight of eight models; open weights within 0.19.",
        "What worked: the design decisions, each one visible in the architecture, and auditing the evaluation before paying for it.",
        "What could be improved: say plainly that no human has validated the judge yet. It is the first next step.",
        "The cascading-impact cap is a gap in what the system is given, not a model weakness: the simulator already computes the consequence."])

# ---- 14. Beyond the grid, and next steps --------------------------------------------
s = new_slide("Title Only", "Beyond the grid, and next steps")
header_bar(s, 0.42, 1.85, 6.05, "Why the design carries over")
box(s, 0.42, 2.31, 6.05, 1.22, CARD,
    [("Detector- and XAI-agnostic by design", {"bold": True, "size": 14}),
     ("The contextualizer reads one JSON alert, so another model or attribution method can feed it unchanged.", {"size": 13})],
    margin=0.18)
box(s, 0.42, 3.63, 6.05, 1.22, CARD,
    [("Runs on open weights", {"bold": True, "size": 14}),
     ("The best open model scores 3.76 against 3.95 for the closed one, so local hosting is within reach.", {"size": 13})],
    margin=0.18)
box(s, 0.42, 4.95, 6.05, 1.22, NAVY,
    [("Outlook", {"bold": True, "size": 14}),
     ("The same three tiers for other cyber-physical systems: IoT devices, vehicles, household robots. Not yet tested.", {"size": 13})],
    color=WHITE, margin=0.18)
header_bar(s, 6.87, 1.85, 6.05, "Next steps, in order")
steps = ["Human and expert review of the explanations",
         "A second IDS model, including multiclass",
         "A second XAI method (LIME, KernelSHAP)",
         "Self-host a strong open model and an open judge",
         "Give the contextualizer the simulated consequence"]
for i, stp in enumerate(steps):
    yy = 2.31 + i * 0.78
    box(s, 6.87, yy, 6.05, 0.68, CARD)
    box(s, 7.0, yy + 0.17, 0.34, 0.34, NAVY, [str(i + 1)], shape=MSO_SHAPE.OVAL, size=11, color=WHITE,
        bold=True, align=PP_ALIGN.CENTER, margin=0.0)
    text(s, 7.5, yy, 5.3, 0.68, [stp], size=14, anchor=MSO_ANCHOR.MIDDLE)
add(s, ["Two properties make this more than a power-grid tool. It reads one JSON alert, so the detector and the XAI method can be swapped. And it runs on open weights.",
        "Outlook, stated as outlook: the same three tiers could serve other cyber-physical systems, from IoT devices to vehicles and household robots, wherever a locally hosted model has to explain itself to different people.",
        "The evidence so far is one domain, one detector and one XAI method. The next steps are ordered to close exactly those gaps.",
        "First is human and expert review, which I have been putting off and which every other claim depends on.",
        "Close: thank the audience and open for questions. Backup slides follow."])

# =====================================================================================
# APPENDIX
# =====================================================================================
add(T[14], ["Backup slides for questions."])            # template 'Appendix' divider

# ---- A1. Why LightRAG (template slide 7: its figure, resized, plus the rationale) ---
s = T[6]
set_para(s.shapes.title.text_frame.paragraphs[0], "Why LightRAG: a knowledge graph instead of flat text chunks")
pic = next(sh for sh in s.shapes if sh.shape_type == 13)
ratio = pic.height / pic.width
pic.width = Inches(7.3)
pic.height = int(pic.width * ratio)
pic.left, pic.top = Inches(5.62), Inches(2.0)
src = next(sh for sh in s.shapes if sh.has_text_frame and "Source" in sh.text_frame.text)
src.left, src.top = Inches(5.62), pic.top + pic.height + Inches(0.08)
pts_ = [("Entities and relations are indexed", "A query can follow device to bus to breaker, not only match similar text."),
        ("Two levels of retrieval", "Specific entities for the operator, broader themes such as reporting rules for compliance."),
        ("Incremental updates", "New documents are merged into the graph without rebuilding it."),
        ("Not yet measured here", "A comparison against plain vector retrieval is future work.")]
for i, (hd, bd) in enumerate(pts_):
    box(s, 0.42, 1.95 + i * 1.07, 4.9, 0.97, CARD if i < 3 else NAVY,
        [(hd, {"bold": True, "size": 13}), (bd, {"size": 12})], color=NAVY if i < 3 else WHITE, margin=0.16)
add(s, ["LightRAG indexes entities and the relations between them, so retrieval can follow a chain such as address, device, bus, breaker.",
        "Our graph: 153 entities and 134 relations built from six kinds of documents.",
        "Be direct about the limit: the advantage over plain vector retrieval is the design rationale, not something this study measured."])

# ---- A2. Related work (template slide 19, unchanged) --------------------------------
add(T[18], ["Related work that motivates the gap: XAI for intrusion detection stops at feature attribution; LLM and knowledge-graph work rarely targets role-specific, grid-grounded output.",
            "Use this slide if asked what is new: the per-persona, grid-grounded contextualizer and the CPAS metric."])

# ---- A3. Technologies and design decisions ------------------------------------------
s = new_slide("Title Only", "Technologies and key design decisions")
table(s, 0.42, 1.8, [2.35, 3.75, 6.4],
      ["Stage", "Technology", "Design decision and why"],
      [["Intrusion detection (tier A)", "scikit-learn RandomForest, 100 trees", "Binary attack / normal on 78 flow features. Detection is not the contribution."],
       ["Attribution (tier B)", "SHAP TreeExplainer", "Top five contributions are written into one JSON alert, the only input to tier C."],
       ["Device lookup", "Table join, no model", "Address to device, bus, breakers and CIP class. The LLM never guesses the asset."],
       ["Knowledge graph", "LightRAG, nomic-embed-text, llama3.1:8b", "153 entities and 134 relations; grid entities are seeded so the chain is reliable."],
       ["Retrieval", "LightRAG hybrid mode", "One query per persona: a shared query left the reporting rule out of every context."],
       ["Contextualizer LLM", "Ollama (local) or OpenRouter (API)", "Temperature 0; the same evidence block feeds tiers B and C, so C always contains B."],
       ["Evaluation", "claude-opus-5 judge, Batch API", "A different vendor from every contextualizer LLM; three passes, median kept."],
       ["Grid and dashboard", "IEEE 14-bus in pandapower; Streamlit", "Simulated consequences form the answer key; the dashboard runs the live pipeline."]],
      size=11, row_h=0.5, head_h=0.4, aligns=["l", "l", "l"])
add(s, ["The three decisions that mattered most: the device lookup is a table join; retrieval runs once per persona; tiers B and C share one evidence block.",
        "The pipeline is a fixed sequence, not an agent: no component chooses its own next step, which keeps the tier comparison clean."])

# ---- A4. CPAS rubric sample (template slide 20, unchanged) --------------------------
add(T[19], ["An example of one rubric anchor set, for actionability. Each dimension has anchors like these, and the judge also receives each persona's deliverable specification."])

# ---- A5. Judge agreement ------------------------------------------------------------
s = new_slide("Title Only", "Judge agreement: the ordering holds, the effect size varies")
table(s, 0.42, 1.8, [5.6, 1.3, 1.3, 1.3, 1.3, 1.7],
      ["Second judge against the primary judge (n = 20)", "D", "C", "A", "R", "H flag"],
      [["Gemini, rank correlation", "0.89", "0.80", "0.89", "0.99", "100% agree"],
       ["Independent panel, rank correlation", "0.66", "0.40", "0.85", "0.90", "95% agree"],
       ["Independent panel, within one point", "90%", "60%", "90%", "85%", "n/a"]],
      size=12, row_h=0.44, aligns=["l", "c", "c", "c", "c", "c"])
box(s, 0.42, 3.95, 3.95, 1.6, CARD, [("+1.30", {"size": 36, "bold": True}), ("Tier C minus tier A, primary judge", {"size": 13})], margin=0.22)
box(s, 4.695, 3.95, 3.95, 1.6, CARD, [("+0.95", {"size": 36, "bold": True}), ("Tier C minus tier A, independent panel", {"size": 13})], margin=0.22)
box(s, 8.97, 3.95, 3.95, 1.6, NAVY, [("Report the effect as roughly 1.0 to 1.3 CPAS, not as one number", {"size": 14, "bold": True})], color=WHITE, margin=0.22)
caption(s, 0.42, 5.75, 12.5, "Independent panel: every item scored by a judge from a different family than its author. Self-preference was tested and not found (+2.44 against +2.55).", h=0.5)
add(s, ["The tier ordering survives every judge configuration, and agreement on the hallucination flag is 95 to 100%.",
        "The size of the effect is judge-dependent: +1.30 with the primary judge, +0.95 with an independent panel.",
        "The weakest agreement is on cascading impact: judges split on whether saying nothing about consequence scores 1 or 3.",
        "No human-agreement check yet. That is the first next step."])

# ---- A6. Sensitivity ----------------------------------------------------------------
s = new_slide("Title Only", "The conclusions do not depend on the penalty or the weights")
cd = CategoryChartData()
cd.categories = ["λ = 0", "λ = 1", "λ = 2", "λ = 3"]
order = sorted(ALL, key=lambda n: tier(n, "C"))
for n in order:
    c_rows = [r for r in ROWS[n] if r["tier"] == "C"]
    cd.add_series(n if n != "llama-3.1-8b" else "llama-3.1-8b (API)",
                  [round(st.mean(sum(W[k] * r[k] for k in W) - lam * r["H"] for r in c_rows), 2) for lam in (0, 1, 2, 3)])
gfl = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.42), Inches(1.8), Inches(7.9), Inches(4.4), cd)
ch = gfl.chart
style_chart(ch, size=10, legend=True)
ch.legend.position = XL_LEGEND_POSITION.RIGHT
style_axes(ch, 0, 5, 1, "0")
shades = [RGBColor(0xB8, 0xC4, 0xD9), RGBColor(0x9F, 0xAE, 0xC8), RGBColor(0x84, 0x96, 0xB0), RGBColor(0x6B, 0x80, 0xA2),
          RGBColor(0x52, 0x69, 0x92), RGBColor(0x38, 0x51, 0x7E), RGBColor(0x1E, 0x37, 0x65), MAGENTA]
for ser, c in zip(ch.plots[0].series, shades):
    ser.format.line.color.rgb = c
    ser.format.line.width = Pt(2)
    ser.smooth = False
    ser.marker.style, ser.marker.size = XL_MARKER_STYLE.CIRCLE, 5
    ser.marker.format.fill.solid()
    ser.marker.format.fill.fore_color.rgb = c
    ser.marker.format.line.color.rgb = c
box(s, 8.6, 1.9, 4.32, 1.9, CARD,
    [("Penalty λ", {"bold": True, "size": 14}),
     ("The model order is the same at λ = 0, 1, 2 and 3. The pre-registered value is 2.", {"size": 13})], margin=0.2)
box(s, 8.6, 4.0, 4.32, 2.1, CARD,
    [("Weights", {"bold": True, "size": 14}),
     ("Five alternative weightings were tested on the six-model run: model order and tier order unchanged, spread about 0.3.", {"size": 13})], margin=0.2)
add(s, ["Why λ = 2? It was fixed before any run. The chart shows the model order is the same for every λ from 0 to 3.",
        "λ changes how far apart the models sit, not their order. It matters most for the weakest models, which hallucinate most.",
        "The weights are near uniform and do little work: a plain mean would rank the explanations almost identically."])

# ---- A7. Hallucination separates models ---------------------------------------------
s = new_slide("Title Only", "What separates models is hallucination, not explanation quality")
short = [m[5] for m in MODELS]
order = sorted(range(len(MODELS)), key=lambda i: tier(MODELS[i][0], "C"))
cats = [short[i] for i in order]
names = [MODELS[i][0] for i in order]
column_chart(s, 0.42, 1.8, 7.3, 4.2, cats,
             [("Raw score (before penalty)", [round(raw_c(n), 2) for n in names]),
              ("CPAS (after penalty)", [round(tier(n, "C"), 2) for n in names])],
             [LIGHT, NAVY], vmax=5, major=1, title="Tier C score", label_size=8, size=9, gap=55, overlap=0)
column_chart(s, 7.9, 1.8, 5.02, 4.2, cats, [("Hallucination rate", [round(hrate(n)) for n in names])],
             [MID], vmax=50, major=10, numfmt="0", title="Tier C hallucination rate (%)", legend=False,
             label_size=9, size=9, gap=55)
caption(s, 0.42, 6.1, 12.5, "Raw scores span 3.02 to 4.04; hallucination spans 38% to 4%. The penalty, not the substance, opens the gap between models.")
add(s, ["Raw explanation quality is similar across models: 3.0 to 4.0.",
        "The hallucination rate is not: it falls from 38% to 4% in the same order.",
        "For the best open models the remaining gap to the closed model is mostly hallucination: raw 3.94 against 4.04, but 11% against 4%."])

# ---- A8. Paired tests ---------------------------------------------------------------
s = new_slide("Title Only", "Paired significance tests behind the model comparisons")
tests = [("qwen3-235b", "gpt-5.5", "August: best open model against the closed model", "Closed model clearly ahead"),
         ("qwen3.8-27b", "gpt-5.5", "November: best open model against the closed model", "Not resolvable"),
         ("qwen3-32b", "qwen3.8-27b", "Same vendor and size class, one generation apart", "Generational gain"),
         ("qwen3-235b", "qwen3.8-27b", "Nine times fewer parameters, newer release", "The smaller model wins"),
         ("deepseek-v4.1-flash", "qwen3.8-27b", "The two newest open models", "Indistinguishable"),
         ("llama-3.1-8b", "llama3.1:8b", "Same weights: API against local hosting", "Not significant")]
trows = []
for a, b, what, reading in tests:
    _, pv = paired(a, b)
    dlt = round(tier(b, "C"), 2) - round(tier(a, "C"), 2)   # as the displayed means subtract
    trows.append([what, f"{a}  to  {b}", f"{dlt:+.2f}", fmt_p(pv), reading])
table(s, 0.42, 1.8, [4.6, 3.4, 0.9, 1.0, 2.6],
      ["Comparison", "Models", "Mean Δ", "p", "Reading"], trows,
      size=11.5, row_h=0.5, aligns=["l", "l", "r", "r", "l"])
caption(s, 0.42, 5.4, 12.5, "Two-sided Wilcoxon signed-rank test on tier C CPAS, paired by scenario with the three personas averaged (n = 30).")
add(s, ["The unit is the scenario, n = 30: the three personas share one incident and one context, so 90 rows are not 90 independent observations.",
        "p = 0.063 for the November gap is a failure to detect a difference, not proof of parity.",
        "Local against API hosting of the same weights: the local run scores 0.21 higher, but that is not significant, so do not claim local hosting improves quality."])

# ---- A9. Per-model figures ----------------------------------------------------------
for i in sorted(range(len(MODELS)), key=lambda i: tier(MODELS[i][0], "C")):
    name, tag, rel, wts, host, _ = MODELS[i]
    s = new_slide("Title Only", f"Per-model results: {name} ({wts} weights, {host})")
    s.shapes.add_picture(str(FIG / "per_model" / f"model_{tag}.png"), Inches(0.42), Inches(1.95), width=Inches(12.5))
    caption(s, 0.42, 5.75, 12.5, f"Released {dt.date.fromisoformat(rel).strftime('%B %Y')}. Dotted line: the 3.0 usability threshold. 30 scenarios per bar.")
    add(s, [f"{name}: tier C CPAS {tier(name, 'C'):.2f}, hallucination {hrate(name):.0f}%.",
            "Left: CPAS by tier for each persona. Middle: the four rubric dimensions at tier C. Right: hallucination rate by persona."])

# ---- A10. Seven evaluation defects --------------------------------------------------
s = new_slide("Title Only", "Seven evaluation defects, caught and fixed before the paid runs")
table(s, 0.42, 1.8, [0.45, 3.55, 4.1, 4.4],
      ["#", "What was being graded", "What the explanation actually had", "Fix"],
      [["1", "Naming the correct attack class", "A binary detector: the class is never given", "Score grounding; an honest hedge counts"],
       ["2", "Consequence on no-attack scenarios", "No defined score for that case", "5 = states no impact, 1 = invents one"],
       ["3", "Actionability and role fit, one generic anchor", "Three different persona deliverables", "Judge receives each persona's specification"],
       ["4", "Which SHAP features drove the alert", "Features were never passed at tier C", "One evidence block shared by tiers B and C"],
       ["5", "The reporting clock", "Rule cut out of the context in 30 of 30", "Per-persona retrieval: present in 30 of 30"],
       ["6", "A reporting duty based on compromise", "Evidence shows only an attempt", "Answer key revised against CIP-008-6"],
       ["7", "Reportability of the asset", "The asset's CIP class was not in the context", "CIP class added to every device record"]],
      size=11.5, row_h=0.47, aligns=["c", "l", "l", "l"], bold_first=False)
box(s, 0.42, 5.62, 12.5, 0.5, NAVY, ["Rule: every graded expectation must trace to an input the explanation actually receives."],
    size=14, color=WHITE, bold=True, margin=0.2)
add(s, ["Each defect was a case of grading the explanation on something it could not have known.",
        "Two would have reversed the headline. Under the old answer key the 8B model scored 77% on the reporting clock and GPT-5.5 scored 43%; corrected, 7% and 67%.",
        "All seven were found with free checks before paying for a judging run, and all are fixed in the results shown."])

# ---- A11. Data sources (template slide 14, knowledge-base table corrected) ----------
s = T[13]
kb = [sh for sh in s.shapes if sh.has_table and sh.table.cell(0, 0).text_frame.text.strip() == "Priority"][0].table


def cell_set(cell, txt):
    set_para(cell.text_frame.paragraphs[0], txt)


fixes = {1: (None, None, "D, C"), 2: (None, None, "C"), 3: (None, None, "D, C"), 4: (None, None, "D"),
         5: (None, None, "A"), 6: ("Regulatory Compliance", "NERC CIP-008-6, NIST CSF", "R, A, D"),
         7: ("Incident Reports (planned, not authored)", None, "n/a")}
for r_i, vals in fixes.items():
    for c_i, v in zip((1, 2, 3), vals):
        if v is not None:
            cell_set(kb.cell(r_i, c_i), v)
last = kb._tbl.tr_lst[8]                       # 'ML Model Docs' is not in the knowledge base
last.getparent().remove(last)
add(s, ["Training data is a public IEC-104 / IEC 61850 dataset. Attack flows come from the testbed subnet, so scenarios pair real flow statistics with an authored target device.",
        "The knowledge base is synthetic, paraphrased from open standards. Six document types are authored; incident reports were planned and not written.",
        "CIP asset classes are authored, not cited: a real utility performs its own categorisation."])

# ---- A12. Limitations and cost ------------------------------------------------------
s = new_slide("Title Only", "Limitations and cost")
ds_h = max(hrate(n, persona="data_scientist") for n in ALL)
co_h = max(hrate(n, persona="regulator") for n in ALL)
table(s, 0.42, 1.8, [4.6, 7.9], ["Limitation", "Evidence"],
      [["Cascading impact (C) is capped", "The consequence is in neither the knowledge base nor the alert; C stays near 3 of 5 even at the ceiling."],
       ["Attack class is capped by the binary detector", "Named correctly in 4 to 5 of 25 attack scenarios at every capability level."],
       ["Hallucination is not comparable across personas", f"Data scientist at most {ds_h:.0f}% in any run; compliance officer up to {co_h:.0f}%."],
       ["No confident false positives on this testbed", "The no-attack stratum is one false positive and four true negatives."],
       ["API runs are not exactly reproducible", "OpenRouter routes across providers; only the local run is deterministic."],
       ["Scores are a lower bound", "All runs share a knowledge graph built by the 8B model."],
       ["Effect size depends on the judge", "Tier C minus tier A: +1.30 against +0.95 with an independent panel."],
       ["No human-agreement check yet", "Scoring sheets are built and not yet filled in."]],
      size=11.5, row_h=0.43, aligns=["l", "l"])
caption(s, 0.42, 5.75, 12.5, "Cost: 6,480 judge calls for $151.72 with the Batch API (about $19 per model); generation for the first six models $7.41.")
add(s, ["The two limits that matter most for the claims: no human validation yet, and the effect size depends on the judge.",
        "The cascading-impact cap has a concrete fix: pass the simulator's consequence into the context.",
        "Cost was modest: about 150 dollars of judging for the whole sweep."])

# ---- A13. IDS benchmark (template slide 18) -----------------------------------------
s = T[17]
set_para(s.shapes.title.text_frame.paragraphs[0], "IDS benchmark: detection is not the contribution")
add(s, ["Most classifiers separate attack from normal traffic almost perfectly on this dataset. That reflects a real-versus-simulated artefact spread across many features, not a single leak.",
        "This is why the project does not claim a better detector: the contribution starts after detection.",
        "The deployed detector is a binary RandomForest with balanced class weights."])

# ---- remove what a past recorded rehearsal left on the reused template slides --------
# Auto-advance timings would move the deck on by itself mid-talk, and the highlighter
# strokes were drawn over figures that have since been moved.
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
PML = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def strip_recording(slide):
    sld, removed = slide._element, []
    for el in list(sld):
        if el.tag in (PML + "transition", PML + "timing") or (
                el.tag == MC and el.find(".//" + PML + "transition") is not None):
            sld.remove(el)
            removed.append(el)
    tree = slide.shapes._spTree
    for el in list(tree):
        if el.tag == MC and el.find(".//" + PML + "contentPart") is not None:
            tree.remove(el)
            removed.append(el)
    from lxml import etree
    rest = etree.tostring(sld).decode()
    for el in removed:
        for sub in el.iter():
            for key in (REL + "id", REL + "embed"):
                rid = sub.get(key)
                if rid and f'"{rid}"' not in rest and rid in slide.part.rels:
                    slide.part.drop_rel(rid)
    return len(removed)


n_stripped = sum(strip_recording(sl) for sl in FINAL)
print("removed", n_stripped, "recorded timing / ink elements")

# =====================================================================================
# Final order: keep only the slides added above, in that order
# =====================================================================================
lst = prs.slides._sldIdLst
by_part = {prs.part.related_part(sid.rId): sid for sid in lst}
keep_ids = [by_part[sl.part] for sl in FINAL]
assert len(set(map(id, keep_ids))) == len(keep_ids), "a slide was added twice"
for sid in list(lst):
    lst.remove(sid)
for sid in keep_ids:
    lst.append(sid)
for part, sid in by_part.items():
    if sid not in keep_ids:
        prs.part.drop_rel(sid.rId)

prs.save(str(OUT))
print(f"wrote {OUT} ({len(FINAL)} slides)")
