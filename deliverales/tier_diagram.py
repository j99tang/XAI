"""Redraw the three-tier diagram (slide 4) with text large enough to project.

The example is scenario 25 (an alert to 10.0.0.3, RTU-2 at Bus 4) with the qwen3.8-27b
explanations: the same alert and outputs as the demo video (scripts/make_demo_data.py).

The template's diagram used 4.5-8.5 pt text. This redraws it across the full slide
width in the same colours and card styles, with 8-12 pt text, keeping the hand-edited
structure: tier A, tier B, and ONE tier C panel holding the knowledge base, the
retrieved context, the personas and their outputs.

    conda run -n xai python deliverales/tier_diagram.py IN.pptx OUT.pptx

Finds the slide holding the diagram (its shapes are named "Diagram ..."), removes
those shapes and draws the new ones. Nothing else in the deck is touched, and IN is
never modified: PowerPoint keeps a deck open while you edit it, and writing to an open
file loses one side's changes.
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

rgb = RGBColor.from_string
# colours taken from the template's own diagram shapes
NAVY, WHITE = rgb("1F3864"), rgb("FFFFFF")
PANEL, PANEL_LN = rgb("EDF1F7"), rgb("C3CDE0")
HEAD_GREY = rgb("8496B0")
CARD_LN = rgb("B8C4D9")
TILE, TILE_LN = rgb("EEF2F8"), rgb("C0CCE0")
ACCENT = rgb("5B7DB1")
ARROW = rgb("A6B4CC")
MUTE = rgb("44546A")
RED, RED_LN, RED_TINT = rgb("C0392B"), rgb("9C2E20"), rgb("FDEDEC")
BLUE = rgb("2E75B6")
GREEN, GREEN_TINT = rgb("2E7D32"), rgb("F1F7F1")
WARN = rgb("FFD966")

RR, RECT = MSO_SHAPE.ROUNDED_RECTANGLE, MSO_SHAPE.RECTANGLE
CENTER, RIGHT, LEFT = PP_ALIGN.CENTER, PP_ALIGN.RIGHT, PP_ALIGN.LEFT
TOP_ANCHOR = MSO_ANCHOR.TOP

LEFT_EDGE, RIGHT_EDGE = 0.42, 12.92      # the template's content margins
TOP, BOTTOM = 1.40, 6.36                 # below the title, above the logo
GAP = 0.22


class Draw:
    """Adds shapes named "Diagram N", so a later run can find and replace them."""

    def __init__(self, slide):
        self.s, self.n = slide, 0

    def _name(self, sh):
        self.n += 1
        sh.name = f"Diagram {self.n}"
        return sh

    def shape(self, kind, x, y, w, h, fill=None, line=None, lw=0.75, radius=None):
        sh = self._name(self.s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h)))
        if fill is None:
            sh.fill.background()
        else:
            sh.fill.solid()
            sh.fill.fore_color.rgb = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line
            sh.line.width = Pt(lw)
        sh.shadow.inherit = False
        if radius is not None:                       # corner radius in inches
            sh.adjustments[0] = min(0.5, radius / min(w, h))
        return sh

    def write(self, sh, paras, size=9, color=NAVY, bold=False, align=LEFT,
              anchor=MSO_ANCHOR.MIDDLE, mx=0.08, my=0.04, wrap=True):
        """paras: list of str or (str, {size, bold, italic, color, align, after})."""
        tf = sh.text_frame
        tf.word_wrap = wrap
        tf.margin_left = tf.margin_right = Inches(mx)
        tf.margin_top = tf.margin_bottom = Inches(my)
        tf.vertical_anchor = anchor
        for i, item in enumerate(paras):
            txt, o = (item, {}) if isinstance(item, str) else item
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = o.get("align", align)
            if "after" in o:
                p.space_after = Pt(o["after"])
            r = p.add_run()
            r.text = txt
            f = r.font
            f.name = "Arial"
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.italic = o.get("italic", False)
            f.color.rgb = o.get("color", color)
        return sh

    def label(self, x, y, w, h, paras, **kw):
        tb = self._name(self.s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)))
        return self.write(tb, paras, **kw)


def draw(slide):
    d = Draw(slide)
    ax, aw = LEFT_EDGE, 1.80
    bx, bw = ax + aw + GAP, 2.25      # wide enough for the longest feature name
    cx = bx + bw + GAP
    cw = RIGHT_EDGE - cx
    height = BOTTOM - TOP
    sub_y = TOP + 0.44                    # the line under each tier header
    y0 = 2.46                             # top of the card rows

    # ---- panels and headers: grey for existing practice, navy for this work ----------
    for x, w, head, new in [(ax, aw, "TIER A", False), (bx, bw, "TIER B", False),
                            (cx, cw, "TIER C: CONTEXTUALIZER (THIS WORK)", True)]:
        d.shape(RR, x, TOP, w, height, WHITE if new else PANEL, NAVY if new else PANEL_LN,
                1.75 if new else 0.75, radius=0.08)
        d.write(d.shape(RR, x, TOP, w, 0.38, NAVY if new else HEAD_GREY, radius=0.08),
                [head], size=12, color=WHITE, bold=True, align=CENTER)
    d.label(ax, sub_y, aw, 0.28, ["Intrusion detection"], size=10, align=CENTER)
    d.label(bx, sub_y, bw, 0.28, ["XAI attribution"], size=10, align=CENTER)
    for gx in (ax + aw, bx + bw):
        for y in (sub_y + 0.06, 4.2):
            d.shape(MSO_SHAPE.RIGHT_ARROW, gx + (GAP - 0.16) / 2, y, 0.16, 0.16, NAVY)

    # ---- tier A: the detector ---------------------------------------------------------
    kx, kw = ax + 0.12, aw - 0.24
    d.write(d.shape(RR, kx, y0, kw, 1.30, WHITE, CARD_LN, radius=0.06),
            [("Network flow", {"size": 11, "bold": True, "after": 3}),
             "IEC-104 traffic", "to 10.0.0.3:2404", "78 flow features"], size=10, align=CENTER)
    d.shape(MSO_SHAPE.DOWN_ARROW, ax + aw / 2 - 0.12, 3.92, 0.24, 0.62, ARROW)
    d.write(d.shape(RR, kx, 4.70, kw, 1.38, WHITE, CARD_LN, radius=0.06),
            [("Binary IDS", {"size": 11, "bold": True, "align": CENTER, "after": 4}),
             ("✓ attack", {"bold": True}), "RandomForest", "Confidence: 1.00"], size=10, mx=0.16)

    # ---- tier B: SHAP attribution -----------------------------------------------------
    kx, kw = bx + 0.12, bw - 0.24
    d.shape(RR, kx, y0, kw, 2.14, WHITE, CARD_LN, radius=0.06)
    d.label(kx, y0 + 0.08, kw, 0.28, ["SHAP attribution"], size=11, bold=True, align=CENTER)
    feats = ["Bwd IAT Min", "Flow IAT Min", "Packet Length Min", "Packet Length Max", "Bwd Packet Length Min"]
    vals = ["+0.063", "+0.053", "+0.043", "+0.036", "+0.035"]
    row = {"after": 6}
    d.label(kx + 0.12, y0 + 0.50, 1.36, 0.24, ["Feature"], size=9, bold=True, mx=0)
    d.label(kx + kw - 0.64, y0 + 0.50, 0.52, 0.24, ["SHAP"], size=9, bold=True, align=RIGHT, mx=0)
    d.label(kx + 0.12, y0 + 0.82, 1.36, 1.25, [(f, row) for f in feats], size=9, anchor=TOP_ANCHOR, mx=0, wrap=False)
    d.label(kx + kw - 0.64, y0 + 0.82, 0.52, 1.25, [(v, row) for v in vals], size=9, anchor=TOP_ANCHOR,
            align=RIGHT, mx=0)
    d.shape(RR, kx, 4.84, kw, 1.00, RED, RED_LN, radius=0.06)
    d.shape(MSO_SHAPE.ISOSCELES_TRIANGLE, kx + 0.14, 4.84 + 0.40, 0.22, 0.20, WARN)
    d.label(kx + 0.46, 4.84, kw - 0.52, 1.00,
            [("Context-blind:", {"bold": True}), "no device", "no consequence", "no next step"],
            size=9, color=WHITE, mx=0.02)

    # ---- tier C: knowledge base | retrieved context | personas -> outputs -------------
    lx, lw_ = cx + 0.12, 1.88
    rx, rw = lx + lw_ + 0.20, 1.88
    px, pw = rx + rw + 0.27, 1.55
    ox = px + pw + 0.32
    ow = cx + cw - 0.12 - ox
    d.label(lx, sub_y, rx + rw - lx, 0.28, ["Knowledge graph built with LightRAG"], size=10, align=CENTER)
    d.label(px - 0.12, sub_y, pw + 0.24, 0.28, ["Per-persona retrieval"], size=10, align=CENTER)
    d.label(ox - 0.06, sub_y, ow + 0.12, 0.28, ["Role-specific output"], size=10, align=CENTER)
    lab_y = y0 - 0.31
    d.label(lx, lab_y, lw_, 0.26, ["Knowledge base"], size=10, bold=True, align=CENTER)
    d.label(rx, lab_y, rw, 0.26, ["Context for the LLM"], size=10, bold=True, align=CENTER)
    d.shape(RECT, lx + lw_ + 0.095, lab_y, 0.01, BOTTOM - 0.16 - lab_y, PANEL_LN)

    tw, th, tg = (lw_ - 0.08) / 2, 0.74, 0.07
    docs = [("Grid", "Topology"), ("Physics", "Reference"), ("Attack", "Taxonomy"),
            ("Feature", "Dictionary"), ("Operator", "Playbooks"), ("Regulatory", "Compliance")]
    for i, (a, b) in enumerate(docs):
        tx, ty = lx + (i % 2) * (tw + 0.08), y0 + (i // 2) * (th + tg)
        d.shape(RR, tx, ty, tw, th, TILE, TILE_LN, radius=0.06)
        ix, iy = tx + tw / 2 - 0.085, ty + 0.08
        d.shape(RECT, ix, iy, 0.17, 0.21, WHITE, ACCENT)
        for k in (0.07, 0.12):
            d.shape(RECT, ix + 0.035, iy + k, 0.10, 0.012, ACCENT)
        d.label(tx, ty + 0.32, tw, 0.40, [a, b], size=9, bold=True, align=CENTER, anchor=TOP_ANCHOR, mx=0.02, my=0)

    for j, (a, b) in enumerate([("10.0.0.3", "RTU-2"), ("RTU-2", "Bus 4, ZONE-C"), ("RTU-2", "5 breakers")]):
        gy = 5.00 + j * 0.30
        wa, wb, between = 0.66, 0.94, 0.28            # equal widths, so the arrows line up
        gx = lx + (lw_ - (wa + wb + between)) / 2
        d.write(d.shape(RR, gx, gy, wa, 0.23, WHITE, ACCENT, radius=0.115), [a], size=8, align=CENTER, mx=0.02, my=0)
        d.shape(MSO_SHAPE.RIGHT_ARROW, gx + wa + 0.05, gy + 0.075, 0.18, 0.08, HEAD_GREY)
        d.write(d.shape(RR, gx + wa + between, gy, wb, 0.23, WHITE, ACCENT, radius=0.115), [b], size=8,
                align=CENTER, mx=0.02, my=0)
    d.label(lx, 5.93, lw_, 0.22, [("Entity-relationship graph", {"italic": True})], size=8, color=MUTE, align=CENTER)

    # Each card is checked against docs/demo/contexts/scenario_25_*.txt. The first is the
    # deterministic device lookup that heads every context block, not a graph retrieval.
    context = [("Device lookup (table join)", ["10.0.0.3 = RTU-2 at Bus 4;", "controls BR-2-4, BR-3-4,", "BR-4-5, BR-4-7, BR-4-9"]),
               ("Attack taxonomy", "Small packets indicate a flood or scanning attack"),
               ("Feature dictionary", "Control traffic usually carries zero bytes"),
               ("Compliance (CIP-008-6)", "Attempted compromise: notify by end of next calendar day")]
    ch, cg = 0.86, 0.09
    for i, (title, body) in enumerate(context):
        d.write(d.shape(RR, rx, y0 + i * (ch + cg), rw, ch, WHITE, TILE_LN, radius=0.06),
                [(title, {"bold": True, "color": ACCENT, "after": 2})]
                + (body if isinstance(body, list) else [body]), size=8.5, mx=0.1)

    roles = [
        ("Operator", "Playbook, breakers, manual control, physical risk", RED, RED_TINT, "OPERATOR ACTION",
         ["RTU-2 at Bus 4 affected", "Risk: lose view/control", "No commands via RTU-2",
          "Check BR-2-4 to BR-4-9", "Check RTU-2 status"]),
        ("Data scientist", "Feature meaning, attack signature, limits of evidence", BLUE, WHITE, "MODEL REVIEW",
         ["Confidence 1.00, binary", "Zero-length packets", "Flood/scan/signalling",
          "Flow statistics: no proof"]),
        ("Compliance officer", "Reportability, reporting clock, who to notify", GREEN, GREEN_TINT,
         "COMPLIANCE ASSESSMENT",
         ["RTU-2: BES Cyber Asset", "Attempted compromise", "Report: next calendar day", "Notify E-ISAC"]),
    ]
    oh, og, ph = 1.18, 0.12, 1.05
    for i, (who, needs, col, tint, head, lines) in enumerate(roles):
        oy = y0 + i * (oh + og)
        mid = oy + oh / 2
        py = mid - ph / 2
        d.shape(RR, px, py, pw, ph, WHITE, CARD_LN, radius=0.06)
        d.shape(RECT, px, py + 0.04, 0.06, ph - 0.08, col)          # the role's colour, as in the template
        d.label(px + 0.10, py, pw - 0.12, ph, [(who, {"size": 10, "bold": True, "after": 3}), needs],
                size=8.5, mx=0.04)
        d.shape(MSO_SHAPE.RIGHT_ARROW, px + pw + 0.08, mid - 0.08, 0.16, 0.16, NAVY)
        d.write(d.shape(RR, ox, oy, ow, oh, tint, col, 1.25, radius=0.06),
                [(head, {"size": 9, "bold": True, "color": col, "after": 3})] + lines, size=8.5, mx=0.1)
    return d.n


def clear(slide):
    """Remove an existing diagram's shapes from a slide; returns how many were removed."""
    old = [sh for sh in slide.shapes if sh.name.startswith("Diagram ")]
    for sh in old:
        sh._element.getparent().remove(sh._element)
    return len(old)


def redraw(src: Path, dst: Path) -> None:
    if src.resolve() == dst.resolve():
        sys.exit("OUT must differ from IN: the input deck is never modified")
    if dst.exists():
        sys.exit(f"{dst} already exists; choose another name or move it first")
    try:
        prs = Presentation(str(src))
    except Exception as err:                       # corrupt or locked file
        sys.exit(f"cannot open {src}: {err}")
    for number, slide in enumerate(prs.slides, 1):
        if sum(sh.name.startswith("Diagram ") for sh in slide.shapes) >= 20:
            removed = clear(slide)
            added = draw(slide)
            prs.save(str(dst))
            print(f"slide {number}: replaced {removed} shapes with {added}; wrote {dst}")
            return
    sys.exit("no slide with the tier diagram was found (shapes named 'Diagram ...')")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    redraw(Path(sys.argv[1]), Path(sys.argv[2]))
