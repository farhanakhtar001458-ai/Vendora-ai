# -*- coding: utf-8 -*-
"""ReportLab building blocks: fonts, styles, badges, charts, tables."""
import os
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Flowable, Paragraph, Spacer, Table, TableStyle,
                                KeepTogether)
from reportlab.graphics.shapes import String, Rect, Drawing as GDrawing

# ---------------------------------------------------------------- fonts
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
pdfmetrics.registerFont(TTFont("DVS", os.path.join(FONT_DIR, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVS-B", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVS-I", os.path.join(FONT_DIR, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVS-BI", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFontFamily("DVS", normal="DVS", bold="DVS-B", italic="DVS-I", boldItalic="DVS-BI")

# ---------------------------------------------------------------- palette
NAVY = colors.HexColor("#0F2044")
BLUE = colors.HexColor("#1D4ED8")
SKY = colors.HexColor("#E8F0FE")
INK = colors.HexColor("#101828")
GREY = colors.HexColor("#475467")
LINE = colors.HexColor("#D0D5DD")
BG = colors.HexColor("#F8FAFC")
SURESHOT_BG = colors.HexColor("#FEE4E2"); SURESHOT_TX = colors.HexColor("#912018")
HIGH_BG = colors.HexColor("#FFEAD5");     HIGH_TX = colors.HexColor("#9A3412")
MED_BG = colors.HexColor("#FEF0C7");      MED_TX = colors.HexColor("#854D0E")
LOW_BG = colors.HexColor("#EAECF0");      LOW_TX = colors.HexColor("#344054")
GREEN = colors.HexColor("#067647")
UNIT_COLORS = [colors.HexColor("#1D4ED8"), colors.HexColor("#0E9384"),
               colors.HexColor("#B54708"), colors.HexColor("#6941C6"),
               colors.HexColor("#C11574")]

LEVEL_STYLE = {
    "SURESHOT": (SURESHOT_BG, SURESHOT_TX),
    "HIGH": (HIGH_BG, HIGH_TX),
    "MEDIUM": (MED_BG, MED_TX),
    "LOW": (LOW_BG, LOW_TX),
}

# ---------------------------------------------------------------- styles
_ss = getSampleStyleSheet()
S = {}
S["body"] = ParagraphStyle("body", fontName="DVS", fontSize=9.2, leading=12.6, textColor=INK, spaceAfter=3)
S["body_b"] = ParagraphStyle("body_b", parent=S["body"], fontName="DVS-B")
S["small"] = ParagraphStyle("small", parent=S["body"], fontSize=7.6, leading=10, textColor=GREY)
S["tiny"] = ParagraphStyle("tiny", parent=S["body"], fontSize=6.6, leading=8.6, textColor=GREY)
S["h1"] = ParagraphStyle("h1", fontName="DVS-B", fontSize=25, leading=30, textColor=colors.white)
S["h1sub"] = ParagraphStyle("h1sub", fontName="DVS", fontSize=12, leading=17, textColor=colors.HexColor("#C7D7FE"))
S["h2"] = ParagraphStyle("h2", fontName="DVS-B", fontSize=15.5, leading=19, textColor=NAVY, spaceBefore=6, spaceAfter=4)
S["h3"] = ParagraphStyle("h3", fontName="DVS-B", fontSize=11.2, leading=14.4, textColor=NAVY, spaceBefore=7, spaceAfter=3)
S["h4"] = ParagraphStyle("h4", fontName="DVS-B", fontSize=9.6, leading=12.4, textColor=colors.HexColor("#1D2939"), spaceBefore=5, spaceAfter=2)
S["cell"] = ParagraphStyle("cell", fontName="DVS", fontSize=7.7, leading=9.9, textColor=INK)
S["cell_b"] = ParagraphStyle("cell_b", parent=S["cell"], fontName="DVS-B")
S["cell_c"] = ParagraphStyle("cell_c", parent=S["cell"], alignment=1)
S["cell_cb"] = ParagraphStyle("cell_cb", parent=S["cell"], fontName="DVS-B", alignment=1)
S["th"] = ParagraphStyle("th", fontName="DVS-B", fontSize=7.8, leading=9.8, textColor=colors.white)
S["th_c"] = ParagraphStyle("th_c", parent=S["th"], alignment=1)
S["q"] = ParagraphStyle("q", fontName="DVS", fontSize=8.6, leading=11.8, textColor=INK, leftIndent=10, firstLineIndent=-10, spaceAfter=2.5)
S["qsub"] = ParagraphStyle("qsub", parent=S["q"], leftIndent=20, firstLineIndent=0, textColor=colors.HexColor("#1D2939"))
S["li"] = ParagraphStyle("li", parent=S["body"], leftIndent=12, bulletIndent=2, spaceAfter=2)
S["toc1"] = ParagraphStyle("toc1", fontName="DVS-B", fontSize=10, leading=16, textColor=NAVY)
S["toc2"] = ParagraphStyle("toc2", fontName="DVS", fontSize=8.8, leading=13, textColor=INK, leftIndent=12)


def P(txt, style="body"):
    return Paragraph(txt, S[style] if isinstance(style, str) else style)


def badge(level, pct=None, w=None):
    bg, tx = LEVEL_STYLE.get(level, LEVEL_STYLE["LOW"])
    label = {"SURESHOT": "SURE-SHOT", "HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}[level]
    txt = f"{pct*100:.0f}%" if pct is not None else label
    t = Table([[Paragraph(f'<font color="{tx.hexval().replace("0x", "#")}"><b>{txt}</b></font>',
                          ParagraphStyle("bd", fontName="DVS-B", fontSize=7.2, leading=9.4, alignment=1))]],
              colWidths=[w or 48], rowHeights=[12])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg),
                           ("BOX", (0, 0), (-1, -1), 0.4, bg),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 1),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return t


class HRule(Flowable):
    def __init__(self, width, thickness=0.7, color=LINE, space=4):
        super().__init__()
        self.width, self.t, self.c, self.space = width, thickness, color, space

    def wrap(self, aw, ah):
        return self.width, self.t + self.space * 2

    def draw(self):
        self.canv.setStrokeColor(self.c)
        self.canv.setLineWidth(self.t)
        self.canv.line(0, self.space, self.width, self.space)


class SectionBanner(Flowable):
    """Full-width coloured banner used as section header (H2 anchor for TOC)."""
    def __init__(self, text, subtitle="", width=515, color=NAVY, height=30):
        super().__init__()
        self.text, self.sub, self.w, self.color = text, subtitle, width, color
        self.h = height + (10 if subtitle else 0)

    def wrap(self, aw, ah):
        return self.w, self.h + 6

    def draw(self):
        c = self.canv
        c.setFillColor(self.color)
        c.roundRect(0, 6, self.w, self.h, 3, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("DVS-B", 12)
        c.drawString(9, 6 + self.h - 16, self.text)
        if self.sub:
            c.setFont("DVS", 7.6)
            c.setFillColor(colors.HexColor("#C7D7FE"))
            c.drawString(9, 11, self.sub)


def unit_bar_chart(units, width=515, bar_h=13, gap=5):
    """Horizontal bars: unit weightage %."""
    rows = []
    for i, u in enumerate(units):
        rows.append((u["unit"], u["share"], UNIT_COLORS[i % len(UNIT_COLORS)],
                     f"{u['share']*100:.0f}% unit strength  ·  top {u['top'][0]['p']*100:.0f}%"))
    W, H = width, len(rows) * (bar_h + gap) + 8
    d = Drawing(W, H)
    lab_w, note_w = 26, 96
    span = W - lab_w - note_w
    maxv = max(0.01, max(r[1] for r in rows))
    for i, (u, share, col, note) in enumerate(rows):
        y = H - (i + 1) * (bar_h + gap) + 2
        d.add(String(0, y + 3.5, u, fontName="DVS-B", fontSize=8, fillColor=NAVY))
        w = max(2, (share / maxv) * (span - 4))
        d.add(Rect(lab_w, y, w, bar_h, fillColor=col, strokeColor=None))
        d.add(String(lab_w + w + 4, y + 3.5, note, fontName="DVS", fontSize=7.2, fillColor=GREY))
    return d


class Drawing(Flowable):
    def __init__(self, w, h):
        super().__init__()
        self.width, self.height = w, h
        self.items = []

    def add(self, x):
        self.items.append(x)
        return self

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        g = GDrawing(self.width, self.height)
        for it in self.items:
            g.add(it)
        g.drawOn(self.canv, 0, 0)


def pattern_bar_chart(data, width=515, bar_h=12, gap=6):
    H = len(data) * (bar_h + gap) + 6
    d = Drawing(width, H)
    maxv = max(v for _, v, _ in data)
    lab, bar_span = 165, 62
    for i, (label, val, note) in enumerate(data):
        y = H - (i + 1) * (bar_h + gap) + 2
        d.add(String(0, y + 3.2, label, fontName="DVS", fontSize=6.8, fillColor=INK))
        w = max(2, (val / maxv) * bar_span)
        d.add(Rect(lab, y, w, bar_h, fillColor=BLUE, strokeColor=None))
        d.add(String(lab + w + 5, y + 3.2, note, fontName="DVS-B", fontSize=7.2, fillColor=GREY))
    return d


def callout(title, lines, width=515, bg=SKY, border=BLUE, icon="IS BAAR KA PREDICTION"):
    inner = [[Paragraph(f'<b>{title}</b>', ParagraphStyle("ct", fontName="DVS-B", fontSize=9, leading=12, textColor=NAVY))]]
    for ln in lines:
        inner.append([Paragraph(ln, ParagraphStyle("cl", fontName="DVS", fontSize=8.2, leading=11.2, textColor=INK))])
    t = Table(inner, colWidths=[width - 24])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("BOX", (0, 0), (-1, -1), 0.5, border),
        ("LINEBEFORE", (0, 0), (0, -1), 2.4, border),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def styled_table(header, rows, col_widths, header_bg=NAVY, zebra=True, align_center_cols=()):
    data = [[P(h, "th_c" if i in align_center_cols else "th") for i, h in enumerate(header)]] + rows
    t = Table(data, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
    ]
    if zebra:
        for r in range(1, len(data)):
            if r % 2 == 0:
                style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F4F7FB")))
    t.setStyle(TableStyle(style))
    return t
