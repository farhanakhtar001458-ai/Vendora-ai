"""Design system for the CPU deck.

Every slide is built from the helpers in this file so that margins, type
scale and colour roles stay identical across the deck.

Colour system (60-30-10):
  60%  BG / BG_ALT  - deep navy surfaces
  30%  PANEL + TEXT - cards and type
  10%  CYAN         - structure and emphasis (one accent)
       AMBER        - the single "look here" highlight per slide
       INDIGO       - second data series only
"""

from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.oxml.ns import qn
from pptx.oxml import parse_xml
from pptx.oxml.xmlchemy import OxmlElement

# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------
BG = RGBColor(0x0B, 0x12, 0x20)        # main background
BG_ALT = RGBColor(0x0E, 0x1A, 0x2F)    # section dividers
PANEL = RGBColor(0x14, 0x1F, 0x35)     # cards
PANEL_2 = RGBColor(0x1B, 0x29, 0x45)   # raised cards / chips
LINE = RGBColor(0x2A, 0x3B, 0x5E)      # hairlines, card borders
TEXT = RGBColor(0xF2, 0xF5, 0xFA)      # primary type
MUTED = RGBColor(0xA6, 0xB6, 0xCE)     # secondary type
CYAN = RGBColor(0x22, 0xD3, 0xEE)      # accent
AMBER = RGBColor(0xF5, 0xB8, 0x41)     # highlight (use once per slide)
INDIGO = RGBColor(0x8B, 0x9D, 0xF8)    # second data series

FONT = "Arial"

# --------------------------------------------------------------------------
# Layout grid (inches, 16:9 at 13.333 x 7.5)
# --------------------------------------------------------------------------
SW, SH = 13.333, 7.5
M = 0.8                      # side margin
CW = SW - 2 * M              # content width = 11.733
EYEBROW_Y = 0.50
TITLE_Y = 0.80
SUB_Y = 1.46
BODY_Y = 2.05                # body start when a subtitle is present
BODY_Y_NOSUB = 1.70
FOOTER_Y = 6.95
RIGHT = SW - M


# --------------------------------------------------------------------------
# Colour utilities
# --------------------------------------------------------------------------
def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = rgb[0], rgb[1], rgb[2]
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(fg, bg):
    """WCAG 2.x contrast ratio between two RGBColor values."""
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def check_palette():
    """Fail loudly if any text colour drops below its WCAG threshold."""
    checks = [
        ("TEXT on BG", TEXT, BG, 4.5),
        ("MUTED on BG", MUTED, BG, 4.5),
        ("MUTED on PANEL", MUTED, PANEL, 4.5),
        ("CYAN on BG", CYAN, BG, 4.5),
        ("CYAN on PANEL", CYAN, PANEL, 4.5),
        ("AMBER on BG", AMBER, BG, 4.5),
        ("INDIGO on BG", INDIGO, BG, 4.5),
        ("BG on CYAN", BG, CYAN, 4.5),
        ("BG on AMBER", BG, AMBER, 4.5),
    ]
    report = []
    for name, fg, bg, need in checks:
        ratio = contrast(fg, bg)
        report.append((name, ratio, need, ratio >= need))
        if ratio < need:
            raise ValueError(f"{name}: {ratio:.2f}:1 is below {need}:1")
    return report


# --------------------------------------------------------------------------
# Low-level XML helpers
# --------------------------------------------------------------------------
def _srgb(shape):
    solid = shape._element.spPr.find(qn("a:solidFill"))
    return solid.find(qn("a:srgbClr"))


def set_fill_alpha(shape, alpha):
    clr = _srgb(shape)
    el = OxmlElement("a:alpha")
    el.set("val", str(int(alpha * 100000)))
    clr.append(el)


def set_line_alpha(shape, alpha):
    ln = shape._element.spPr.find(qn("a:ln"))
    solid = ln.find(qn("a:solidFill"))
    clr = solid.find(qn("a:srgbClr"))
    el = OxmlElement("a:alpha")
    el.set("val", str(int(alpha * 100000)))
    clr.append(el)


def gradient_fill(shape, stops, angle_deg=0):
    """stops: [(position 0-1, 'RRGGBB', alpha 0-1), ...]"""
    spPr = shape._element.spPr
    for tag in ("a:solidFill", "a:noFill", "a:gradFill", "a:blipFill", "a:pattFill"):
        el = spPr.find(qn(tag))
        if el is not None:
            spPr.remove(el)
    gs = "".join(
        f'<a:gs pos="{int(p * 100000)}"><a:srgbClr val="{c}">'
        f'<a:alpha val="{int(a * 100000)}"/></a:srgbClr></a:gs>'
        for p, c, a in stops
    )
    xml = (
        '<a:gradFill xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'rotWithShape="1"><a:gsLst>{gs}</a:gsLst>'
        f'<a:lin ang="{int(angle_deg * 60000)}" scaled="0"/></a:gradFill>'
    )
    spPr.find(qn("a:prstGeom")).addnext(parse_xml(xml))


# --------------------------------------------------------------------------
# Shape + text helpers
# --------------------------------------------------------------------------
def rect(slide, x, y, w, h, fill=None, line=None, lw=1.0, radius=None,
         fill_alpha=None, line_alpha=None):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        sh.adjustments[0] = min(0.5, radius / min(w, h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
        if fill_alpha is not None:
            set_fill_alpha(sh, fill_alpha)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(lw)
        if line_alpha is not None:
            set_line_alpha(sh, line_alpha)
    sh.shadow.inherit = False
    sh.text_frame.word_wrap = True
    return sh


def ellipse(slide, x, y, d, fill=None, line=None, lw=1.0, fill_alpha=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
        if fill_alpha is not None:
            set_fill_alpha(sh, fill_alpha)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(lw)
    sh.shadow.inherit = False
    return sh


def shape_text(sh, text, size, color=TEXT, bold=False, align=PP_ALIGN.CENTER,
               anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.1, spc=None):
    tf = sh.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.margin_top = tf.margin_bottom = Inches(0.04)
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    r = p.add_run()
    r.text = text
    style_run(r, size, color, bold, spc)
    return sh


def style_run(run, size, color=TEXT, bold=False, spc=None, italic=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    f.name = FONT
    if spc:
        f._rPr.set("spc", str(int(spc * 100)))


def textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    return tb, tf


def para(tf, text, size, color=TEXT, bold=False, align=PP_ALIGN.LEFT, first=False,
         space_before=0, space_after=0, line_spacing=1.15, spc=None, italic=False):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.line_spacing = line_spacing
    p.space_before = Pt(space_before)
    p.space_after = Pt(space_after)
    r = p.add_run()
    r.text = text
    style_run(r, size, color, bold, spc, italic)
    return p


def rich_para(tf, items, align=PP_ALIGN.LEFT, first=False, space_before=0,
              space_after=0, line_spacing=1.15):
    """items: [(text, size, color, bold), ...] inside one paragraph."""
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.line_spacing = line_spacing
    p.space_before = Pt(space_before)
    p.space_after = Pt(space_after)
    for text, size, color, bold in items:
        r = p.add_run()
        r.text = text
        style_run(r, size, color, bold)
    return p


def text(slide, x, y, w, h, content, size=14, color=TEXT, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.15, spc=None,
         italic=False):
    tb, tf = textbox(slide, x, y, w, h, anchor)
    for i, line_ in enumerate(content.split("\n")):
        para(tf, line_, size, color, bold, align, first=(i == 0),
             line_spacing=line_spacing, spc=spc, italic=italic)
    return tb


def line(slide, x1, y1, x2, y2, color=LINE, width=1.0, dash=None):
    ln = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    ln.line.color.rgb = color
    ln.line.width = Pt(width)
    if dash:
        ln.line.dash_style = dash
    return ln


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.5, head=True):
    ln = line(slide, x1, y1, x2, y2, color, width)
    if head:
        ln_el = ln.line._get_or_add_ln()
        tail = OxmlElement("a:tailEnd")
        tail.set("type", "triangle")
        tail.set("w", "med")
        tail.set("len", "med")
        ln_el.append(tail)
    return ln


def set_bg(slide, color=BG):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


# --------------------------------------------------------------------------
# Slide-level components
# --------------------------------------------------------------------------
def blank(prs, bg=BG):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, bg)
    return slide


def header(slide, eyebrow, title, subtitle=None, title_size=30):
    text(slide, M, EYEBROW_Y, CW, 0.24, eyebrow.upper(), size=10.5, color=CYAN,
         bold=True, spc=1.8)
    text(slide, M, TITLE_Y, CW, 0.62, title, size=title_size, color=TEXT, bold=True,
         line_spacing=1.0)
    if subtitle:
        text(slide, M, SUB_Y, CW - 0.4, 0.42, subtitle, size=14.5, color=MUTED)


def footer(slide, source, page):
    line(slide, M, FOOTER_Y - 0.12, RIGHT, FOOTER_Y - 0.12, LINE, 0.75)
    text(slide, M, FOOTER_Y, 10.4, 0.26, source, size=8.5, color=MUTED)
    text(slide, RIGHT - 1.2, FOOTER_Y, 1.2, 0.26, str(page), size=10, color=MUTED,
         align=PP_ALIGN.RIGHT)


def card(slide, x, y, w, h, title, body, accent=CYAN, num=None, title_size=16,
         body_size=13, pad=0.26, title_color=None, radius=0.14):
    """Standard content card: optional number badge, title, body copy."""
    rect(slide, x, y, w, h, fill=PANEL, line=LINE, lw=0.75, radius=radius)
    rect(slide, x, y + 0.22, 0.045, h - 0.44, fill=accent)
    tx = x + pad + 0.06
    tw = w - pad * 2 - 0.06
    ty = y + pad - 0.04
    if num is not None:
        chip = rect(slide, tx, ty, 0.42, 0.42, fill=accent, radius=0.1)
        shape_text(chip, str(num), 13, BG, bold=True)
        ty += 0.58
    tb, tf = textbox(slide, tx, ty, tw, h - (ty - y) - pad + 0.1)
    para(tf, title, title_size, title_color or TEXT, bold=True, first=True,
         line_spacing=1.05)
    if body:
        para(tf, body, body_size, MUTED, space_before=6, line_spacing=1.22)
    return tf


def stat_tile(slide, x, y, w, h, value, label, accent=CYAN, value_size=34,
              label_size=12.5, sub=None):
    rect(slide, x, y, w, h, fill=PANEL, line=LINE, lw=0.75, radius=0.14)
    tb, tf = textbox(slide, x + 0.26, y + 0.24, w - 0.52, h - 0.48)
    para(tf, value, value_size, accent, bold=True, first=True, line_spacing=1.0)
    para(tf, label, label_size, TEXT, space_before=7, line_spacing=1.18)
    if sub:
        para(tf, sub, 10.5, MUTED, space_before=4, line_spacing=1.15)


def callout(slide, x, y, w, h, content, accent=CYAN, size=14.5, bold_lead=None):
    rect(slide, x, y, w, h, fill=PANEL_2, line=None, radius=0.12)
    rect(slide, x, y + 0.16, 0.05, h - 0.32, fill=accent)
    tb, tf = textbox(slide, x + 0.34, y + 0.16, w - 0.62, h - 0.32,
                     anchor=MSO_ANCHOR.MIDDLE)
    if bold_lead:
        rich_para(tf, [(bold_lead, size, accent, True), (content, size, TEXT, False)],
                  first=True, line_spacing=1.2)
    else:
        para(tf, content, size, TEXT, first=True, line_spacing=1.2)


def notes(slide, content):
    slide.notes_slide.notes_text_frame.text = content


def divider(prs, number, title, description, page, note=None):
    slide = blank(prs, BG_ALT)
    # decorative chip motif
    gx, gy, gs = 8.85, 2.05, 3.3
    rect(slide, gx, gy, gs, gs, fill=None, line=LINE, lw=1.25, radius=0.22)
    cell, gap = 0.52, 0.14
    start_x = gx + (gs - (4 * cell + 3 * gap)) / 2
    start_y = gy + (gs - (4 * cell + 3 * gap)) / 2
    lit = {(1, 1): CYAN, (2, 2): AMBER, (0, 3): CYAN, (3, 0): INDIGO}
    for r in range(4):
        for c in range(4):
            col = lit.get((r, c))
            rect(slide, start_x + c * (cell + gap), start_y + r * (cell + gap), cell,
                 cell, fill=col or PANEL_2, line=None, radius=0.08,
                 fill_alpha=0.9 if col else None)
    text(slide, M, 2.12, 4.0, 1.5, number, size=96, color=RGBColor(0x1F, 0x2E, 0x4D),
         bold=True, line_spacing=1.0)
    rect(slide, M, 3.72, 1.0, 0.05, fill=CYAN)
    text(slide, M, 3.98, 7.3, 0.8, title, size=38, color=TEXT, bold=True,
         line_spacing=1.0)
    text(slide, M, 4.92, 6.9, 0.9, description, size=15, color=MUTED,
         line_spacing=1.3)
    text(slide, RIGHT - 1.2, FOOTER_Y, 1.2, 0.26, str(page), size=10, color=MUTED,
         align=PP_ALIGN.RIGHT)
    if note:
        notes(slide, note)
    return slide


class Plot:
    """Minimal native-shape plot: linear or log y axis."""

    def __init__(self, x, y, w, h, xmin, xmax, ymin, ymax, log=False):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.xmin, self.xmax = xmin, xmax
        self.ymin, self.ymax = ymin, ymax
        self.log = log
        import math
        self._log = math.log10 if log else None

    def px(self, v):
        return self.x + (v - self.xmin) / (self.xmax - self.xmin) * self.w

    def py(self, v):
        if self.log:
            lo, hi, v = self._log(self.ymin), self._log(self.ymax), self._log(v)
        else:
            lo, hi = self.ymin, self.ymax
        return self.y + self.h - (v - lo) / (hi - lo) * self.h

    def axes(self, slide, y_ticks, x_ticks, y_fmt=str, x_fmt=str, grid=True):
        for v in y_ticks:
            yy = self.py(v)
            if grid:
                line(slide, self.x, yy, self.x + self.w, yy, LINE, 0.75)
            text(slide, self.x - 0.78, yy - 0.11, 0.66, 0.22, y_fmt(v), size=10,
                 color=MUTED, align=PP_ALIGN.RIGHT)
        for v in x_ticks:
            xx = self.px(v)
            line(slide, xx, self.y + self.h, xx, self.y + self.h + 0.07, LINE, 0.75)
            text(slide, xx - 0.4, self.y + self.h + 0.11, 0.8, 0.22, x_fmt(v),
                 size=10, color=MUTED, align=PP_ALIGN.CENTER)

    def series(self, slide, pts, color=CYAN, width=2.25, dot=0.15, dot_fill=None):
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            line(slide, self.px(x1), self.py(y1), self.px(x2), self.py(y2), color, width)
        for xv, yv in pts:
            ellipse(slide, self.px(xv) - dot / 2, self.py(yv) - dot / 2, dot,
                    fill=dot_fill or color, line=BG, lw=1.5)
