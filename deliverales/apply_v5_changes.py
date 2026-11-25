"""Apply the requested changes to a deck and write a new file. IN is not modified.
Slides are found by title, not by number, so this can be re-run on a re-ordered deck.
usage: v5_changes.py IN.pptx OUT.pptx"""
import copy
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
assert src.resolve() != dst.resolve() and not dst.exists(), "OUT must be a new file"
prs = Presentation(str(src))
FIG6 = "/Users/metis/Github/XAI/docs/figures/fig6_release_vs_cpas.png"

NAVY, WHITE = RGBColor(0x1E, 0x37, 0x65), RGBColor(0xFF, 0xFF, 0xFF)
CARD, ROWALT, GREY = RGBColor(0xE8, 0xED, 0xF4), RGBColor(0xF2, 0xF4, 0xF8), RGBColor(0x5F, 0x6B, 0x7A)
MAGENTA = RGBColor(0xAB, 0x13, 0x68)
log = []


# ---------------------------------------------------------------- helpers
def title_of(s):
    return s.shapes.title.text_frame.text.strip() if s.shapes.title is not None else ""


def find(text):
    hits = [s for s in prs.slides if text in title_of(s)]
    if len(hits) != 1:
        raise SystemExit(f"expected one slide titled like {text!r}, found {len(hits)}")
    return hits[0]


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == 6:
            yield from walk(sh.shapes)
        else:
            yield sh


def sub(slide, old, new, notes=False):
    tfs = [slide.notes_slide.notes_text_frame] if notes else [sh.text_frame for sh in walk(slide.shapes) if sh.has_text_frame]
    for tf in tfs:
        for par in tf.paragraphs:
            for r in par.runs:
                if old in r.text:
                    r.text = r.text.replace(old, new)
                    return
    raise SystemExit(f"NOT FOUND on {title_of(slide)[:40]!r}{' (notes)' if notes else ''}: {old[:60]!r}")


def set_para(par, text):
    runs = par.runs
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def set_notes(slide, items):
    slide.notes_slide.notes_text_frame.text = "\n".join("- " + b for b in items)


def fill_tf(tf, paras, size=13, color=NAVY, bold=False, align=PP_ALIGN.LEFT, font=None):
    for i, item in enumerate(paras):
        txt, o = (item, {}) if isinstance(item, str) else item
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = o.get("align", align)
        if "after" in o:
            p.space_after = Pt(o["after"])
        r = p.add_run()
        r.text = txt
        f = r.font
        f.size = Pt(o.get("size", size))
        f.bold = o.get("bold", bold)
        f.color.rgb = o.get("color", color)
        if font:
            f.name = font
        if txt != txt.strip():
            r._r.t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def box(slide, x, y, w, h, fill, paras=None, shape=MSO_SHAPE.RECTANGLE, anchor=MSO_ANCHOR.MIDDLE, margin=0.16, mtop=0.05, **kw):
    sh = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    sh.shadow.inherit = False
    tf = sh.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = Inches(mtop)
    tf.margin_bottom = Inches(0.05)
    if paras:
        fill_tf(tf, paras, **kw)
    return sh


def text(slide, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP, **kw):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    fill_tf(tf, paras, **kw)
    return tb


def header_bar(slide, x, y, w, label):
    return box(slide, x, y, w, 0.36, NAVY, [label], size=13, color=WHITE, bold=True, margin=0.12)


def table(slide, x, y, col_w, header, rows, size=11, row_h=0.4, head_h=0.4, bold_first=True, highlight=()):
    gf = slide.shapes.add_table(len(rows) + 1, len(header), Inches(x), Inches(y), Inches(sum(col_w)), Inches(head_h + row_h * len(rows)))
    t = gf.table
    for j, wd in enumerate(col_w):
        t.columns[j].width = Inches(wd)
    t.rows[0].height = Inches(head_h)

    def put(cell, s, fill, color, bold):
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Inches(0.09)
        cell.margin_top = cell.margin_bottom = Inches(0.03)
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = s
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color

    for j, hd in enumerate(header):
        put(t.cell(0, j), hd, NAVY, WHITE, True)
    for i, row in enumerate(rows):
        t.rows[i + 1].height = Inches(row_h)
        hot = i in highlight
        for j, val in enumerate(row):
            put(t.cell(i + 1, j), val, MAGENTA if hot else (WHITE if i % 2 == 0 else ROWALT), WHITE if hot else NAVY,
                hot or (bold_first and j == 0))
    return gf


def _sldnum():
    for s in prs.slides:
        for sh in s.shapes:
            if sh.is_placeholder and sh.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER and sh.width > 0:
                return copy.deepcopy(sh._element)
    raise SystemExit("no slide-number placeholder to copy")


SLDNUM = _sldnum()
LAYOUT = {l.name: l for l in prs.slide_layouts}


def new_slide(title):
    s = prs.slides.add_slide(LAYOUT["Title Only"])
    t = s.shapes.title
    t.text = title
    t.left, t.top, t.width, t.height = Inches(0.42), Inches(0.48), Inches(12.5), Inches(1.08)
    for ph in list(s.placeholders):
        if ph.placeholder_format.idx != 0:
            ph._element.getparent().remove(ph._element)
    el = copy.deepcopy(SLDNUM)
    el.nvSpPr.cNvPr.set("id", str(max(sh.shape_id for sh in s.shapes) + 1))
    s.shapes._spTree.append(el)
    return s


def sld_id(slide):
    lst = prs.slides._sldIdLst
    return next(sid for sid in lst if prs.part.related_part(sid.rId) is slide.part)


def move(slide, index):
    lst = prs.slides._sldIdLst
    sid = sld_id(slide)
    lst.remove(sid)
    lst.insert(index, sid)


def move_after(slide, anchor):
    lst = prs.slides._sldIdLst
    sid = sld_id(slide)
    lst.remove(sid)
    lst.insert(list(lst).index(sld_id(anchor)) + 1, sid)


def delete(slide):
    sid = sld_id(slide)
    prs.slides._sldIdLst.remove(sid)
    prs.part.drop_rel(sid.rId)


# ================================================================ 1. one problem slide
ex = find("XAI explains the model, not the incident")
ps = find("Problem statement: XAI output lacks")
for sh in list(ex.shapes):
    if not sh.is_placeholder:
        sh._element.getparent().remove(sh._element)
ex.shapes.title.text_frame.text = "Problem statement: XAI explains the model, not the incident"
next(sh for sh in ex.shapes if sh.is_placeholder and sh.placeholder_format.idx == 13).text_frame.text = \
    "Explainable AI has advanced, but its output lacks the context of the incident and the grid"
X1, W1, X2, W2, X3, W3 = 0.42, 4.7, 5.42, 3.8, 9.52, 3.4
Y_HEAD, Y0, H = 2.3, 2.74, 2.98
header_bar(ex, X1, Y_HEAD, W1, "What IDS + XAI produce today")
code = ["INTRUSION ALERT", "prediction: attack", "confidence: 1.00", "destination: 10.0.0.3:2404",
        "top SHAP features (toward 'attack'):",
        "  Bwd IAT Min: value=0, SHAP=+0.063", "  Flow IAT Min: value=295, SHAP=+0.053",
        "  Packet Length Min: value=0, SHAP=+0.043", "  Packet Length Max: value=0, SHAP=+0.036",
        "  Bwd Packet Length Min: value=0, SHAP=+0.035"]
box(ex, X1, Y0, W1, H, ROWALT, code, margin=0.2, size=11, font="Courier New")
header_bar(ex, X2, Y_HEAD, W2, "What responders cannot answer")
qs = [("Operator", "Which device is this, and what do I do now?"),
      ("Data scientist", "What does the pattern mean, and what can it not prove?"),
      ("Compliance officer", "Is this reportable, and by when?")]
for i, (who, q) in enumerate(qs):
    box(ex, X2, Y0 + i * 1.02, W2, 0.94, CARD, [(who, {"bold": True, "size": 14}), (q, {"size": 12.5})], margin=0.16)
header_bar(ex, X3, Y_HEAD, W3, "What this project adds")
box(ex, X3, Y0, W3, H, NAVY,
    [("A context layer after any detector and any XAI method", {"bold": True, "size": 15, "after": 10}),
     ("Grounded in grid knowledge", {"after": 5}), ("One explanation per role", {"after": 5}),
     "A score for whether it helps"], color=WHITE, size=13.5, margin=0.2)
for gx in (X1 + W1, X2 + W2):
    a = ex.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(gx + 0.04), Inches(Y0 + H / 2 - 0.13), Inches(0.22), Inches(0.26))
    a.fill.solid()
    a.fill.fore_color.rgb = NAVY
    a.line.fill.background()
    a.shadow.inherit = False
text(ex, 0.42, Y0 + H + 0.18, 12.5, 0.3,
     ["Pipeline output for test scenario 25, the alert used in the demo: a real attack flow paired with an assigned target device."],
     size=10.5, color=GREY)
set_notes(ex, ["Explainable AI has had real investment. On the left is what a detector plus SHAP give you today, for one alert.",
               "It explains the model: which flow features pushed the prediction, in network terms. 10.0.0.3 is only an address.",
               "The middle is the problem: none of the three readers can answer their question from it. What is missing is context: the incident and the power-grid knowledge.",
               "On the right is what this project adds: a context layer placed after the detector and the XAI method, independent of both. It writes one grounded explanation per role, and comes with a score to measure whether it helps.",
               "The flow statistics are real attack traffic; the target device is assigned, because no attack in the capture is aimed at a real RTU.",
               "Design objectives, if asked: work with any detector and any XAI method; state no invented facts; need no external API; one explanation per role."])
move(ex, 1)        # the old problem-statement slide is deleted at the very end (see below)
log.append("problem slides merged into slide 2")

# ================================================================ 2. which model runs where
design = find("Experiment design")
mm = new_slide("Which model runs at each step")
table(mm, 0.42, 1.7, [2.75, 1.55, 5.3, 2.9], ["Step", "When", "Model or method", "In the experiment"],
      [["Knowledge base authoring", "Build", "LLM-assisted drafting (Claude) from extracted source text, checked by an automated gate", "Fixed"],
       ["Embedding", "Build and retrieval", "nomic-embed-text, 768 dimensions, local", "Fixed"],
       ["Entity and relation extraction", "Build", "llama3.1:8b, local; grid entities seeded from a table", "Fixed"],
       ["Intrusion detection (tier A)", "Per alert", "RandomForest, binary (not a language model)", "Fixed"],
       ["Attribution (tier B)", "Per alert", "SHAP TreeExplainer (not a language model)", "Fixed"],
       ["Device lookup", "Per alert", "Table join, no model", "Fixed"],
       ["Retrieval", "Per alert", "LightRAG hybrid, one query per persona, top 8, 9,000-character cap", "Fixed"],
       ["Contextualizer LLM (tier C)", "Per alert", "8 runs of 7 models, temperature 0", "The one variable"],
       ["Judge", "Evaluation", "claude-opus-5, 3 passes per output, median kept", "Fixed"],
       ["Scoring", "Evaluation", "CPAS arithmetic: weights 0.30 / 0.25 / 0.25 / 0.20, λ = 2.0", "Fixed"]],
      size=11, row_h=0.385, highlight=(7,))
text(mm, 0.42, 6.02, 12.5, 0.3, ["Scenarios: 30, stratified, the same for every run. Tiers A and B involve no language model."], size=10.5, color=GREY)
set_notes(mm, ["This is the whole chain, build time to scoring, and which model sits at each step.",
               "Two local models build the knowledge graph: nomic-embed-text for embeddings and llama3.1:8b for extracting entities and relations.",
               "Detection and attribution are classical machine learning, not language models. The device lookup uses no model at all.",
               "The highlighted row is the only thing that changes between runs: the contextualizer LLM.",
               "The judge is a different vendor from every contextualizer LLM, so no model grades its own family.",
               "Be open that the knowledge base was drafted with LLM assistance from extracted source text and then checked automatically."])
move_after(mm, design)
log.append("model-by-step slide added after experiment design")

# ================================================================ 3. result overview: volume
ov = find("Result overview")
cards = [sh for sh in ov.shapes if sh.has_text_frame and any(k in sh.text_frame.text for k in
         ("Adding SHAP", "Adding grid context", "where tier C beats tier A")) and sh.shape_type == 1]
assert len(cards) == 3, f"expected 3 overview cards, found {len(cards)}"
for c in cards:
    c.top, c.height = Inches(2.3), Inches(2.2)
    c.text_frame.margin_top = Inches(0.26)
for sh in list(ov.shapes):
    if sh.has_text_frame and sh.text_frame.text.startswith("CPAS: four dimensions"):
        sh._element.getparent().remove(sh._element)
    elif sh.has_text_frame and sh.text_frame.text.startswith("Feature attribution alone"):
        sh.top = Inches(4.62)
chips = [("270", "scored outputs per run: 30 scenarios × 3 personas × 3 tiers", CARD, NAVY),
         ("8", "runs across 7 models", CARD, NAVY),
         ("2,160", "scored outputs in total", CARD, NAVY),
         ("6,480", "judge calls: every output scored 3 times", NAVY, WHITE)]
cw = (12.5 - 3 * 0.2) / 4
text(ov, 0.42, 5.1, 6.0, 0.26, ["Experiment volume"], size=12, color=MAGENTA, bold=True)
for i, (num, lab, fill, col) in enumerate(chips):
    box(ov, 0.42 + i * (cw + 0.2), 5.4, cw, 0.86, fill, [(num, {"size": 20, "bold": True}), (lab, {"size": 10.5})], color=col, margin=0.16)
sub(ov, "This answers the problem slide:", "The volume behind these numbers: 270 scored outputs per run, eight runs, 2,160 outputs, each scored three times by the judge: 6,480 judge calls. This answers the problem slide:", notes=True)
log.append("result overview: experiment volume")

# ================================================================ 4. November chart + wording
nov = find("November:")
ch = next(sh for sh in nov.shapes if getattr(sh, "has_chart", False) and sh.has_chart).chart
ch.has_title = True
tf = ch.chart_title.text_frame
tf.text = "Tier C CPAS against model release date"
r = tf.paragraphs[0].runs[0]
r.font.size, r.font.bold, r.font.color.rgb = Pt(11), True, NAVY
ch.chart_title.include_in_layout = False
for axis, label in ((ch.value_axis, "Tier C CPAS"), (ch.category_axis, "Model release date")):
    axis.has_title = True
    atf = axis.axis_title.text_frame
    atf.text = label
    ar = atf.paragraphs[0].runs[0]
    ar.font.size, ar.font.bold, ar.font.color.rgb = Pt(10), False, NAVY
    axis.axis_title.include_in_layout = False
# The chart was written with the 1904 date system flag, under which its 1900-based serial
# numbers read four years late (Apr 2024 shown as Apr 2028). Use the 1900 system.
for el in ch._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}date1904"):
    el.set("val", "0")
sub(nov, "a gap of 0.19, no longer resolvable (p = 0.063). In August it was 0.66.",
    "the 0.19 gap is not statistically significant (p = 0.063). In August: 0.66.")
sub(nov, "The gap to the closed model is now 0.19 and no longer statistically resolvable. That is not proof of parity: it means this study cannot tell them apart.",
    "The gap to the closed model is now 0.19 and not statistically significant: p = 0.063 is above the usual 0.05 cutoff, so with 30 scenarios a gap this small could be chance. That is not proof the two are equal; it means this study cannot tell them apart.", notes=True)
tests = find("Paired significance tests")
t = next(sh for sh in tests.shapes if sh.has_table).table
done = 0
for row in t.rows:
    for cell in row.cells:
        if cell.text_frame.text.strip() == "Not resolvable":
            set_para(cell.text_frame.paragraphs[0], "Not significant")
            done += 1
assert done == 1
sub(find("Recap and reflections"), "Open weights are now within 0.19 of the closed model (p = 0.063)",
    "Open weights are now within 0.19 of the closed model, a gap that is not significant (p = 0.063)")
log.append("November chart titled; 'not resolvable' reworded")

sub(find("The compliance officer is the hardest persona"), "Across the eight models the compliance officer's", "Across the eight runs the compliance officer's")
sub(find("Recap and reflections"), "eight of eight models", "eight of eight runs", notes=True)

# The August table's tier C column was recoloured green by hand (red = tiers A and B, green =
# tier C). Make the legend say that, and finish the recolour: three C values still had red text.
aug = find("August:")
legend_old = "Green: mean CPAS at or above the 3.0 usability threshold. Red: below."
if any(legend_old in sh.text_frame.text for sh in aug.shapes if sh.has_text_frame):
    at = next(sh for sh in aug.shapes if sh.has_table).table
    A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    fills = set()
    for i in range(1, len(at.rows)):
        tcPr = at.cell(i, 3)._tc.tcPr
        f = tcPr.find(A_NS + "solidFill") if tcPr is not None else None
        fills.add(f[0].get("val") if f is not None and len(f) else None)
    if len(fills) == 1:                      # the whole C column shares one colour: the hand recolour
        for i in range(1, len(at.rows)):
            for r_ in at.cell(i, 3).text_frame.paragraphs[0].runs:
                r_.font.color.rgb = RGBColor(0x0D, 0x53, 0x4D)
        sub(aug, legend_old, "Red: tiers A and B, without context. Green: tier C, with context.")
        sub(nov, "Bold rows were added in November. Chart: tier C CPAS against weight-release date, one point per release",
            "Bold rows were added in November. Tier C cells are green at or above the 3.0 threshold, red below. Chart: one point per release")
        log.append("August table legend matched to the hand recolour")

# ================================================================ 5. the full release-date figure (appendix)
f6 = new_slide("Release date against tier C CPAS: the full figure")
f6.shapes.add_picture(FIG6, Inches(0.42), Inches(1.65), width=Inches(7.9))
box(f6, 8.62, 1.75, 4.3, 1.35, CARD, [("ρ = 0.82, p = 0.023", {"bold": True, "size": 16}),
                                       ("Spearman rank correlation over 7 releases; open-weight releases alone: ρ = 0.89, p = 0.019", {"size": 12})])
box(f6, 8.62, 3.25, 4.3, 1.35, CARD, [("One exception", {"bold": True, "size": 14}),
                                       ("llama-3.3-70b (Dec 2024) outscores the later qwen3-32b (Apr 2025) by 0.29.", {"size": 12})])
box(f6, 8.62, 4.75, 4.3, 1.35, NAVY, [("One point per release", {"bold": True, "size": 14}),
                                       ("The two llama-3.1-8b runs share one set of weights, so only one is plotted.", {"size": 12})], color=WHITE)
set_notes(f6, ["Newer releases score higher on this task: the rank correlation between release date and tier C CPAS is 0.82.",
               "It is an ordering claim on seven points, not a rate of improvement.",
               "The exception shows that release date predicts capability but does not determine it: size and vendor still matter."])
move_after(f6, tests)
log.append("full release-date figure added to the appendix")

# ================================================================ 6. Why LightRAG: arrange anything pasted there
lr = find("Why LightRAG")
pics = [sh for sh in lr.shapes if sh.shape_type == 13]
tabs = [sh for sh in lr.shapes if getattr(sh, "has_table", False) and sh.has_table]
if len(pics) + len(tabs) > 1:
    # Left half: the architecture figure over a 2 x 2 grid of cards. Right half: the pasted
    # comparison table, large enough to read.
    fig = max(pics, key=lambda p: p.width / p.height)            # the wide architecture figure
    ratio = fig.height / fig.width
    fig.left, fig.top, fig.width = Inches(0.42), Inches(1.75), Inches(5.78)
    fig.height = int(fig.width * ratio)
    for sh in lr.shapes:
        if sh.has_text_frame and "Source" in sh.text_frame.text and sh.shape_type == 17:
            sh.left, sh.top = Inches(0.42), fig.top + fig.height + Inches(0.03)
    cards16 = sorted([sh for sh in lr.shapes if sh.shape_type == 1 and sh.has_text_frame and sh.text_frame.text.strip()],
                     key=lambda s_: s_.top)
    for i, c in enumerate(cards16):
        c.left, c.top = Inches(0.42 + (i % 2) * 2.94), Inches(3.62 + (i // 2) * 1.32)
        c.width, c.height = Inches(2.84), Inches(1.22)
        c.text_frame.margin_left = c.text_frame.margin_right = Inches(0.12)
        for k, par in enumerate(c.text_frame.paragraphs):
            for r_ in par.runs:
                r_.font.size = Pt(12.5 if k == 0 else 11)
    y = Inches(1.75)
    for other in [p for p in pics if p is not fig] + tabs:
        if other.shape_type == 13:
            rr = other.height / other.width
            other.left, other.top, other.width = Inches(6.5), y, Inches(6.42)
            other.height = int(other.width * rr)
        else:
            other.left, other.top, other.width = Inches(6.5), y, Inches(6.42)
        y = other.top + other.height + Inches(0.12)
    text(lr, 6.5, y / 914400, 6.42, 0.62,
         ["Reported by the LightRAG authors on their four benchmark datasets: LightRAG is preferred over NaiveRAG, RQ-RAG and HyDE in every category, and over GraphRAG in most."],
         size=11.5)
    text(lr, 6.5, y / 914400 + 0.64, 6.42, 0.26,
         ["Source: Guo et al., LightRAG (arXiv:2410.05779), Table 1. These are their results, not measured in this project."],
         size=10, color=GREY)
    sub(lr, "Be direct about the limit:", "The table on the right is from the LightRAG paper: win rates against four other retrieval methods on the authors' own datasets, not on ours. Be direct about the limit:", notes=True)
    log.append("Why LightRAG: figure, cards and the pasted comparison table rearranged")
else:
    log.append("Why LightRAG: no pasted comparison found in this file, slide left as is")

# ================================================================ 7. data sources, re-checked
ds = find("Data sources")
for sh in ds.shapes:
    if not (getattr(sh, "has_table", False) and sh.has_table):
        continue
    tb = sh.table
    head = tb.cell(0, 0).text_frame.text.strip()
    if head == "Dataset":
        set_para(tb.cell(1, 0).text_frame.paragraphs[0], "SANDI-2024 substation intrusion dataset (Gutiérrez Mlot et al., Data in Brief, 2024)")
        set_para(tb.cell(1, 1).text_frame.paragraphs[0], "IEC-104 captures (its IEC 61850 captures are not used)")
        ref_run = tb.cell(1, 1).text_frame.paragraphs[0].runs[0]._r          # the table's own text style
        run0 = tb.cell(1, 0).text_frame.paragraphs[0].runs[0]._r
        if ref_run.rPr is not None:
            if run0.rPr is not None:
                run0.remove(run0.rPr)
            run0.insert(0, copy.deepcopy(ref_run.rPr))
        set_para(tb.cell(1, 2).text_frame.paragraphs[0], "DoS, packet flooding, fuzzing, IEC-104 starvation, MITM, NTP DDoS, port scanning; plus attack-free traffic from a real substation")
        log.append("data sources: dataset row")
    if head == "Priority":
        for r_i in range(1, len(tb.rows)):
            if "Incident Reports" in tb.cell(r_i, 1).text_frame.text:
                set_para(tb.cell(r_i, 2).text_frame.paragraphs[0], "None: not written")
                log.append("data sources: incident reports reference")
sub(ds, "All knowledge base content is synthetic, generated from open standards and public references only.",
    "All knowledge base content is synthetic: generated or paraphrased from open standards and public references, drafted with LLM assistance and checked by an automated gate.")
for sh in ds.shapes:
    if sh.has_text_frame and sh.text_frame.text.startswith("All knowledge base content"):
        sh.top = Inches(6.0)
set_notes(ds, ["Training data is SANDI-2024, a public dataset. This project uses its IEC-104 captures only: eight files, seven attack types plus attack-free traffic.",
               "The attack-free traffic is a real substation capture; the attacks were simulated in a lab. Scenarios therefore pair real attack-flow statistics with an assigned target device.",
               "Six document types are in the knowledge base, each paraphrased from the public source listed. The grid topology is generated from pandapower's IEEE 14-bus case, not written by hand.",
               "The knowledge base was drafted with LLM assistance from extracted source text and checked by an automated consistency gate. Incident reports were planned and not written.",
               "CIP asset classes are assigned by me, not cited: a real utility performs its own categorisation."])

# ================================================================ 8. related work: venues as published
rw = find("Research trends")
tb = next(sh for sh in rw.shapes if sh.has_table).table
fixes = {"Cyber threat intelligence for smart grids": (None, "Int. Journal of Engineering Business Management (2025)", None),
         "Artificial Intelligence and Physics-Based": (None, "IEEE Access (2025)", None),
         "Natural Language Processing (NLP)-Based": ("Natural Language Processing (NLP)-Based Frameworks for Cyber Threat Intelligence and Early Prediction of Cyberattacks in Industry 4.0",
                                                     "Applied Sciences, MDPI (2026)",
                                                     "Systematic review (2015 to 2025): transformer models, knowledge-graph reasoning and social-media mining increasingly turn unstructured text into threat intelligence."),
         "CyKG-RAG": (None, "RAGE-KG workshop at ISWC (2024)", None),
         "Explainable AI-Based Intrusion Detection": (None, "Information, MDPI (2025)", None),
         "Generative AI for Power Grid Operations": (None, "NREL technical report (2024)", None)}
n_fix = 0
for r_i in range(1, len(tb.rows)):
    title = tb.cell(r_i, 0).text_frame.text.strip()
    for key, (new_title, venue, results) in fixes.items():
        if title.startswith(key):
            if new_title:
                set_para(tb.cell(r_i, 0).text_frame.paragraphs[0], new_title)
            set_para(tb.cell(r_i, 2).text_frame.paragraphs[0], venue)
            if results:
                set_para(tb.cell(r_i, 3).text_frame.paragraphs[0], results)
            n_fix += 1
assert n_fix == 6, f"related work: matched {n_fix} of 6 rows"
log.append("related work: six venues corrected")

# Deleting a slide before adding new ones makes python-pptx reuse a part name that is still
# taken, which corrupts the file. So the superseded slide goes last.
delete(ps)
prs.save(str(dst))
print("\n".join("  - " + x for x in log))
print("slides:", len(prs.slides._sldIdLst), "| wrote", dst)
