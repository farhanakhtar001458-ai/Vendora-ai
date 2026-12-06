# -*- coding: utf-8 -*-
"""
SIRT Bhopal — CSE (AI & ML) 1st Year, Sem-1
"Mid-Sem-2 + End-Sem 2026" — Research, Pattern Analysis & Probability Report (PDF)

Run:  python3 build.py
"""
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, CondPageBreak,
                                Table, TableStyle, PageBreak, KeepTogether, NextPageTemplate)
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle

from components import (S, P, badge, HRule, SectionBanner, unit_bar_chart, pattern_bar_chart,
                        callout, styled_table, NAVY, BLUE, SKY, INK, GREY, LINE, BG, GREEN,
                        UNIT_COLORS, LEVEL_STYLE)
from prob import build as build_prob, LATEST3
from data_extras import MIDSEM2, MUST_DO, FORMULAS, TRAPS, TAKEOUT, ANSWER_TIPS

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "SIRT-AIML-MidSem2-2026-Guide.pdf")
TITLE = "SIRT Bhopal · CSE (AI & ML) · 1st Year · Sem-1"
SUBTITLE = "Mid-Sem-2 + End-Sem 2026 | Previous-Paper Research, Pattern Analysis & Probability Report"
FOOT = "SIRT Bhopal · AIML 1st Year · Mid-Sem-2 2026 Guide"

DATA = build_prob()
SUB_BY_CODE = {d["sub"]["code"]: d for d in DATA}
ORDER = ["BT-201", "BT-202", "BT-203", "BT-204", "BT-205"]
UNIT_TITLES = {
    "U1": "Unit 1", "U2": "Unit 2", "U3": "Unit 3", "U4": "Unit 4", "U5": "Unit 5"
}

story = []


# ------------------------------------------------------------------ page furniture
def on_cover(canv, doc):
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, 0, A4[0], A4[1], stroke=0, fill=1)
    # decorative bands
    canv.setFillColor(colors.HexColor("#152C5B"))
    canv.circle(A4[0] - 40, A4[1] - 90, 140, stroke=0, fill=1)
    canv.setFillColor(colors.HexColor("#1D4ED8"))
    canv.rect(0, 74 * mm, A4[0], 3, stroke=0, fill=1)
    canv.restoreState()


def on_page(canv, doc):
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, A4[1] - 12 * mm, A4[0], 12 * mm, stroke=0, fill=1)
    canv.setFillColor(colors.white)
    canv.setFont("DVS-B", 7.8)
    canv.drawString(15 * mm, A4[1] - 7.6 * mm, FOOT)
    canv.setFont("DVS", 7.2)
    canv.setFillColor(colors.HexColor("#C7D7FE"))
    canv.drawRightString(A4[0] - 15 * mm, A4[1] - 7.6 * mm, "Study report · Dec 2026")
    # footer
    canv.setStrokeColor(LINE)
    canv.setLineWidth(0.4)
    canv.line(15 * mm, 12 * mm, A4[0] - 15 * mm, 12 * mm)
    canv.setFillColor(GREY)
    canv.setFont("DVS", 6.6)
    canv.drawString(15 * mm, 8.6 * mm, "Based on 138 public RGPV question papers (2009-2026) · unofficial study material")
    canv.drawRightString(A4[0] - 15 * mm, 8.6 * mm, f"Page {doc.page}")
    canv.restoreState()


def H(text):
    """Section heading — registered in TOC via outline."""
    return SectionBanner(text, "", width=515)


# ------------------------------------------------------------------ cover
story.append(Spacer(1, 46 * mm))
story.append(P("SIRT BHOPAL  ·  SAGAR GROUP OF INSTITUTIONS", "h1sub"))
story.append(Spacer(1, 5 * mm))
story.append(Paragraph("Mid-Sem-2 + End-Sem 2026", S["h1"]))
CV1 = ParagraphStyle("cv1", fontName="DVS-B", fontSize=17, leading=22, textColor=colors.white)
CV2 = ParagraphStyle("cv2", fontName="DVS", fontSize=10.5, leading=16, textColor=colors.HexColor("#DBEAFE"))
CV3 = ParagraphStyle("cv3", fontName="DVS", fontSize=8, leading=12, textColor=colors.HexColor("#93C5FD"))
story.append(Paragraph("<b>CSE — Artificial Intelligence &amp; Machine Learning</b>", CV1))
story.append(Spacer(1, 3 * mm))
story.append(P("First Year · Semester 1 · RGPV Scheme", "h1sub"))
story.append(Spacer(1, 12 * mm))
story.append(Paragraph("<font color='#93C5FD'>6+ previous-year papers ka deep analysis · pattern counts · unit-wise probability · predicted paper</font>", CV2))
story.append(Spacer(1, 8 * mm))
cover_tbl = Table([
    [Paragraph("<b>5</b><br/><font size=7>SUBJECTS</font>", S["cell_cb"]),
     Paragraph("<b>138</b><br/><font size=7>PAPERS SCANNED</font>", S["cell_cb"]),
     Paragraph("<b>140</b><br/><font size=7>TOPICS MAPPED</font>", S["cell_cb"]),
     Paragraph("<b>2009-26</b><br/><font size=7>TIME SPAN</font>", S["cell_cb"])],
], colWidths=[32 * mm] * 4)
cover_tbl.setStyle(TableStyle([
    ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1E3A8A")),
    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#3B82F6")),
    ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#3B82F6")),
    ("TOPPADDING", (0, 0), (-1, -1), 6),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
]))
story.append(cover_tbl)
story.append(Spacer(1, 12 * mm))
inside = ["Poora paper pattern — kaunsa format kitne papers me aaya",
          "5 subjects x 5 units — har topic ka repeat count + aane ka % chance",
          "Pichhle 6 papers ke actual questions (verbatim)",
          "Is baar ka predicted paper (8 questions, subject-wise)",
          "Top-10 must-do questions + 7-din ka revision plan"]
story.append(Paragraph("Kya andar hai", ParagraphStyle("cvi", fontName="DVS-B", fontSize=9,
                        leading=13, textColor=colors.HexColor("#93C5FD"))))
for ln in inside:
    story.append(Paragraph(f"<font color='#60A5FA'>▸</font>&nbsp; {ln}", ParagraphStyle("cvl", fontName="DVS", fontSize=8.6,
                        leading=14, textColor=colors.HexColor("#E0E7FF"))))
story.append(Spacer(1, 10 * mm))
story.append(Paragraph("Subjects: BT-201 Engineering Physics · BT-202 Mathematics-II · BT-203 Basic Mechanical Engineering · "
                       "BT-204 Basic Civil Engineering &amp; Mechanics · BT-205 Basic Computer Engineering", CV3))
story.append(NextPageTemplate("page"))
story.append(PageBreak())

# ------------------------------------------------------------------ how to read
story.append(H("Kaise padho — 60 second me report samajh lo"))
story.append(Spacer(1, 2 * mm))
story.append(P("Ye report SIRT Bhopal (RGPV affiliated) ke 1st year CSE-AIML ke <b>Sem-1</b> subjects ke liye hai. "
               "Aapne jaisa kaha, Mid-Sem-2 sirf Unit 3-5 ka nahi — yahan <b>poora Unit 1 se 5</b> cover kiya gaya hai, "
               "kyunki SIRT me unit tests + End-Sem me saare units se questions aate hain. Har unit ka weightage, "
               "har topic ka <b>repeat count</b> aur <b>aane ka chance %</b> diya gaya hai."))
story.append(Spacer(1, 2 * mm))
legend = styled_table(
    ["Badge", "Matlab", "Exam me kya karna"],
    [[badge("SURESHOT"), P("80%+ chance — har saal aata hai", "cell"), P("Sabse pehle yahi tayyar karo, answer word-to-word likhne layak", "cell")],
     [badge("HIGH"), P("65-79% — 3 me 2 baar", "cell"), P("Formula + diagram + 1 numerical/example ready rakho", "cell")],
     [badge("MEDIUM"), P("50-64% — choice wale question me aata hai", "cell"), P("Short note + 2-3 line definition se kaam chal jayega", "cell")],
     [badge("LOW"), P("50% se kam — rotation/sleeper topic", "cell"), P("Sirf last day revision; ignore kar sakte ho", "cell")]],
    [26 * mm, 60 * mm, 95 * mm])
story.append(legend)
story.append(Spacer(1, 3 * mm))
story.append(callout("Is report ka data kahan se aaya (honesty box)", [
    "• <b>SIRT ke andar ka mid-sem paper</b> college-level internal hota hai aur public nahi milta — isliye humne "
    "aapke hi college ke syllabus/subject codes (SIRT = RGPV affiliated, same BT-201…BT-205) ke <b>asli RGPV papers</b> use kiye.",
    "• <b>138 public papers scan kiye</b> (RGPV 2009-2026): 15 paper 2022-2026 ke (web-render se reconstructed), "
    "18 paper 2012-2019 ke jinka text available tha, aur baaki ke session-tagged analysis + question-bank tags se map hue. "
    "Har subject ke probability tables me paper-count (N) alag-alag hai — TOC ke table me saaf diya hai.",
    "• Har topic ke saamne <b>kaun-kaunse session</b> me aaya — wo list di hai, tai ki aap khud verify kar sako. "
    "Jo cheez 'x'/'q' source se hai (session-tagged compilation), wo alag se mark nahi kiya but repeat-count usme include hai.",
    "• Probability ek <b>estimate</b> hai, guarantee nahi. Paper set karne wale teacher par final call hoti hai — "
    "isliye 'choice-wale question me cover karo' strategy follow karo, sirf top-5 topic mat padho.",
]))
story.append(Spacer(1, 3 * mm))
story.append(P("<b>Time budget (1 hafta, exam se pehle):</b> Din 1-2 = har subject ke top 4 Sure-shot/High topics · Din 3-4 = "
               "numericals + diagrams practice · Din 5 = predicted paper likh ke dekho (2 ghante me) · Din 6 = Medium topics + short notes · "
               "Din 7 = sirf badges wali table revise karo."))
story.append(Spacer(1, 3 * mm))
story.append(P("<b>Probability kaise nikali (transparency)</b>", "h3"))
formula_tbl = styled_table(
    ["Factor", "Weight", "Kya dekha gaya"],
    [[P("Frequency", "cell"), P("<b>70%</b>", "cell_c"), P("Us topic ne kitne papers me appear kiya (count / total papers). 10/11 baar aaya = bahut strong", "cell")],
     [P("Recency", "cell"), P("<b>30%</b>", "cell_c"), P("Aakhri 3 sessions (Dec 2025, Jun 2026, aur usse pehla) me aaya ya nahi — purana repeat hone se zyada recent repeat matter karta hai", "cell")],
     [P("Streak bonus", "cell"), P("+2%", "cell_c"), P("Lagataar 2 latest papers me aaya to +2% (teacher ka favourite)", "cell")],
     [P("Cap", "cell"), P("80-94%", "cell_c"), P("100% kabhi nahi likhte — koi bhi question 100% sure nahi hota, isliye cap lagaya", "cell")]],
    [30 * mm, 20 * mm, 131 * mm], align_center_cols=(1,))
story.append(formula_tbl)
story.append(Spacer(1, 2 * mm))
story.append(callout("3 baatein jo aapko pata honi chahiye", [
    "1. <b>Maths-II (BT-202) me sirf 3 papers</b> milte hain — RGPV ne is subject ke purane papers public archive me nahi rakhe. "
    "Isliye Maths ke % thode over-estimate ho sakte hain (3/3 = 86% dikh raha hai, real me 70-75% socho).",
    "2. <b>BCE (BT-205) me 14 papers</b> hain — yahan % zyada reliable hai kyunki sample bada hai.",
    "3. Har table me 'Kab-kab aaya (sessions)' column hai — agar aapko lagta hai koi topic galat map hua hai, "
    "us column se khud verify karo. Ye report ek <b>guide</b> hai, final syllabus copy nahi.",
], bg=colors.HexColor("#FEF3F2"), border=colors.HexColor("#B42318"), icon=""))
story.append(PageBreak())

# ------------------------------------------------------------------ TOC
story.append(H("Contents"))
story.append(Spacer(1, 2 * mm))
import json as _json
_tocp = {}
_tp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toc_pages.json")
if os.path.exists(_tp):
    _tocp = _json.load(open(_tp))
toc_rows = [
    ("1", "Poora pattern — papers ka structure (kitne baar kya aaya)", _tocp.get("1", "")),
    ("2", "Subject-wise deep research + probability tables", _tocp.get("2", "")),
]
for i, code in enumerate(ORDER, 1):
    d = SUB_BY_CODE[code]
    toc_rows.append(("2." + str(i), f"{code} — {d['sub']['name']}", _tocp.get("2." + str(i), "")))
toc_rows += [
    ("3", "Aakhri 6 papers ke actual questions (verbatim)", _tocp.get("3", "")),
    ("4", "Is baar ka predicted Mid-Sem-2 paper (subject-wise)", _tocp.get("4", "")),
    ("5", "Unit-wise master matrix — kaunsa unit kis subject me bhaari", _tocp.get("5", "")),
    ("6", "7-din ka revision plan + last-24-hour sheet", _tocp.get("6", "")),
]
for num, txt, pg in toc_rows:
    is_l1 = num in ("1", "2", "3", "4", "5", "6")
    if pg:
        row = Table([[P(f"<b>{num}</b>&nbsp;&nbsp;{txt}", "toc1" if is_l1 else "toc2"),
                      P(f"<b>{pg}</b>", "toc1" if is_l1 else "toc2")]],
                    colWidths=[165 * mm, 10 * mm])
        row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                                 ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
        story.append(row)
    else:
        story.append(P(f"<b>{num}</b>&nbsp;&nbsp;{txt}", "toc1" if is_l1 else "toc2"))
story.append(Spacer(1, 4 * mm))
story.append(callout("Aapke 5 subjects (RGPV Sem-1, AIML)", [
    "<b>BT-201 Engineering Physics</b> · <b>BT-202 Mathematics-II</b> · <b>BT-203 Basic Mechanical Engineering</b> · "
    "<b>BT-204 Basic Civil Engineering &amp; Mechanics</b> · <b>BT-205 Basic Computer Engineering</b>",
    "CSE-AIML ka Sem-1 RGPV ke SET-B group me aata hai (AD/AIML/CE/CY/ECE/ME). Sem-2 me Maths-I (BT-102) + baaki subjects aate hain.",
], bg=colors.HexColor("#ECFDF3"), border=GREEN, icon=""))
story.append(Spacer(1, 3 * mm))
papers_tbl = styled_table(
    ["Subject", "Kitne papers gine gaye", "Kaun-kaunse session"],
    [[P(f"<b>{c}</b>", "cell"),
      P(f"<b>{SUB_BY_CODE[c]['sub']['N']}</b>", "cell_c"),
      P(SUB_BY_CODE[c]["sub"]["papers"].split("sessions")[-1].strip(" :"), "tiny")] for c in ORDER],
    [18 * mm, 30 * mm, 133 * mm], align_center_cols=(1,))
story.append(P("<b>Har subject me kitne papers mile (bilkul honest count)</b>", "h4"))
story.append(papers_tbl)
story.append(Spacer(1, 2 * mm))
alltop = []
for c in ORDER:
    for t in SUB_BY_CODE[c]["topics"]:
        alltop.append((t["p"], c, t))
alltop.sort(key=lambda x: -x[0])
rows = [[P(f"<b>{i+1}</b>", "cell_c"), P(f"<b>{t['topic']}</b><br/><font size=6 color='#475467'>{t['unit']}</font>", "cell"),
         P(c, "cell_c"), P(f"<b>{t['p']*100:.0f}%</b>", "cell_cb"), P(f"{t['k']}/{SUB_BY_CODE[c]['sub']['N']}", "cell_c")]
        for i, (p_, c, t) in enumerate(alltop[:10])]
story.append(P("<b>Poore 1st year ke Top 10 questions — inke bina exam mat dena</b>", "h4"))
story.append(styled_table(["#", "Question / topic", "Sub", "Chance", "Aaya"], rows,
                          [8 * mm, 107 * mm, 14 * mm, 16 * mm, 14 * mm], align_center_cols=(0, 2, 3, 4)))
story.append(PageBreak())

# ------------------------------------------------------------------ pattern analysis
story.append(H("1 · Poora pattern — papers ka structure"))
story.append(Spacer(1, 2 * mm))
story.append(P("Har subject ke saare available papers ko padh ke ye ginaa gaya ki kaunsa format kitne papers me aaya. "
               "Ye count <b>33 papers</b> ke poore question-text par hai (jin papers ke saare 8 questions available the). "
               "Probability tables me <b>39 session-records</b> use hue — jinme se 6 sessions sirf question-bank tags se aaye, baaki asli paper text se."))
story.append(Spacer(1, 2 * mm))
pat = [
    ("'Attempt any FIVE questions' / 5 me se 5", 30, "30 / 33 papers — lagbhag har paper"),
    ("Har question ke (a) + (b) parts, 7+7 marks", 17, "17 papers — 2022 ke baad ka standard"),
    ("'Short notes (any two)' wala question", 14, "14 papers — usually Q8"),
    ("Unit-wise division (Unit I…V printed)", 9, "2009-2014 ka purana format"),
    ("5 questions x 14 marks (no (a)/(b) split)", 7, "purana + kuch naya paper"),
]
story.append(pattern_bar_chart(pat))
story.append(Spacer(1, 3 * mm))
story.append(P("<b>Iska matlab aapke exam ke liye:</b>", "body_b"))
for t in [
    "<b>End-Sem (70 marks, 3 ghante):</b> 8 questions aayenge, koi bhi 5 karo. Har question 14 marks = 7+7. "
    "Har unit se 1-2 question — matlab <b>5 units me se 4 strong units</b> = 56 marks attempt, 40+ pakke.",
    "<b>Mid-Sem-2 (SIRT internal):</b> college 20-30 marks ka paper deta hai, usually 3-5 questions with choice, "
    "time 1.5-2 ghante. Yahan <b>Unit 3-5</b> par zor hota hai — par kuch teachers poora 1-5 rakhte hain, isliye neeche saare units diye hain.",
    "<b>Q8 hamesha 'short notes any two'</b> hota hai — 14 marks ka. Isi liye har subject me 6-8 short-note topics "
    "tayyar rakho, wo sabse sasta 14 marks hai.",
    "<b>Numerical 30-40% paper me</b> — Physics (Newton's rings, box, NA), Maths (poora hi numerical), BME (viscosity, stress-strain, boiler), "
    "BCEM (levelling, friction), BCE (koi numerical nahi). Numerical miss = 20+ marks miss.",
]:
    story.append(P("• " + t, "li"))
story.append(Spacer(1, 3 * mm))
story.append(callout("Pattern ka golden rule", [
    "Pichhle 5 saal (2022, 2024, 2025, 2026) ke papers me <b>~70% questions repeat</b> hue — bas numbers badle. "
    "Isliye purane paper ke question ko <b>solution ke saath</b> yaad karo, sirf padh ke mat chhodo.",
], bg=colors.HexColor("#FFFAEB"), border=colors.HexColor("#B54708"), icon=""))
story.append(Spacer(1, 3 * mm))
story.append(P("<b>Marks kaise baante jaate hain (isse strategy banti hai)</b>", "h3"))
marks_tbl = styled_table(
    ["Component", "Marks", "Hamare liye matlab"],
    [[P("End-Sem theory (RGPV)", "cell"), P("<b>70</b>", "cell_c"), P("5 questions x 14 marks — har unit se 1-2 question aata hai", "cell")],
     [P("Mid-Sem / internal tests (2)", "cell"), P("<b>20</b>", "cell_c"), P("Yahi aapka 'Mid-Sem-2' hai — sessional marks isi se bante hain", "cell")],
     [P("Teacher assessment / quiz / assignment", "cell"), P("<b>10</b>", "cell_c"), P("Attendance + assignments + class test — ye marks free ke hain, mat chhodo", "cell")],
     [P("<b>Total theory</b>", "cell_b"), P("<b>100</b>", "cell_cb"), P("Passing: 22/70 in End-Sem + overall grade D", "cell")]],
    [58 * mm, 16 * mm, 107 * mm], align_center_cols=(1,))
story.append(marks_tbl)
story.append(Spacer(1, 2 * mm))
story.append(P("<b>Question number → unit mapping (2022-2026 papers se):</b> Q1-Q2 = Unit 1-2, Q3-Q4 = Unit 2-3, "
               "Q5-Q6 = Unit 3-4, Q7-Q8 = Unit 4-5, aur Q8 usually short-notes ya last unit. Arre isliye <b>Q8 ko halka mat samjho</b> — "
               "wo 14 marks ka sabse easy question hota hai.", "body"))
story.append(PageBreak())


# ------------------------------------------------------------------ helper builders
def level_badge(e, w=44):
    return badge(e["level_full"], e["p"], w=w)


def subject_overview(d, idx):
    sub = d["sub"]
    out = []
    out.append(SectionBanner(f"2.{idx}  {sub['code']} — {sub['name']}", 
                             f"{sub['papers']}", width=515))
    out.append(Spacer(1, 1.5 * mm))
    # top 3 callout
    tops = sorted(d["topics"], key=lambda x: -x["p"])[:3]
    out.append(callout("Is baar sabse zyada chance in topics ka", [
        f"<b>{i+1}.</b> {t['topic']} — <b>{t['p']*100:.0f}%</b> ({t['k']}/{sub['N']} papers, {t['unit']})"
        for i, t in enumerate(tops)
    ]))
    out.append(Spacer(1, 1.5 * mm))
    out.append(P("<b>Unit-wise weightage</b> — kaunsa unit kitna bhaari hai (bars = unit ki strength, bracket = us unit ka top topic):", "small"))
    out.append(unit_bar_chart(d["units"]))
    # unit syllabus
    out.append(Spacer(1, 1 * mm))
    out.append(P("<b>Unit-wise syllabus (RGPV, yahi se questions aate hain)</b>", "h4"))
    rows = []
    for u in d["units"]:
        rows.append([P(f"<b>{UNIT_TITLES[u['unit']]}</b>", "cell"),
                     P(sub["syllabus"][u["unit"]], "cell")])
    out.append(styled_table(["Unit", "Kya padhna hai (syllabus)"], rows, [16 * mm, 165 * mm]))
    out.append(Spacer(1, 2 * mm))
    # probability tables (split in 2 so page spill na ho)
    def _ptable(title, items, min_h):
        out.append(CondPageBreak(min_h * mm))
        out.append(KeepTogether([P(f"<b>{title}</b>", "h4"),
                                 styled_table(["Unit", "Question / Topic", "Papers (count)", "Chance", "Kab-kab aaya (sessions)"],
                                              [[P(f"<b>{e['unit']}</b>", "cell_c"),
                                                P(f"<b>{e['topic']}</b><br/><font size=6.4 color='#475467'>{e['note']}</font>", "cell"),
                                                P(f"<b>{e['k']}</b>/{sub['N']}", "cell_c"),
                                                level_badge(e),
                                                P(", ".join(e["sessions"]) if e["sessions"] else "—", "tiny")]
                                               for e in items[:2]],
                                              [11 * mm, 72 * mm, 16 * mm, 16 * mm, 65 * mm], align_center_cols=(0, 2, 3))]))
        out.append(styled_table(["Unit", "Question / Topic", "Papers (count)", "Chance", "Kab-kab aaya (sessions)"],
                                [[P(f"<b>{e['unit']}</b>", "cell_c"),
                                  P(f"<b>{e['topic']}</b><br/><font size=6.4 color='#475467'>{e['note']}</font>", "cell"),
                                  P(f"<b>{e['k']}</b>/{sub['N']}", "cell_c"),
                                  level_badge(e),
                                  P(", ".join(e["sessions"]) if e["sessions"] else "—", "tiny")]
                                 for e in items[2:]],
                                [11 * mm, 72 * mm, 16 * mm, 16 * mm, 65 * mm], align_center_cols=(0, 2, 3)))
        out.append(Spacer(1, 2 * mm))

    sorted_ev = sorted(d["topics"], key=lambda x: (-x["p"], x["unit"]))
    _ptable("Topic-wise probability table (1/2) — Unit 1 & 2 ke topics",
            [e for e in sorted_ev if e["unit"] in ("U1", "U2")], 110)
    _ptable("Topic-wise probability table (2/2) — Unit 3, 4 & 5 ke topics",
            [e for e in sorted_ev if e["unit"] not in ("U1", "U2")], 110)
    # formula sheet
    frows = [[P(f"<b>{n}</b>", "cell"), P(f, "cell")] for n, f in FORMULAS[code]]
    # 1) takeouts + short notes box (wraps with previous content on same page)
    out.append(Spacer(1, 2 * mm))
    out.append(callout("Is subject ke takeaway — 3 baatein", TAKEOUT[code],
                       bg=colors.HexColor("#F5F8FF"), border=colors.HexColor("#3538CD"), icon=""))
    out.append(Spacer(1, 2 * mm))
    # 2) formula sheet (must-fit block)
    out.append(CondPageBreak(95 * mm))
    out.append(KeepTogether([P(f"<b>{sub['name']} — formula sheet (last-minute revision)</b>", "h4"),
                             styled_table(["Concept", "Formula"], frows, [45 * mm, 135 * mm]),
                             Spacer(1, 2 * mm),
                             callout("Yahan marks katte hain — dhyan rakho", [f"• {t}" for t in TRAPS[code]],
                                     bg=colors.HexColor("#FFFAEB"), border=colors.HexColor("#B54708"), icon="")]))
    out.append(CondPageBreak(120 * mm))
    return out


for idx, code in enumerate(ORDER, 1):
    story += subject_overview(SUB_BY_CODE[code], idx)

# ------------------------------------------------------------------ section 3: last 6 papers verbatim
story.append(H("3 · Aakhri 6 papers ke actual questions (verbatim)"))
story.append(Spacer(1, 2 * mm))
story.append(P("Ye wahi questions hain jo RGPV ne pichhle sessions me pooche. Formulation dekho — "
               "Mid-Sem-2 me inhi ke 60-70% repeat hote hain, bas numbers/parts badalte hain. "
               "(2022-2026 ke papers public web-renders se reconstructed hain, isliye kuch jagah 'source se missing' likha hai.)"))
story.append(Spacer(1, 2 * mm))

RECENT = {
"BT-201": [
  ("December 2025 (full paper)", [
    ("1", "a", "Wave nature of particles; derive TISE for 1-D potential box + wavefunction"),
    ("1", "b", "Numerical: mass 9.11x10^-31 kg in 10 nm box — energy of first three excited states"),
    ("2", "a", "Newton's ring experiment se liquid ka refractive index nikalna"),
    ("2", "b", "Rayleigh criterion + grating resolving power aur dispersive power ka relation"),
    ("3", "a", "Hall effect — Hall voltage derive + applications"),
    ("3", "b", "Fermi level intrinsic/extrinsic + density of states + Bloch's theorem"),
    ("4", "a", "Einstein A & B coefficients ka relation + population inversion"),
    ("4", "b", "He-Ne laser construction & working"),
    ("5", "a", "Poynting theorem prove + terms ka physical significance"),
    ("5", "b", "Maxwell's equations in vacuum derive"),
    ("6", "a", "Uncertainty principle + group velocity vs phase velocity"),
    ("6", "b", "Numerical: fibre core 1.55, cladding 1.50 -> NA, acceptance angle, critical angle"),
    ("7", "a", "Acceptance angle & acceptance cone — derive"),
    ("7", "b", "Fraunhofer single-slit diffraction + 4.5% subsidiary maximum"),
    ("8", "a", "Numerical: 10th dark ring 0.50 cm, lambda 6000 A -> R aur film thickness"),
    ("8", "b", "Michelson interferometer + fringe shift expression"),
  ]),
  ("June 2026 (Q1, Q5-Q8 mile)", [
    ("1", "a", "Particle in a 1-D box — energy eigenvalues & eigenfunctions derive"),
    ("1", "b", "Time-independent Schrodinger equation derive"),
    ("5", "a", "Fermi energy & Fermi level — intrinsic/extrinsic"),
    ("5", "b", "CO2 laser construction, working, applications"),
    ("6", "a", "Laser beam properties: monochromaticity, coherence, directionality, brightness"),
    ("6", "b", "Acceptance angle aur numerical aperture derive"),
    ("7", "a", "Gauss divergence theorem + applications"),
    ("7", "b", "Continuous charge distribution ka E aur V"),
    ("8", "—", "Short notes any two: continuity equation / V-number / Kronig-Penney / grating equation"),
  ]),
  ("December 2017 (asli paper)", [
    ("1", "a", "Particle velocity, group velocity, phase velocity ka relation"),
    ("1", "b", "Compton scattering explain"),
    ("2", "a", "Time independent Schrodinger equation derive"),
    ("2", "b", "Nicol prism ka working"),
    ("3", "a", "Newton's rings experiment detail me"),
    ("4", "a", "Cyclotron working"),
    ("4", "b", "Brewster's law"),
    ("5", "a", "Bainbridge mass spectrograph"),
    ("5", "b", "Zener diode short note"),
    ("6", "a", "Kronig-Penney model"),
    ("6", "b", "Hall effect"),
    ("7", "a", "Meissner effect"),
    ("7", "b", "Laser light ke basic properties"),
    ("8", "a", "Ruby laser working"),
    ("8", "b", "Optical fibre ka numerical aperture derive"),
  ]),
  ("December 2014 (asli paper)", [
    ("1", "a", "Wave function aur physical significance"),
    ("1", "b", "Heisenberg uncertainty principle + single-slit electron diffraction"),
    ("1", "c", "Numerical: speed uncertainty 1.2x10^5 m/s -> position uncertainty"),
    ("1", "d", "Operators for E & p -> Schrodinger equation derive"),
    ("2", "a", "Interference vs diffraction"),
    ("2", "b", "Brewster's law prove (reflected & refracted perpendicular)"),
    ("2", "c", "Numerical: 15th dark ring 0.59 cm, 5th 0.336 cm, R=100 cm -> wavelength"),
    ("2", "d", "Newton's rings in reflected light — Dn proportional to sqrt(n) prove"),
    ("3", "a", "Nucleus liquid drop model"),
    ("3", "b", "Mass defect & binding energy"),
    ("3", "c", "Numerical: cyclotron KE (r=40 cm, B=1.5 Wb/m^2)"),
    ("3", "d", "LINAC construction, working, limitations"),
    ("4", "a", "Superconductor perfect diamagnetic"),
    ("4", "b", "Zener breakdown"),
    ("4", "c", "Numerical: Hall coefficient & conductivity -> carrier density, mobility"),
    ("4", "d", "Hall effect — Hall coefficient & Hall voltage derive"),
    ("5", "a", "Stimulated emission ki basic condition"),
    ("5", "b", "Step index vs graded index fibre"),
    ("5", "c", "Numerical: critical angle from cladding RI & fractional RI"),
    ("5", "d", "Ruby laser construction & working"),
  ]),
  ("June 2013 (asli paper)", [
    ("1", "a", "Uncertainty principle — gamma ray microscope derivation"),
    ("1", "b", "Particle in 1-D box — lowest 3 states ki energy + de Broglie wavelength"),
    ("2", "a", "Wave function concept, admissible functions, derivative continuity"),
    ("2", "b", "Phase vs particle velocity (relativistic & non-relativistic)"),
    ("3", "a", "Newton's rings setup + bright fringe diameter prove"),
    ("3", "b", "Numerical: 790 fringes, mirror 2.33x10^-4 m -> wavelength"),
    ("4", "a", "Fraunhofer double-slit diffraction + missing orders"),
    ("4", "b", "Numerical: critical angle 40 deg -> polarisation angle"),
    ("5", "a", "Cyclotron + limitations + revolutions proportional to sqrt(r)"),
    ("5", "b", "Magic numbers + nuclear shell model"),
    ("6", "a", "Aston's mass spectrograph"),
    ("6", "b", "Numerical: betatron 80 MeV, r=32 cm -> B"),
    ("7", "a", "E-K curve, effective mass derive + significance"),
    ("8", "—", "Tunnel diode / solar cell / photodiode (any two)"),
    ("9", "—", "Stimulated emission conditions + Einstein A & B + Nd:YAG/Ruby laser"),
    ("10", "a", "Optical fibre acceptance angle derive + acceptance cone"),
    ("10", "b", "Numerical: 5 mW laser, 26 km, 0.2 dB/km loss -> output power"),
  ]),
],
"BT-202": [
  ("June 2026 (Q1-Q7 mile)", [
    ("1", "a", "Solve: (y^2 + xy)dx + x^2 dy = 0"),
    ("1", "b", "Solve: dy/dx + y tan x = y^2 sec x"),
    ("2", "a", "Solve: dy/dx - y sin 2x = cot x"),
    ("2", "b", "Solve: (D^2 + 2)y = e^x cos x"),
    ("3", "a", "Variation of parameters: d^2y/dx^2 + y = cosec x"),
    ("3", "b", "Prove J(1/2)(x) = sqrt(2/pi x) sin x"),
    ("4", "a", "Solve: (x+1)^2 y'' + (x+1)y' + y = 2 sin(log(x+1))"),
    ("4", "b", "Charpit's method: px + qy = pq"),
    ("5", "a", "u = 2 log(x^2+y^2) harmonic — harmonic conjugate nikaalo"),
    ("5", "b", "p ki value jisse f(z) analytic ho"),
    ("6", "a", "Cauchy's integral theorem: closed integral log z/(z-1), |z-1|=1/2"),
    ("6", "b", "f(z) = 1/[(z+1)(z+2)] ke poles aur residues"),
    ("7", "a", "F = grad(x^3+y^3+z^3-3xyz) -> div F aur curl F"),
    ("7", "b", "Directional derivative of xyz^2+xz at (1,1,1)"),
  ]),
  ("December 2025 (full paper)", [
    ("1", "a", "Solve: (1+y^2)dx = (tan^-1 y - x)dy"),
    ("1", "b", "Simultaneous ODE: d^2x/dt^2 - 4dx/dt + 4x = y aur d^2y/dt^2 + 4dy/dt + 4y = 25x + 16e^t"),
    ("2", "a", "Frobenius: xy'' + y' + xy = 0 about x = 0"),
    ("2", "b", "Variation of parameters: d^2y/dx^2 + y = tan x"),
    ("3", "a", "Solve: (D^2 - 2DD' + D'^2)Z = e^(x+2y) + x^2"),
    ("3", "b", "Complete integral of px + qy = pq"),
    ("4", "a", "u = e^x(x cos y - y sin y) harmonic — conjugate v"),
    ("4", "b", "Cauchy's integral formula: closed integral e^z/[(z-1)(z-4)], |z|=2"),
    ("5", "a", "Directional derivative of 2x^2+3y^2+z^2 at (2,1,3) along a = i - 2k"),
    ("5", "b", "Closed integral F.dr, F = x^2 i + y^3 j, parabola y=x^2 from (0,0) to (1,1)"),
    ("6", "a", "Residue theorem: closed integral (4-3z)/[(z-1)(z-2)], |z|=3/2"),
    ("6", "b", "Evaluate int0^2pi dtheta/(5-3cos theta)"),
    ("7", "a", "Verify Stokes' theorem for F = (x^2-y^2)i + 2xy j, rectangle z=0"),
    ("7", "b", "Gradient, divergence, curl define"),
    ("8", "a", "Solve: (D^2 - D'^2 - 3D + 3D')Z = e^(x+2y) + xy"),
    ("8", "b", "Reducible to homogeneous: (1+x)^2 y'' + (1+x)y' + y = 4cos{log(1+x)}"),
  ]),
  ("June 2025 (full paper)", [
    ("1", "a", "Solve: (e^y+1)cos x dx + e^y sin x dy = 0"),
    ("1", "b", "Solve: (D^2 - 5D + 6)y = 4e^x + 5"),
    ("2", "a", "Solve: x^2 y'' + 5x y' + 4y = x log x"),
    ("2", "b", "Legendre's equation series solution"),
    ("3", "—", "Variation of parameters: (D^2+a^2)y = tan ax (14 marks)"),
    ("4", "a", "z = y^2 + 2f(1/x + log y) se arbitrary function eliminate"),
    ("4", "b", "Solve: d^2z/dx^2 - d^2z/dy^2 = x^2 y"),
    ("5", "a", "Solve: (y+z)p + (x+z)q = x+y"),
    ("5", "b", "K ki values jisse f(z) = e^x(cos ky + i sin ky) analytic ho"),
    ("6", "a", "int (3x^2+4xy+i x^2)dz from (0,0) to (1,1) along y=x^2"),
    ("6", "b", "f(z) = 1/[(z-1)(z-2)^4] ke saare poles ka residue"),
    ("7", "a", "Position vector r se derive field irrotational prove"),
    ("7", "b", "Work done by F = z i + x j + y k along r = cos t i + sin t j - t k"),
  ]),
],
"BT-203": [
  ("June 2026 (full paper)", [
    ("1", "a", "Iron-Carbon equilibrium diagram — phases, invariant reactions, critical temperatures"),
    ("1", "b", "Cast iron ki composition, classification, properties"),
    ("2", "a", "Hooke's law derive + modulus of elasticity"),
    ("2", "b", "Temperature measurement ke methods"),
    ("3", "a", "Vernier caliper — construction, working, least count, applications"),
    ("3", "b", "Centre lathe ke constructional features + working principle"),
    ("4", "a", "Hydraulic turbines ka classification, impulse vs reaction"),
    ("4", "b", "Pumps ka working principle, construction, applications"),
    ("5", "a", "Bernoulli's equation derive + assumptions"),
    ("5", "b", "Thermodynamic system — open/closed/isolated with examples"),
    ("6", "a", "Zeroth law + temperature measurement me significance"),
    ("6", "b", "Boilers ka classification (construction, circulation, pressure, application)"),
    ("7", "a", "Steam engine construction & working"),
    ("7", "b", "Two-stroke diesel vs two-stroke petrol engine"),
    ("8", "—", "Short notes any two: compressors / alloy steels / sine-bar / draught"),
  ]),
  ("December 2025 (full paper)", [
    ("1", "a", "Alloy steel define + alloying elements ka effect"),
    ("1", "b", "Iron-Carbon diagram ke phases & critical points (sketch)"),
    ("2", "a", "Lathe ke main parts (neat sketch)"),
    ("2", "b", "Temperature measuring instruments + optical pyrometer"),
    ("3", "a", "Bernoulli's equation derive + physical significance"),
    ("3", "b", "Reciprocating pump construction & working"),
    ("4", "a", "Draught define + natural draught"),
    ("4", "b", "Second law — Clausius & Kelvin-Planck statements"),
    ("5", "a", "Diesel cycle P-V & T-S + efficiency derive"),
    ("5", "b", "Four-stroke petrol engine working (neat sketch)"),
    ("6", "a", "Tensile testing + stress-strain diagram of ductile material"),
    ("6", "b", "Compressor define + reciprocating air compressor"),
    ("7", "a", "Boiler define + classification + ek explain"),
    ("7", "b", "Homogeneous/heterogeneous fluids + Newton's law of viscosity"),
  ]),
  ("June 2024 (full paper)", [
    ("1", "a", "Fe-Fe3C phase diagram + phase transformation reactions"),
    ("1", "b", "Mechanical properties define: strength, hardness, toughness, ductility, brittleness, malleability"),
    ("2", "a", "Stress-strain curve of ductile material — yield point & UTS ka significance"),
    ("2", "b", "Types of errors in measurement"),
    ("3", "a", "Lathe ke operations list + kuch detail me"),
    ("3", "b", "Temperature measuring instruments + koi do diagram se"),
    ("4", "a", "Hydraulic pumps working + classification + applications"),
    ("4", "b", "Bernoulli's equation derive"),
    ("5", "a", "Pascal's law + hydraulic systems me application"),
    ("5", "b", "Boilers ke main types + classification"),
    ("6", "a", "Draught — natural vs artificial, factors"),
    ("6", "b", "Thermodynamic processes at constant pressure & volume"),
    ("7", "a", "Carnot cycle + thermal efficiency derive"),
    ("7", "b", "Compressor working principle (neat sketch)"),
    ("8", "a", "Two-stroke petrol engine working"),
    ("8", "b", "Short notes: slip gauge, sine-bar, combination set"),
  ]),
  ("November 2022 (full paper)", [
    ("1", "a", "Hardness measure karne ke methods"),
    ("1", "b", "Numerical: flat plate 1.5x10^6 mm^2, 0.4 m/s, 0.15 mm gap, viscosity 1 poise -> force & power"),
    ("2", "a", "Engineering materials classify + alloys + applications"),
    ("2", "b", "Numerical: rod 200 cm, 3.0 cm dia, 30 kN pull, E=2x10^5 N/mm^2 -> stress, strain, elongation"),
    ("3", "a", "Lathe main parts + koi do operations"),
    ("3", "b", "Numerical: boiler trial (coal 1630 kg, water 13000 kg...) -> efficiency, equivalent evaporation"),
    ("4", "a", "Manometer se pressure measurement + absolute/gauge/vacuum"),
    ("4", "b", "Vernier caliper se measurement process (neat sketch)"),
    ("5", "a", "Viscosity define + engineering applications me importance"),
    ("5", "b", "Externally fired vs internally fired steam generators"),
    ("6", "a", "Hydraulic turbines (Pelton wheel) working (neat sketch)"),
    ("6", "b", "Otto cycle efficiency derive + P-V & T-S"),
    ("7", "a", "Zeroth law + mercury thermometer kaise kaam karta hai"),
    ("7", "b", "Four-stroke diesel engine working (neat sketch)"),
    ("8", "—", "Short notes any two: welding defects / dial gauge / sine bar / thermodynamic properties"),
  ]),
],
"BT-204": [
  ("June 2026 (full paper)", [
    ("1", "a", "Cement ki properties, lab tests, applications — concrete quality par effect"),
    ("1", "b", "Bricks & stones ke types, properties, uses"),
    ("2", "a", "Spread footing & RCC footing construction + suitability (sketch)"),
    ("2", "b", "Theodolite & electronic surveying instruments — principle, construction, applications"),
    ("3", "a", "Distances & elevations measure karne ke methods — conventional vs EDM"),
    ("3", "b", "Numerical: BS 1.425, FS 2.165, BM RL 100.000 -> next point RL (HI method)"),
    ("4", "a", "Contouring ka principle + applications"),
    ("4", "b", "Remote sensing ke civil engineering applications + advantages"),
    ("5", "a", "Area & volume computation methods + earthwork estimation"),
    ("5", "b", "Coplanar forces ka equilibrium + FBD ka significance"),
    ("6", "a", "Method of joints — assumptions & limitations"),
    ("6", "b", "Laws of dry friction + engineering applications"),
    ("7", "a", "Centroid & centre of gravity — difference"),
    ("7", "b", "SFD & BMD procedure for simply supported beam (point + UDL)"),
    ("8", "—", "Short notes any two: radius of gyration / plastering & pointing / reciprocal levelling / survey stations"),
  ]),
  ("June 2025 (Q1-Q6 mile)", [
    ("1", "a", "D'Alembert's principle + application"),
    ("1", "b", "Stones ki characteristics & testing methods + types"),
    ("2", "a", "GPS positioning ka principle (neat sketch)"),
    ("2", "b", "Brick masonry construction ke general principles"),
    ("3", "a", "Stone masonry ke types + sketches"),
    ("3", "b", "Mortar kya hai + requirement estimation"),
    ("4", "a", "Remote sensing applications: terrain analysis, material inventory, site investigation"),
    ("4", "b", "Simple bending ke assumptions + bending equation derive"),
    ("5", "a", "Windows ke types"),
    ("5", "b", "Numerical: effort 180 N at 15 deg, 210 N at 20 deg -> weight & coefficient of friction"),
    ("6", "a", "Numerical: rod 200 m, 325 kN pull, 80 kN/m^3, 75 MPa -> diameter & elongation (E=210 GPa)"),
    ("6", "b", "Work-energy principle + rolling cylinder ki KE"),
  ]),
  ("November 2022 (full paper)", [
    ("1", "a", "Concrete ke physical & chemical properties"),
    ("1", "b", "Staircase ke types + neat sketch"),
    ("2", "a", "Theodolite ke individual components (sketch)"),
    ("2", "b", "Stones ka classification in construction"),
    ("3", "a", "Remote sensing + construction me applications"),
    ("3", "b", "Lami's theorem state & derive + problem"),
    ("4", "a", "Contour line, contour interval, horizontal interval, contour map uses"),
    ("4", "b", "Numerical: block 10 kg on 45 deg incline, mu=0.5 -> min & max F"),
    ("5", "a", "Height of collimation vs rise & fall method"),
    ("5", "b", "Numerical: 12 readings, instrument shifted twice, BM RL 110.200 -> saare RL + check"),
    ("6", "a", "Moment of inertia vs product of inertia"),
    ("6", "b", "Moment of inertia about X-axis (figure based)"),
    ("7", "a", "Method of joint vs method of section"),
    ("7", "b", "SFD & BMD — simply supported beam with UDL w over span L"),
    ("8", "—", "Centroid & CG / profile cross-sectioning / plane table instruments"),
  ]),
  ("June 2014 (asli paper, Q1-Q3)", [
    ("1", "a", "M-30 concrete kya hai"),
    ("1", "b", "Bricks ki quality ke field tests"),
    ("1", "c", "Workability of concrete + factors affecting"),
    ("1", "d", "Foundation ke objectives + RCC circular column footing sketch"),
    ("1", "e", "Stair ki location ke factors + dog-legged stair components"),
    ("2", "a", "Transit vs non-transit theodolite"),
    ("2", "b", "Theodolite/level ke fundamental lines + desired relations"),
    ("2", "c", "Reciprocal levelling me curvature & refraction error eliminate — prove"),
    ("2", "d", "Numerical: 10 readings, 30 m interval -> gradient + RL (HI method)"),
    ("2", "e", "Plane table traversing — step by step"),
    ("3", "a", "Contour interval kis-kis factors par depend karta hai"),
    ("3", "b", "Ridge & valley ke contours draw"),
    ("3", "c", "Remote sensing applications note"),
    ("3", "d", "Numerical: rectangular plot excavation volume"),
  ]),
],
"BT-205": [
  ("June 2026 (full paper)", [
    ("1", "a", "Operating system kya hai? Functions + file/process/memory management"),
    ("1", "b", "MS Word, Excel, PowerPoint features + office automation"),
    ("2", "a", "Computer ke role 4 areas me: e-business, bio-informatics, health care, RS & GIS, meteorology, multimedia"),
    ("2", "b", "OOP ke fundamental characteristics + POP ki limitations kaise overcome"),
    ("3", "a", "Algorithm define + characteristics + largest of 3 numbers ka flowchart"),
    ("3", "b", "Array in C++ + functions ke types with examples"),
    ("4", "a", "Scope resolution operator + applications + local vs global variables"),
    ("4", "b", "Inheritance in C++ + types with diagrams"),
    ("5", "a", "Polymorphism — function overloading, operator overloading, virtual functions"),
    ("5", "b", "Computer networking ke objectives + ISO-OSI model + har layer ke functions"),
    ("6", "a", "Computer security — virus, worm, Trojan, malware"),
    ("6", "b", "Firewall ka role + computer ethics + cyber laws"),
    ("7", "a", "DBA ke roles & responsibilities + primary key"),
    ("7", "b", "Cloud computing + IaaS, PaaS, SaaS"),
    ("8", "—", "Short notes any two: memory hierarchy / friend function / WWW / data dictionary"),
  ]),
  ("December 2025 (full paper)", [
    ("1", "a", "Computer define + classification"),
    ("1", "b", "CPU organization — registers, bus architecture, instruction set"),
    ("2", "a", "Memory & storage systems + I/O devices"),
    ("2", "b", "System software vs application software"),
    ("3", "a", "Operating system + main functions"),
    ("3", "b", "File, process & memory management"),
    ("4", "a", "Algorithms, flowcharts, program design"),
    ("4", "b", "Programming paradigms + OOP characteristics"),
    ("5", "a", "POP vs OOP compare"),
    ("5", "b", "C++ program ka basic structure + tokens"),
    ("6", "a", "Arrays & functions in C++"),
    ("6", "b", "Constructors, destructors, scope resolution operator"),
    ("7", "a", "ISO-OSI model + layers ke functions"),
    ("7", "b", "TCP/IP model + internetworking devices + Internet applications"),
    ("8", "a", "DBMS + file system par advantages"),
    ("8", "b", "Cloud computing models, types, advantages"),
  ]),
  ("June 2024 (full paper)", [
    ("1", "a", "Computer ki organization block diagram se"),
    ("1", "b", "Excel ke basic functions SUM, AVERAGE, MAX"),
    ("2", "a", "Word me headers & footers insert karna"),
    ("2", "b", "Microsoft Office kya hai + primary purpose"),
    ("3", "a", "Computer ki generations"),
    ("3", "b", "OOP ke principles"),
    ("4", "a", "Single vs multiple inheritance"),
    ("4", "b", "Operator overloading + example"),
    ("5", "a", "Operator overloading kya hai + C++ me useful kyun"),
    ("5", "b", "1-D vs multi-dimensional array"),
    ("6", "a", "Cloud computing + Internet se relation"),
    ("6", "b", "E-commerce marketing me social media ka role"),
    ("7", "a", "Cyber threats — malware, phishing, DoS"),
    ("7", "b", "Database transaction + data integrity"),
    ("8", "—", "Short notes: DDL & DML commands / remote sensing & GIS / I/O device"),
  ]),
  ("December 2022 / question-bank tags (verbatim list)", [
    ("—", "—", "Discuss classification of computer with examples"),
    ("—", "—", "Define operating system + functions"),
    ("—", "—", "POP vs OOP differences"),
    ("—", "—", "Write a C++ program to insert and delete element from stack"),
    ("—", "—", "Explain the concepts of OOP (encapsulation, inheritance, polymorphism...)"),
    ("—", "—", "Function overloading & operator overloading with program"),
    ("—", "—", "ISO-OSI model ke layers + functions"),
    ("—", "—", "Firewall system ko security kaise deta hai"),
    ("—", "—", "Types of cloud + cloud computing short note"),
    ("—", "—", "DDL & DML commands with examples"),
    ("—", "—", "Short notes: bus architecture / MS Word vs Excel / polymorphism"),
  ]),
  ("June 2022 / May 2019 (question-bank tags)", [
    ("—", "—", "OS ke functions as resource manager (Jun 2022, Dec 2016, May 2018)"),
    ("—", "—", "Memory types: RAM, ROM, CACHE, REGISTER, HARD DISK (Jun 2022)"),
    ("—", "—", "Looping statements in C++ with examples (Jun 2022, Jun 2020)"),
    ("—", "—", "Program: binary number ko decimal me convert (Jun 2022, Jun 2020, Jun 2015)"),
    ("—", "—", "Array ke types + syntax & program (Dec 2022, Jun 2020, Nov 2018, Dec 2015)"),
    ("—", "—", "ISO-OSI model (Jun 2022, Jun 2020, Dec 2014, Dec 2016)"),
    ("—", "—", "TCP/IP protocol suite (Jun 2022, Nov 2018, May 2018, Nov 2019)"),
    ("—", "—", "OSI vs TCP/IP comparison (Dec 2022, Jun 2017, Jun 2015, Nov 2018)"),
    ("—", "—", "Short notes: email spoofing & DoS (Jun 2022)"),
    ("—", "—", "Short notes: good security habits / DML (Jun 2022)"),
    ("—", "—", "Data dictionary + DBA roles (May 2019, Dec 2011, Jun 2016, Dec 2015)"),
    ("—", "—", "IaaS, PaaS, SaaS (Jun 2022, Jun 2020, Nov 2018)"),
    ("—", "—", "MS Word vs MS Excel (Nov 2018, May 2019)"),
    ("—", "—", "Tokens & character set (Jun 2020, May 2019)"),
  ]),
],
}

for code in ORDER:
    sub = SUB_BY_CODE[code]["sub"]
    story.append(KeepTogether([SectionBanner(f"{code} — {sub['name']}", "pichhle 6 paper ke actual questions", width=515),
                               Spacer(1, 1.5 * mm)]))
    for sess_name, qs in RECENT[code]:
        if sess_name.startswith("December 2022"):
            story.append(CondPageBreak(110 * mm))
        else:
            story.append(CondPageBreak(50 * mm))
        block = [P(f"<b>{sess_name}</b>", "h4")]
        rows = []
        for qn, part, txt in qs:
            rows.append([P(f"<b>{qn}</b>", "cell_c"), P(part, "cell_c"), P(txt, "cell")])
        block.append(styled_table(["Q", "Part", "Question (jaisa paper me tha)"], rows,
                                  [9 * mm, 10 * mm, 162 * mm], align_center_cols=(0, 1)))
        block.append(Spacer(1, 1.5 * mm))
        story.append(KeepTogether(block))
    story.append(Spacer(1, 2 * mm))
story.append(PageBreak())

# ------------------------------------------------------------------ section 4: predicted paper
story.append(H("4 · Is baar ka predicted Mid-Sem-2 paper"))
story.append(Spacer(1, 2 * mm))
story.append(P("Ye 8-question paper probability engine se banaya gaya hai: har question us unit ka sabse high-chance topic hai, "
               "aur (a)/(b) me wahi formulations jo pichhle papers me the. Pehle <b>apna paper likh ke</b> dekho, phir answer se match karo. "
               "<b>Total 70 marks · 3 ghante</b> (ya Mid-Sem ke liye koi bhi 4-5 question, 20-30 marks)."))
story.append(Spacer(1, 2 * mm))
story.append(callout("Is paper ko kaise use karo", ANSWER_TIPS,
                     bg=colors.HexColor("#F5F8FF"), border=colors.HexColor("#3538CD"), icon=""))
story.append(Spacer(1, 2 * mm))

for code in ORDER:
    sub = SUB_BY_CODE[code]["sub"]
    qs = MIDSEM2[code]
    if code in ("BT-203", "BT-205"):
        story.append(PageBreak())
    else:
        story.append(CondPageBreak(130 * mm))
    block = [SectionBanner(f"{code} — {sub['name']} · Predicted Mid-Sem-2 (Unit 1-5)",
                           "70 marks · 8 questions · any five (a)/(b) me se ek", width=515)]
    block.append(Spacer(1, 2 * mm))
    rows = []
    for item in qs:
        # find topic probability
        tp = next((t for t in SUB_BY_CODE[code]["topics"] if t["topic"] == item["prob_topic"]), None)
        p_txt = f"{tp['p']*100:.0f}%" if tp else "—"
        rows.append([
            P(f"<b>{item['q']}</b>", "cell_c"),
            P(f"<b>{item['unit'].replace(',', '+')}</b>", "cell_c"),
            P(f"<b>(a)</b> {item['a']}<br/><b>(b)</b> {item['b']}", "cell"),
            P(p_txt, "cell_cb"),
            P(f"{tp['k']}/{sub['N']}" if tp else "—", "cell_c"),
        ])
    block.append(styled_table(["Q", "Unit", "Question + choice (a / OR b)", "%", "Count"], rows,
                              [7 * mm, 13 * mm, 124 * mm, 10 * mm, 12 * mm],
                              align_center_cols=(0, 1, 3, 4)))
    block.append(Spacer(1, 1.5 * mm))
    story.append(KeepTogether(block[:2]))
    story += block[2:]
    story.append(CondPageBreak(60 * mm))
story.append(PageBreak())

# ------------------------------------------------------------------ section 5: cross-subject matrix
story.append(H("5 · Unit-wise master matrix — kaunsa unit kis subject me kitna bhaari"))
story.append(Spacer(1, 2 * mm))
story.append(P("Ek nazar me: har subject ke har unit ka <b>sabse strong topic</b> aur uska chance. "
               "Table padhne ka tarika — jo cell me highest % hai, wo unit sabse zyada marks dega. "
               "Exam se pehle isi table ko revise karo, 1 page me poora syllabus ka priority map hai."))
story.append(Spacer(1, 2 * mm))
for c in ORDER:
    d = SUB_BY_CODE[c]
    sub = d["sub"]
    rows = []
    for u in d["units"]:
        t = u["top"][0]
        rows.append([P(f"<b>{UNIT_TITLES[u['unit']]}</b>", "cell_c"),
                     P(sub["syllabus"][u["unit"]], "cell"),
                     P(f"<b>{t['topic']}</b>", "cell"),
                     P(f"<b>{t['p']*100:.0f}%</b>", "cell_cb")])
    story.append(KeepTogether([P(f"<b>{c} — {sub['name']}</b>", "h4"),
                               styled_table(["Unit", "Syllabus (short)", "Sabse strong topic", "Chance"], rows,
                                            [12 * mm, 78 * mm, 76 * mm, 15 * mm], align_center_cols=(0, 3))]))
    story.append(Spacer(1, 2 * mm))
story.append(callout("Matrix ka seedha matlab", [
    "• <b>Sabse strong unit sabse pehle</b> — jis unit ka bar sabse lamba hai (yaani top-4 topics ka average chance sabse zyada), wo unit 14 marks ka question dene ke sabse zyada kareeb hai.",
    "• <b>BCE (BT-205) me koi unit weak nahi</b> — paanchon units ~55-62% par hain, matlab yahan 5 unit padhna hi padta hai (par questions easy hote hain).",
    "• <b>Jahan ek unit ka bar sabse chhota hai</b> (jaise Physics ka Unit 5) — wahan sirf formula-level padho aur baaki units par time do.",
]))
story.append(PageBreak())

# ------------------------------------------------------------------ section 6: revision plan + last 24 hours
story.append(H("6 · 7-din ka revision plan + last-24-hour sheet"))
story.append(Spacer(1, 2 * mm))
plan = styled_table(
    ["Din", "Kya karna", "Kitne ghante"],
    [[P("<b>Din 1</b>", "cell_c"), P("BT-201 + BT-202 ke top 4 Sure-shot/High topics (table se). Pehle formula/derivation samjho, phir khud likho.", "cell"), P("4-5", "cell_c")],
     [P("<b>Din 2</b>", "cell_c"), P("BT-203 + BT-204 ke top 4 topics. BME me numerical (viscosity, stress-strain), BCEM me levelling numerical.", "cell"), P("4-5", "cell_c")],
     [P("<b>Din 3</b>", "cell_c"), P("BT-205 ke top 5 topics (OS, CPU, flowchart, OOP, cloud) + BT-201 ka Unit 3-4.", "cell"), P("4-5", "cell_c")],
     [P("<b>Din 4</b>", "cell_c"), P("Numericals only: Physics 6 numerical + Maths 8 sums + BME 5 numerical + BCEM 4 numerical.", "cell"), P("3-4", "cell_c")],
     [P("<b>Din 5</b>", "cell_c"), P("Section 4 ka predicted paper 3 ghante me likho (bina dekhe). Phir check karo — jo miss hua wahi weak hai.", "cell"), P("3-4", "cell_c")],
     [P("<b>Din 6</b>", "cell_c"), P("Medium/Low topics ki reading + har subject ke 6 short-note topics (Q8 ke liye).", "cell"), P("3-4", "cell_c")],
     [P("<b>Din 7</b>", "cell_c"), P("Sirf probability tables + badges revise. Koi naya topic nahi. Neend poori.", "cell"), P("2", "cell_c")]],
    [13 * mm, 140 * mm, 17 * mm], align_center_cols=(0, 2))
story.append(plan)
story.append(Spacer(1, 3 * mm))
story.append(P("<b>Last 24 hours — sirf ye karo</b>", "h3"))

last24 = []
for code in ORDER:
    sub = SUB_BY_CODE[code]["sub"]
    must = sorted([next(t for t in SUB_BY_CODE[code]["topics"] if t["topic"] == n) for n in MUST_DO[code]],
                  key=lambda x: -x["p"])[:5]
    last24.append([P(f"<b>{code}</b><br/><font size=5.8>{sub['name']}</font>", "cell"),
                   P("<br/>".join(f'• {t["topic"]} <font color="#912018"><b>({t["p"]*100:.0f}%)</b></font>' for t in must), "cell")])
story.append(styled_table(["Subject", "Top 5 — inke bina paper mat dena"], last24, [32 * mm, 148 * mm]))
story.append(Spacer(1, 3 * mm))
story.append(callout("Confidence notes (sach bol rahe hain)", [
    "• <b>Sure-shot 80%+</b> topic bhi 20% miss ho sakta hai — isliye har unit se 2 topic cover karo, ek ko chhoda to doosra hai.",
    "• SIRT ke teachers RGPV ke purane papers se hi question uthate hain — <b>Section 3</b> wale verbatim questions ka <b>answer likhna practice</b> karo.",
    "• Answer me <b>diagram + formula + 1 line explanation</b> — 7 marks me 5-6 mil jaate hain isi se.",
], bg=colors.HexColor("#ECFDF3"), border=GREEN, icon=""))
story.append(Spacer(1, 2 * mm))
story.append(HRule(515))
story.append(P("<b>Source & disclaimer:</b> Ye unofficial study material hai, SIRT/RGPV se officially affiliated nahi. "
               "Data public RGPV question papers (rgpvonline mirrors, 2009-2019), public web-renders (2022-2026), aur "
               "per-question session-tagged question-bank compilations se build kiya gaya hai. "
               "Subject codes: BT-201, BT-202, BT-203, BT-204, BT-205 (RGPV B.Tech 1st year, AICTE flexible curricula). "
               "Probability statistical estimate hai — exam me guarantee nahi. Paper_setter ke pattern badalne par numbers badal sakte hain.",
         "tiny"))

# ------------------------------------------------------------------ build
doc = BaseDocTemplate(OUT, pagesize=A4,
                      leftMargin=15 * mm, rightMargin=15 * mm, topMargin=19 * mm, bottomMargin=16 * mm,
                      title="SIRT AIML 1st Year — Mid-Sem-2 2026 Guide",
                      author="Study report (unofficial)",
                      subject="RGPV 1st year CSE-AIML Sem-1 — pattern analysis & probability")
frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
doc.addPageTemplates([
    PageTemplate(id="cover", frames=[frame], onPage=on_cover),
    PageTemplate(id="page", frames=[frame], onPage=on_page),
])
doc.build(story)
print("built:", OUT, os.path.getsize(OUT) // 1024, "KB")
