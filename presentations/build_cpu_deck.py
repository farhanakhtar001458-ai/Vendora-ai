"""Builds 'The CPU — Inside the brain of every computer' (23 slides, 16:9).

Run:  .venv/bin/python presentations/build_cpu_deck.py
Out:  presentations/The-CPU-Inside-the-Brain-of-Every-Computer.pptx
"""

import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.dml import MSO_LINE_DASH_STYLE

from deck_kit import (
    BG, BG_ALT, PANEL, PANEL_2, LINE, TEXT, MUTED, CYAN, AMBER, INDIGO,
    SW, SH, M, CW, RIGHT, FOOTER_Y,
    check_palette, blank, header, footer, card, stat_tile, callout, notes,
    divider, rect, ellipse, shape_text, textbox, text, para, rich_para, line,
    arrow, gradient_fill, Plot,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
OUT = os.path.join(HERE, "The-CPU-Inside-the-Brain-of-Every-Computer.pptx")

SRC_MERCURY = "Mercury Research, Q3 2026 CPU market share (reported by Tom's Hardware, Nov 2026)"
SRC_NODES = "TSMC N2 / Intel 18A / Samsung SF2 process documentation, 2025-2026"


# ---------------------------------------------------------------- slide 1
def slide_title(prs):
    s = blank(prs)
    s.shapes.add_picture(os.path.join(ASSETS, "cpu_hero.jpg"), Inches(0),
                         Inches(-0.7), width=Inches(16))
    veil = rect(s, 0, 0, SW, SH, fill=BG)
    gradient_fill(veil, [(0.0, "0B1220", 0.97), (0.36, "0B1220", 0.92),
                         (0.58, "0B1220", 0.50), (1.0, "0B1220", 0.05)], 0)
    text(s, 0.9, 1.92, 5.4, 0.26, "DEEP DIVE  ·  COMPUTER ARCHITECTURE", size=11,
         color=CYAN, bold=True, spc=2.2)
    text(s, 0.88, 2.28, 5.4, 1.15, "The CPU", size=68, color=TEXT, bold=True,
         line_spacing=1.0)
    text(s, 0.9, 3.52, 5.4, 0.5, "Inside the brain of every computer", size=22,
         color=TEXT)
    rect(s, 0.9, 4.22, 1.1, 0.05, fill=CYAN)
    text(s, 0.9, 4.52, 5.1, 1.0,
         "How a chip the size of a fingernail runs the modern world "
         "— and where it goes next", size=14.5, color=MUTED, line_spacing=1.35)
    text(s, 0.9, 6.55, 6.0, 0.3, "December 2026   ·   23 slides   ·   Sources on the last slide",
         size=11, color=MUTED)
    notes(s, "Opening. Hook the room with one idea: everything you have ever done on a "
             "computer was executed by a chip the size of a fingernail, running a loop "
             "billions of times a second. This deck has four parts: how a CPU works, what "
             "makes it fast, how it is built, and where it is going. Say up front that the "
             "talk ends with five takeaways they can use when they next read a spec sheet.")
    return s


# ---------------------------------------------------------------- slide 2
def era_card(s, x, y, w, h, year, name, rows, note, accent):
    rect(s, x, y, w, h, fill=PANEL, line=LINE, lw=0.75, radius=0.16)
    text(s, x + 0.34, y + 0.30, w - 0.68, 0.26, year, size=12, color=accent, bold=True,
         spc=1.8)
    text(s, x + 0.34, y + 0.60, w - 0.68, 0.46, name, size=24, color=TEXT, bold=True)
    line(s, x + 0.34, y + 1.22, x + w - 0.34, y + 1.22, LINE, 0.75)
    yy = y + 1.42
    for value, label in rows:
        tb, tf = textbox(s, x + 0.34, yy, w - 0.68, 0.44)
        rich_para(tf, [(value, 19, accent, True), ("  " + label, 12.5, MUTED, False)],
                  first=True)
        yy += 0.52
    text(s, x + 0.34, y + h - 0.62, w - 0.68, 0.4, note, size=11.5, color=MUTED,
         line_spacing=1.2)


def slide_hook(prs):
    s = blank(prs)
    header(s, "Why it matters", "In 54 years, the transistor count grew 80 million times")
    era_card(s, M, 1.90, 4.55, 3.72, "1971", "Intel 4004",
             [("2,300", "transistors"), ("740 kHz", "clock speed"),
              ("10 µm", "process (10,000 nm)")],
             "Designed for a printing calculator. The first commercial microprocessor.",
             CYAN)
    era_card(s, 7.98, 1.90, 4.55, 3.72, "2025", "Apple M3 Ultra",
             [("184 billion", "transistors"), ("3 nm", "process"),
              ("2 dies", "fused into one processor")],
             "Runs a Mac Studio: up to 32 CPU cores and 80 GPU cores.",
             CYAN)
    text(s, 5.45, 2.72, 2.45, 0.5, "×80,000,000", size=30, color=AMBER, bold=True,
         align=PP_ALIGN.CENTER)
    text(s, 5.45, 3.30, 2.45, 0.8, "≈ 26 doublings\none every ~2 years", size=12,
         color=MUTED, align=PP_ALIGN.CENTER, line_spacing=1.3)
    arrow(s, 5.55, 4.42, 7.78, 4.42, MUTED, 2.0)
    callout(s, M, 5.88, CW, 0.82,
            " the number of transistors on a chip doubles roughly every two years. "
            "It is an observation about economics, not a law of physics.",
            bold_lead="Moore's Law (1965):")
    footer(s, "Intel; Computer History Museum; Apple. Transistor counts as published by the manufacturers.",
           2)
    notes(s, "The hook. In 1971 the 4004 held 2,300 transistors and ran at 740 kHz. "
             "The M3 Ultra holds 184 billion — exactly 80 million times more. That is "
             "26 doublings in 54 years, one every two years: Moore's Law. But the next "
             "slides show that this number hides a problem. Transistors kept multiplying "
             "while clock speed and power stopped improving in 2005.")
    return s


# ---------------------------------------------------------------- slide 4
def slide_anatomy(prs):
    s = blank(prs)
    header(s, "01 · How it works", "A CPU is a machine that runs instructions",
           "Fetch, decode, execute, repeat. Everything else in the chip exists to make that loop fast.")
    rect(s, M, 2.02, 7.3, 4.28, fill=None, line=CYAN, lw=1.5, radius=0.18)
    text(s, 1.05, 2.16, 3.0, 0.24, "ONE CPU CORE", size=10.5, color=CYAN, bold=True, spc=1.6)
    blocks = [
        (1.05, 2.52, "Control unit", "Fetches each instruction and tells the rest of the chip what to do."),
        (4.55, 2.52, "ALU", "Arithmetic and logic: add, compare, shift, AND / OR."),
        (1.05, 4.34, "Registers", "A few dozen ultra-fast slots holding the data being worked on."),
        (4.55, 4.34, "Cache", "Small, fast memory that keeps recent data next to the core."),
    ]
    for x, y, title, body in blocks:
        rect(s, x, y, 3.3, 1.62, fill=PANEL, line=LINE, lw=0.75, radius=0.12)
        tb, tf = textbox(s, x + 0.24, y + 0.22, 2.82, 1.2)
        para(tf, title, 15, TEXT, bold=True, first=True)
        para(tf, body, 12, MUTED, space_before=5, line_spacing=1.2)
    rect(s, 8.95, 2.52, 3.58, 1.5, fill=PANEL_2, line=LINE, lw=0.75, radius=0.12)
    tb, tf = textbox(s, 9.2, 2.74, 3.1, 1.1)
    para(tf, "Main memory (RAM)", 15, TEXT, bold=True, first=True)
    para(tf, "16–64 GB  ·  ~80–100 ns per access", 12, MUTED, space_before=5)
    para(tf, "200+ clock cycles away", 12, AMBER, bold=True, space_before=3)
    rect(s, 8.95, 4.44, 3.58, 1.5, fill=PANEL_2, line=LINE, lw=0.75, radius=0.12)
    tb, tf = textbox(s, 9.2, 4.66, 3.1, 1.1)
    para(tf, "Input / output", 15, TEXT, bold=True, first=True)
    para(tf, "Keyboard, storage, network, GPU — all far slower than the core.", 12,
         MUTED, space_before=5, line_spacing=1.2)
    arrow(s, 8.16, 3.27, 8.9, 3.27, MUTED, 1.75)
    arrow(s, 8.16, 5.19, 8.9, 5.19, MUTED, 1.75)
    text(s, 8.1, 2.98, 0.9, 0.22, "bus", size=9.5, color=MUTED, align=PP_ALIGN.CENTER)
    footer(s, "TechSpot, 'Anatomy of a CPU'; standard von Neumann architecture.", 4)
    notes(s, "The whole chip exists to run one loop. The control unit fetches an instruction "
             "and decodes it; the ALU does the arithmetic and logic; registers hold the data "
             "being worked on right now; cache keeps recent data close. The key point is the "
             "gap on the right: RAM is 200 or more clock cycles away, so the chip is designed "
             "around never waiting for it.")
    return s


# ---------------------------------------------------------------- slide 5
def slide_cycle(prs):
    s = blank(prs)
    header(s, "01 · How it works", "Every instruction goes through the same four steps",
           "The instruction cycle, shown with one example instruction: ADD R1, R2.")
    steps = [
        ("Fetch", "Read the next instruction from cache, at the address held in the program counter.",
         "ADD R1, R2"),
        ("Decode", "Split it into an opcode and operands. Complex x86 instructions become micro-ops.",
         "ADD  ·  R1, R2"),
        ("Execute", "The ALU, floating-point, load/store or branch unit does the actual work.",
         "R1 + R2"),
        ("Write back", "Store the result in a register or cache — then start the next instruction.",
         "R1 ← result"),
    ]
    w, gap = 2.72, 0.283
    for i, (title, body, example) in enumerate(steps):
        x = M + i * (w + gap)
        card(s, x, 2.05, w, 3.12, title, body, accent=CYAN, num=i + 1, title_size=18,
             body_size=13)
        chip = rect(s, x + 0.32, 4.36, w - 0.64, 0.52, fill=PANEL_2, line=LINE, lw=0.75,
                    radius=0.08)
        shape_text(chip, example, 12, CYAN, bold=True)
        chip.text_frame.paragraphs[0].runs[0].font.name = "Courier New"
        if i < 3:
            arrow(s, x + w + 0.05, 3.60, x + w + gap - 0.05, 3.60, MUTED, 1.75)
    callout(s, M, 5.50, CW, 0.95,
            " one clock tick lasts 0.25 nanoseconds. In that time a signal travels only a "
            "few centimetres — about the width of the chip. That is why a core must do "
            "many things at once.",
            bold_lead="At 4 GHz,")
    footer(s, "Standard fetch-decode-execute cycle; pipeline depths of 14-20 stages in current desktop and mobile cores.",
           5)
    notes(s, "Walk the four steps with a simple example: ADD R1, R2. Fetch reads the bytes "
             "at the program counter. Decode works out it is an add of two registers. Execute "
             "sends it to the ALU. Write back stores the answer. Then the loop repeats. The "
             "callout is the intuition for the next slide: at 4 GHz a tick is a quarter of a "
             "nanosecond, and signals travel only a few centimetres in that time, so the core "
             "has to work on many instructions at once.")
    return s


# ---------------------------------------------------------------- slide 6
def slide_pipeline(prs):
    s = blank(prs)
    header(s, "01 · How it works", "The pipeline: doing many things at once",
           "Each stage works on a different instruction every clock tick.")
    stages = ["Fetch", "Decode", "Rename", "Execute", "Retire"]
    col_x = [1.9 + i * 1.26 for i in range(5)]
    for i, name in enumerate(stages):
        text(s, col_x[i], 2.22, 1.18, 0.26, name.upper(), size=10.5, color=CYAN,
             bold=True, align=PP_ALIGN.CENTER, spc=1.0)
    for t in range(5):
        y = 2.66 + t * 0.60
        text(s, M, y + 0.11, 1.0, 0.26, f"Tick {t + 1}", size=11, color=MUTED)
        for i in range(5):
            stage = t - i
            if 0 <= stage <= 4:
                c = rect(s, col_x[stage], y, 1.18, 0.46, fill=CYAN, radius=0.08)
                shape_text(c, f"Instr {i + 1}", 11.5, BG, bold=True)
            else:
                rect(s, col_x[i], y, 1.18, 0.46, fill=PANEL, line=None, radius=0.08,
                     fill_alpha=0.55)
    facts = [
        ("14–20 stages deep", "Real cores split the work far finer than this five-stage textbook pipeline."),
        ("Hundreds in flight", "A 6-wide core at 4 GHz must push six new instructions into the pipeline every 0.25 ns."),
        ("Mistakes are expensive", "A mispredicted branch flushes the pipeline: 15–20 cycles of work thrown away."),
    ]
    for i, (title, body) in enumerate(facts):
        card(s, 8.62, 2.22 + i * 1.32, 3.91, 1.18, title, body, accent=AMBER if i == 2 else CYAN,
             title_size=14.5, body_size=11.5, pad=0.22)
    text(s, M, 5.86, 7.3, 0.5,
         "Without pipelining, a five-stage core would finish one instruction every five "
         "ticks. With it: one every tick.", size=11.5, color=MUTED, line_spacing=1.25)
    footer(s, "Pipeline depth and issue width from published analyses of Intel, AMD and Apple cores.", 6)
    notes(s, "Read the grid diagonally. On tick 3, instruction 1 is executing, instruction 2 "
             "is being renamed, instruction 3 is decoding and instruction 4 is being fetched. "
             "The cost of this design is that a wrong guess about a branch means throwing away "
             "everything in the pipeline — 15 to 20 cycles. That is why branch prediction "
             "matters so much, and it is the next slide.")
    return s


# ---------------------------------------------------------------- slide 7
def slide_tricks(prs):
    s = blank(prs)
    header(s, "01 · How it works", "Three tricks turn a slow loop into a fast core",
           "All three attack the same problem: never let the execution units sit idle.")
    cards = [
        ("Branch prediction", "Guess which way an if-statement or loop will go and fetch ahead. "
                              "Modern predictors are right more than 95% of the time."),
        ("Out-of-order execution", "Run whichever instruction has its inputs ready. A reorder "
                                   "buffer tracks 100–500 operations in flight and retires them in program order."),
        ("Superscalar", "Do several things per tick. AMD Zen 4 dispatches up to 6 micro-ops "
                        "per cycle; Apple cores decode 8 or more instructions."),
    ]
    for i, (title, body) in enumerate(cards):
        card(s, M + i * 4.0, 2.05, 3.73, 3.42, title, body, accent=CYAN, num=f"0{i + 1}",
             title_size=18, body_size=13.5)
    callout(s, M, 5.74, CW, 0.84,
            " instructions per clock — the real measure of a core's design, and the reason "
            "a modern 3 GHz core leaves a 2005-era 3 GHz core behind.",
            bold_lead="Together they raise IPC:")
    footer(s, "Branch-predictor accuracy >95% on typical code; Zen 4 dispatch width 6 micro-ops/cycle (AMD); Apple decode width (TechSpot).",
           7)
    notes(s, "Branch prediction: the core guesses the outcome of a branch and keeps fetching. "
             "Right more than 95% of the time; wrong means a flush. Out-of-order execution: "
             "while one instruction waits for data, run a later independent one; the reorder "
             "buffer makes the result look exactly as if everything ran in order. Superscalar: "
             "several execution units, several instructions per tick. All three raise IPC.")
    return s


# ---------------------------------------------------------------- slide 8
def slide_cache(prs):
    s = blank(prs)
    header(s, "01 · How it works", "Memory is the real bottleneck",
           "A trip to RAM costs 200+ clock cycles. That is why most of a CPU's silicon is cache.")
    rows = [
        ("L1 cache", "32–80 KB · private", 4, "~1 ns", CYAN),
        ("L2 cache", "0.5–2 MB · private", 12, "~3–4 ns", CYAN),
        ("L3 cache", "16–96 MB · shared", 40, "~10–20 ns", CYAN),
        ("Main memory", "16–64 GB · off-chip", 200, "~80–100 ns", AMBER),
    ]
    bx, max_w, max_v = 3.45, 5.4, 200
    for i, (name, sub, cycles, ns, col) in enumerate(rows):
        y = 2.28 + i * 0.98
        text(s, M, y + 0.02, 2.5, 0.28, name, size=14.5, color=TEXT, bold=True)
        text(s, M, y + 0.30, 2.5, 0.26, sub, size=10.5, color=MUTED)
        bw = max_w * cycles / max_v
        rect(s, bx, y, bw, 0.5, fill=col, radius=0.06)
        label = f"{cycles}+ cycles · {ns}" if cycles >= 200 else f"{cycles} cycles · {ns}"
        if bw > 2.4:
            shape_text(rect(s, bx, y, bw, 0.5, fill=col, radius=0.06), label, 12, BG,
                       bold=True, align=PP_ALIGN.RIGHT)
        else:
            text(s, bx + bw + 0.14, y + 0.12, 2.6, 0.28, label, size=12, color=TEXT)
    stat_tile(s, 9.30, 2.28, 3.23, 3.38, "40–50%", "of the die area of a high-performance CPU is cache memory",
              accent=CYAN, value_size=38, label_size=13.5)
    line(s, 9.56, 4.02, 12.27, 4.02, LINE, 0.75)
    legend = [("Cache", "40–50%", CYAN), ("Control logic", "30–40%", INDIGO),
              ("Arithmetic units", "5–10%", AMBER)]
    for i, (name, pct, col) in enumerate(legend):
        yy = 4.16 + i * 0.40
        rect(s, 9.56, yy + 0.07, 0.16, 0.16, fill=col, radius=0.04)
        text(s, 9.84, yy, 1.7, 0.26, name, size=11.5, color=MUTED)
        text(s, 11.30, yy, 0.97, 0.26, pct, size=11.5, color=TEXT, bold=True,
             align=PP_ALIGN.RIGHT)
    footer(s, "Typical cache sizes and latencies for current desktop and mobile cores; die-area split from CPU/GPU/NPU architecture analyses.",
           8)
    notes(s, "This is the single most important constraint on CPU design. L1 answers in about "
             "4 cycles, L2 in 12, L3 in 40, and RAM in 200 or more. The bars are linear, so "
             "the L1 bar is almost invisible — that is the point. The way around it is to "
             "spend silicon on cache: roughly half the die, against five to ten percent for "
             "actual arithmetic units.")
    return s


# ---------------------------------------------------------------- slide 9
def slide_cores(prs):
    s = blank(prs)
    header(s, "01 · How it works", "Cores: many processors on one chip",
           "A core is a complete processor. A laptop chip carries 4 to 24 of them; a server chip, 128 or more.")
    items = [
        ("One core, one pipeline", "Each core has its own control unit, ALU, registers and "
                                   "L1/L2 cache, and runs its own instruction stream."),
        ("Threads share a core", "Simultaneous multithreading lets one core work on two "
                                 "threads, so 12 cores can appear to the OS as 24."),
        ("Hybrid: big cores + small cores", "Performance cores take the heavy work; efficiency "
                                            "cores handle background tasks at a fraction of the power."),
    ]
    for i, (title, body) in enumerate(items):
        card(s, M, 2.05 + i * 1.44, 7.3, 1.3, title, body, accent=CYAN, title_size=15,
             body_size=12.5, pad=0.24)
    gx, gy, cell, gap = 9.33, 2.20, 0.62, 0.14
    layout = [[CYAN] * 4, [INDIGO] * 4, [INDIGO] * 4, [AMBER] * 4]
    for r in range(4):
        for c in range(4):
            rect(s, gx + c * (cell + gap), gy + r * (cell + gap), cell, cell,
                 fill=layout[r][c], radius=0.09)
    text(s, 8.9, 5.30, 3.63, 0.28, "Intel Core Ultra X9 388H", size=13.5, color=TEXT,
         bold=True, align=PP_ALIGN.CENTER)
    text(s, 8.9, 5.60, 3.63, 0.28, "4 P + 8 E + 4 LP E cores · up to 5.1 GHz", size=11.5,
         color=MUTED, align=PP_ALIGN.CENTER)
    legend = [("P-core", CYAN), ("E-core", INDIGO), ("LP E-core", AMBER)]
    lx = 9.05
    for name, col in legend:
        rect(s, lx, 6.02, 0.2, 0.2, fill=col, radius=0.04)
        text(s, lx + 0.28, 5.99, 1.05, 0.26, name, size=10.5, color=MUTED)
        lx += 1.2
    footer(s, "Intel Core Ultra Series 3 (Panther Lake) specifications, launched January 2026.", 9)
    notes(s, "A core is an independent processor. Threads are a cheaper way to fill a core: "
             "two threads share one pipeline. Since 2020 the big idea is hybrid design — "
             "the grid on the right is Intel's 16-core laptop chip: four performance cores, "
             "eight efficiency cores, and four low-power cores that handle email sync and "
             "music while the big cores sleep.")
    return s


# ---------------------------------------------------------------- slide 11
def slide_equation(prs):
    s = blank(prs)
    header(s, "02 · What makes it fast", "Performance = clock speed × IPC × cores",
           "Three numbers decide how fast a chip runs a real workload.")
    terms = [
        ("Clock speed", "GHz — how many ticks per second", CYAN),
        ("IPC", "instructions per tick — the quality of the design", AMBER),
        ("Cores", "how much work runs in parallel", INDIGO),
    ]
    bw, gapx = 3.3, 0.5
    x0 = (SW - (3 * bw + 2 * gapx)) / 2
    for i, (name, desc, col) in enumerate(terms):
        x = x0 + i * (bw + gapx)
        rect(s, x, 2.02, bw, 1.5, fill=PANEL, line=col, lw=1.25, radius=0.14)
        text(s, x + 0.2, 2.26, bw - 0.4, 0.4, name, size=22, color=col, bold=True,
             align=PP_ALIGN.CENTER)
        text(s, x + 0.25, 2.74, bw - 0.5, 0.6, desc, size=12, color=MUTED,
             align=PP_ALIGN.CENTER, line_spacing=1.2)
        if i < 2:
            text(s, x + bw, 2.50, gapx, 0.5, "×", size=26, color=MUTED,
                 align=PP_ALIGN.CENTER)
    card(s, M, 3.80, 5.75, 2.38, "GHz alone is a weak spec",
         "Intel's Core 2 Extreme at 2.93 GHz (2006) beat the Pentium 4 at 3.8 GHz (2004): "
         "a shorter pipeline and far more work done per tick.", accent=AMBER, title_size=17,
         body_size=13.5)
    card(s, 6.78, 3.80, 5.75, 2.38, "Cores need parallel software",
         "Amdahl's law: the serial part of a program does not speed up. A 16-core chip is "
         "not 16 times faster for every task.", accent=INDIGO, title_size=17, body_size=13.5)
    footer(s, "Hennessy & Patterson; Intel and AMD published specifications.", 11)
    notes(s, "This is the slide to remember when reading spec sheets. Clock speed is how "
             "often the chip ticks. IPC is how much it does per tick — pure design quality. "
             "Cores are parallelism. The Core 2 example proves the point: lower clock, faster "
             "chip. And cores only help if the software can be split up, which is Amdahl's law.")
    return s


# ---------------------------------------------------------------- slide 12
def slide_clock_chart(prs):
    s = blank(prs)
    header(s, "02 · What makes it fast", "Clock speed stopped climbing in 2005",
           "Peak clock of flagship desktop CPUs, 1971–2024.")
    p = Plot(1.5, 2.25, 7.6, 3.75, 1970, 2026, 0, 7)
    rect(s, p.px(2005), p.y, p.px(2026) - p.px(2005), p.h, fill=AMBER, fill_alpha=0.08)
    p.axes(s, [0, 2, 4, 6], [1971, 1980, 1990, 2000, 2010, 2020],
           y_fmt=lambda v: f"{v} GHz", x_fmt=str)
    data = [
        (1971, 0.00074), (1978, 0.005), (1985, 0.016), (1993, 0.066), (1997, 0.30),
        (2000, 1.5), (2004, 3.8), (2006, 2.93), (2011, 3.73), (2013, 3.9),
        (2017, 4.0), (2020, 4.9), (2023, 6.0), (2024, 6.2),
    ]
    p.series(s, data, CYAN, 2.25)
    text(s, p.px(2004) - 2.35, p.py(3.8) - 0.36, 2.2, 0.26, "Pentium 4 · 3.8 GHz · 115 W",
         size=10.5, color=TEXT, align=PP_ALIGN.RIGHT)
    text(s, p.px(1971) + 0.12, p.py(0) - 0.62, 2.3, 0.26, "Intel 4004 · 740 kHz", size=10.5,
         color=TEXT)
    text(s, p.px(2024) - 2.25, p.py(6.2) - 0.13, 2.1, 0.26, "Core i9-14900KS · 6.2 GHz",
         size=10.5, color=TEXT, align=PP_ALIGN.RIGHT)
    text(s, p.px(2005) + 0.14, p.y + p.h - 0.42, 2.6, 0.26, "4–6 GHz for 20 years",
         size=10.5, color=AMBER, bold=True)
    tiles = [
        ("5,000×", "faster clock, 1971 → 2004", CYAN),
        ("115 W", "heat from the 3.8 GHz Pentium 4", AMBER),
        ("+60%", "all the clock speed gained since 2004", CYAN),
    ]
    for i, (v, label, col) in enumerate(tiles):
        stat_tile(s, 9.55, 2.25 + i * 1.30, 2.98, 1.16, v, label, accent=col, value_size=26,
                  label_size=11.5)
    footer(s, "Manufacturer specifications for representative flagship desktop CPUs. Laptop chips run lower clocks.", 12)
    notes(s, "From 1971 to 2004 clock speed rose about 5,000 times. Then it stopped. The "
             "last big jump was the Pentium 4 at 3.8 GHz in 2004, drawing 115 watts. Since "
             "then the best desktop chips have crept from 3.8 to about 6.2 GHz — 60 percent "
             "in twenty years. The shaded band is the plateau. Next slide: why.")
    return s


# ---------------------------------------------------------------- slide 13
def slide_power_wall(prs):
    s = blank(prs)
    header(s, "02 · What makes it fast", "Why the clock stopped: the power wall",
           "Dennard scaling (1974) promised faster chips at constant heat. Around 2005 it broke.")
    cards = [
        ("Voltage hit a floor", "A transistor needs roughly 1 V to switch reliably, and "
                                "below ~0.7 V it stops working. Power scales with V², so a "
                                "frozen voltage makes every extra GHz cost heat."),
        ("Leakage took over", "At 65 nm the gate oxide was about 1.2 nm thick — five atoms. "
                              "Electrons tunnel straight through, even when the transistor "
                              "is supposed to be off."),
        ("Dark silicon", "You can build more transistors than you can power at once. A 2011 "
                         "study estimated 21% of a 22 nm chip must stay off — and over 50% at 8 nm."),
    ]
    for i, (title, body) in enumerate(cards):
        card(s, M + i * 4.0, 2.05, 3.73, 3.18, title, body, accent=AMBER if i == 1 else CYAN,
             num=i + 1, title_size=17, body_size=13)
    callout(s, M, 5.50, CW, 0.98,
            "Intel cancelled its 4 GHz-plus Pentium 4 successor in May 2004. Since then, "
            "progress has come from more cores, smarter architecture and efficiency — not faster clocks.",
            bold_lead="The pivot:  ")
    footer(s, "Dennard et al., IEEE JSSC (1974); Theis & Wong (2017); UC San Diego dark-silicon study (2011).", 13)
    notes(s, "Dennard scaling said: shrink a transistor and lower its voltage by the same "
             "factor, and you get more speed at the same heat. That bargain held for thirty "
             "years. It broke because voltage cannot go below about one volt without "
             "transistors failing to switch, and because at a few atoms thick the gate leaks. "
             "The result is dark silicon: more transistors than the power budget can switch at once.")
    return s


# ---------------------------------------------------------------- slide 15
def slide_timeline(prs):
    s = blank(prs)
    header(s, "03 · From sand to silicon", "Fifty-five years of CPUs in ten milestones",
           "Each step added transistors — then spent them on a new idea.")
    events = [
        ("1971", "Intel 4004", "2,300 transistors. The first commercial CPU."),
        ("1978", "Intel 8086", "29,000 transistors. The x86 instruction set."),
        ("1989", "Intel 486", "1.2 million transistors. The PC grows up."),
        ("1993", "Pentium", "3.1 million transistors. Superscalar."),
        ("2003", "AMD64", "x86-64: 64-bit computing goes mainstream."),
        ("2006", "Core 2 Duo", "291 million transistors. Multi-core arrives."),
        ("2012", "FinFET", "22 nm 3D transistors. Leakage falls."),
        ("2017", "AMD Zen", "Chiplets and high IPC."),
        ("2020", "Apple M1", "16 billion transistors. Arm on the desktop."),
        ("2025", "2 nm GAA", "First 2 nm chips ship."),
    ]
    axis_y = 3.92
    line(s, 0.95, axis_y, 12.4, axis_y, LINE, 1.5)
    lw_ = 2.0
    for i, (year, name, detail) in enumerate(events):
        x = 1.15 + i * 1.225
        ellipse(s, x - 0.085, axis_y - 0.085, 0.17, fill=CYAN if i < 9 else AMBER, line=BG, lw=1.5)
        if i == 0:
            lx, al = M, PP_ALIGN.LEFT
        elif i == 9:
            lx, al = RIGHT - lw_, PP_ALIGN.RIGHT
        else:
            lx, al = x - lw_ / 2, PP_ALIGN.CENTER
        if i % 2 == 0:
            line(s, x, axis_y - 0.10, x, axis_y - 0.24, LINE, 1.0)
            text(s, lx, 2.44, lw_, 0.28, year, size=15, color=CYAN, bold=True, align=al)
            text(s, lx, 2.74, lw_, 0.28, name, size=13, color=TEXT, bold=True, align=al)
            text(s, lx, 3.04, lw_, 0.6, detail, size=10.5, color=MUTED, align=al,
                 line_spacing=1.2)
        else:
            line(s, x, axis_y + 0.10, x, axis_y + 0.24, LINE, 1.0)
            text(s, lx, 4.20, lw_, 0.28, year, size=15, color=CYAN, bold=True, align=al)
            text(s, lx, 4.50, lw_, 0.28, name, size=13, color=TEXT, bold=True, align=al)
            text(s, lx, 4.80, lw_, 0.6, detail, size=10.5, color=MUTED, align=al,
                 line_spacing=1.2)
    callout(s, M, 5.72, CW, 0.82,
            " 80 million times more transistors than the 4004 — but the ideas changed "
            "just as much: pipelining, multi-core, 3D transistors, chiplets.",
            bold_lead="Today's chips have")
    footer(s, "Manufacturer specifications and announcements; transistor counts as published.", 15)
    notes(s, "Ten milestones, ten ideas. Note the pattern: every generation added transistors, "
             "but what the industry did with them changed — pipelining in the 486 era, "
             "superscalar with Pentium, 64-bit with AMD64, multi-core with Core 2, 3D "
             "transistors with FinFET, chiplets with Zen, and Arm on the desktop with the M1.")
    return s


# ---------------------------------------------------------------- slide 16
def slide_moore(prs):
    s = blank(prs)
    header(s, "03 · From sand to silicon", "Moore's Law: still doubling, but differently",
           "Transistors per chip, log scale. The largest chips now use several dies.")
    p = Plot(1.62, 2.22, 6.6, 3.78, 1970, 2026, 1e3, 1e13, log=True)
    for v in (1e4, 1e5, 1e7, 1e8, 1e10, 1e11):
        line(s, p.x, p.py(v), p.x + p.w, p.py(v), LINE, 0.5)
    p.axes(s, [1e3, 1e6, 1e9, 1e12], [1971, 1980, 1990, 2000, 2010, 2020],
           y_fmt=lambda v: {1e3: "1 K", 1e6: "1 M", 1e9: "1 B", 1e12: "100 B"}[v],
           x_fmt=str)
    ref = [(yr, 2300 * 2 ** ((yr - 1971) / 2.1)) for yr in range(1971, 2026)]
    for (x1, y1), (x2, y2) in zip(ref, ref[1:]):
        line(s, p.px(x1), p.py(y1), p.px(x2), p.py(y2), INDIGO, 1.25,
             MSO_LINE_DASH_STYLE.DASH)
    pts = [
        (1971, 2.3e3), (1978, 2.9e4), (1989, 1.2e6), (1993, 3.1e6),
        (2006, 2.91e8), (2020, 1.6e10), (2023, 9.2e10), (2025, 1.84e11),
    ]
    p.series(s, pts, CYAN, 2.0)
    for yr, v in pts:
        ellipse(s, p.px(yr) - 0.085, p.py(v) - 0.085, 0.17, fill=CYAN, line=BG, lw=1.5)
    ellipse(s, p.px(2025) - 0.085, p.py(1.84e11) - 0.085, 0.17, fill=AMBER, line=BG, lw=1.5)

    # hand-placed labels: every label sits clear of both the curve and the dashed line
    line(s, 1.84, 5.87, 2.26, 5.86, MUTED, 0.75)
    text(s, 2.30, 5.74, 1.6, 0.22, "Intel 4004 · 2,300", size=10, color=TEXT)
    text(s, 2.42, 4.50, 1.30, 0.22, "486 · 1.2 M", size=10, color=TEXT, align=PP_ALIGN.RIGHT)
    text(s, 4.47, 4.84, 1.30, 0.22, "Pentium · 3.1 M", size=10, color=TEXT)
    text(s, 4.30, 3.60, 1.42, 0.22, "Core 2 Duo · 291 M", size=10, color=TEXT,
         align=PP_ALIGN.RIGHT)
    text(s, 5.98, 3.06, 1.40, 0.22, "Apple M1 · 16 B", size=10, color=TEXT,
         align=PP_ALIGN.RIGHT)
    text(s, 7.98, 3.20, 1.25, 0.42, "M3 Max · 92 B\n(1 die)", size=10, color=TEXT,
         line_spacing=1.15)
    text(s, 8.28, 2.66, 1.22, 0.42, "M3 Ultra · 184 B\n(2 dies)", size=10, color=AMBER,
         bold=True, line_spacing=1.15)
    text(s, 5.75, 4.20, 1.60, 0.22, "×2 every ~2 years", size=10, color=INDIGO, bold=True)
    card(s, 9.55, 2.22, 2.98, 1.60, "26 doublings",
         "2,300 → 184 billion transistors in 54 years: one doubling every ~2 years.",
         accent=CYAN, title_size=16, body_size=12.5)
    card(s, 9.55, 4.04, 2.98, 1.96, "Not by shrinking alone",
         "Clock speed and power stopped scaling in 2005. Today's gains come from "
         "architecture, chiplets and 3D stacking.", accent=AMBER, title_size=16, body_size=12.5)
    footer(s, "Transistor counts as published by Intel, AMD, Apple and Nvidia. Dashed line: doubling every 2.1 years from the 4004.", 16)
    notes(s, "A log scale: every gridline is ten times the last. The line is Moore's Law — "
             "doubling every two years. The dots follow it for half a century. Two caveats. "
             "First, the 184-billion figure is two dies joined together; the largest single "
             "die is about 92 billion. Second, and more important: transistor count kept "
             "growing after 2005, but speed and power did not. That is why the next slide is "
             "about redesigning the transistor itself.")
    return s


# ---------------------------------------------------------------- slide 17
def slide_transistor(prs):
    s = blank(prs)
    header(s, "03 · From sand to silicon", "The 2 nm era: the transistor got a redesign",
           "Smaller switches leak more. The fix is to wrap the gate all the way around.")
    rect(s, M, 2.05, 5.3, 4.2, fill=PANEL, line=LINE, lw=0.75, radius=0.16)
    text(s, 1.15, 2.28, 2.1, 0.26, "FinFET", size=14, color=TEXT, bold=True,
         align=PP_ALIGN.CENTER)
    text(s, 3.95, 2.28, 2.1, 0.26, "Gate-all-around", size=14, color=TEXT, bold=True,
         align=PP_ALIGN.CENTER)
    line(s, 3.45, 2.30, 3.45, 5.95, LINE, 0.75)
    # FinFET schematic: the gate wraps over the top and both sides of the fin
    rect(s, 1.325, 5.05, 1.60, 0.42, fill=PANEL_2, line=LINE, lw=0.75)
    rect(s, 1.975, 3.05, 0.30, 2.00, fill=CYAN)
    rect(s, 1.40, 2.99, 1.45, 1.00, fill=AMBER, fill_alpha=0.45, line=AMBER, lw=1.0)
    text(s, 1.00, 4.38, 0.90, 0.24, "fin", size=10.5, color=CYAN, align=PP_ALIGN.RIGHT)
    text(s, 2.92, 3.38, 0.50, 0.24, "gate", size=10.5, color=AMBER)
    text(s, 0.925, 5.66, 2.4, 0.26, "gate on 3 sides", size=11.5, color=MUTED,
         align=PP_ALIGN.CENTER)
    text(s, 0.925, 5.92, 2.4, 0.24, "22 nm → 3 nm (2012–2022)", size=10, color=MUTED,
         align=PP_ALIGN.CENTER)
    # GAA schematic: the gate surrounds each horizontal sheet on all four sides
    rect(s, 3.975, 5.05, 1.60, 0.42, fill=PANEL_2, line=LINE, lw=0.75)
    rect(s, 4.05, 2.99, 1.45, 1.55, fill=AMBER, fill_alpha=0.45, line=AMBER, lw=1.0)
    for yy in (3.22, 3.64, 4.06):
        rect(s, 4.30, yy, 0.95, 0.18, fill=CYAN)
    text(s, 3.50, 3.70, 0.50, 0.24, "sheets", size=10.5, color=CYAN, align=PP_ALIGN.RIGHT)
    text(s, 5.56, 3.66, 0.50, 0.24, "gate", size=10.5, color=AMBER)
    text(s, 3.575, 5.66, 2.4, 0.26, "gate on all 4 sides", size=11.5, color=MUTED,
         align=PP_ALIGN.CENTER)
    text(s, 3.575, 5.92, 2.4, 0.24, "2 nm class (from 2025)", size=10, color=MUTED,
         align=PP_ALIGN.CENTER)
    facts = [
        ("Gate-all-around", "The gate surrounds the channel on all four sides: tighter "
                            "control, less leakage. In volume production since 2025."),
        ("Backside power", "Power moves under the silicon, leaving the top for signals. "
                           "Intel's PowerVia ships on 18A; TSMC's Super Power Rail arrives with A16."),
        ("'2 nm' is a name, not a size", "The real gate is about 16 nm long on a 45 nm pitch. "
                                         "N2 gives ~15% more speed or ~30% less power than 3 nm."),
    ]
    for i, (title, body) in enumerate(facts):
        card(s, 6.50, 2.05 + i * 1.45, 6.03, 1.30, title, body, accent=CYAN, title_size=15,
             body_size=12.5, pad=0.24)
    footer(s, SRC_NODES + "; imec 2 nm nanosheet paper (IEDM 2024); TSMC N2 paper (IEDM 2024).", 17)
    notes(s, "For a decade the transistor was a FinFET: a vertical fin with the gate wrapped "
             "around three sides. At 2 nanometres that is not enough control, so the "
             "industry moved to gate-all-around: horizontal sheets with the gate on all four "
             "sides. Intel also moved power wiring to the back of the wafer. And note the "
             "naming: 2 nm is a label. The actual gate is about 16 nanometres long.")
    return s


# ---------------------------------------------------------------- slide 19
def slide_market(prs):
    s = blank(prs)
    header(s, "04 · The CPU today & tomorrow", "Who makes the CPUs: x86 leads, Arm is rising",
           "Unit share of x86 CPUs shipped, Q3 2026.")
    rows = [("All x86", 69.9, 30.1), ("Desktop", 70.1, 29.9), ("Server", 64.5, 35.5),
            ("Laptop", 70.8, 29.2)]
    bx, bw = 2.65, 4.55
    for i, (name, intel, amd) in enumerate(rows):
        y = 2.36 + i * 0.80
        text(s, M, y + 0.09, 1.75, 0.3, name, size=14, color=TEXT, bold=True)
        wi = bw * intel / 100
        rect(s, bx, y, wi, 0.5, fill=CYAN)
        rect(s, bx + wi, y, bw - wi, 0.5, fill=INDIGO)
        text(s, bx, y + 0.13, wi, 0.26, f"Intel {intel}%", size=11.5, color=BG, bold=True,
             align=PP_ALIGN.CENTER)
        text(s, bx + wi, y + 0.13, bw - wi, 0.26, f"{amd}%", size=11.5, color=BG, bold=True,
             align=PP_ALIGN.CENTER)
    rect(s, M, 5.62, 0.2, 0.2, fill=CYAN, radius=0.04)
    text(s, M + 0.28, 5.59, 0.8, 0.26, "Intel", size=11, color=MUTED)
    rect(s, M + 1.2, 5.62, 0.2, 0.2, fill=INDIGO, radius=0.04)
    text(s, M + 1.48, 5.59, 0.8, 0.26, "AMD", size=11, color=MUTED)
    text(s, M, 5.98, 6.3, 0.6,
         "AMD's server share hit a record 35.5%; Intel's desktop share rebounded to 70.1%.",
         size=12, color=MUTED, line_spacing=1.25)
    stat_tile(s, 7.70, 2.36, 2.33, 1.56, "15.3%", "Arm share of PC client CPUs", accent=AMBER,
              value_size=30, label_size=11.5, sub="Q2 2026 · record high")
    stat_tile(s, 10.20, 2.36, 2.33, 1.56, "13.6%", "Arm share of server CPUs", accent=AMBER,
              value_size=30, label_size=11.5, sub="Q2 2026 · record high")
    text(s, 7.70, 4.28, 4.83, 0.24, "WHO BUILDS WHAT", size=10.5, color=CYAN, bold=True, spc=1.6)
    players = [
        ("Intel", "Core Ultra, Xeon (x86)"),
        ("AMD", "Ryzen, EPYC (x86)"),
        ("Apple", "M-series (Arm)"),
        ("Qualcomm", "Snapdragon X2 (Arm)"),
        ("Nvidia · AWS", "Vera · Graviton (Arm)"),
    ]
    for i, (who, what) in enumerate(players):
        tb, tf = textbox(s, 7.70, 4.62 + i * 0.34, 4.83, 0.3)
        rich_para(tf, [(who, 12.5, TEXT, True), ("  —  " + what, 12.5, MUTED, False)], first=True)
    footer(s, SRC_MERCURY + ". Arm shares are Mercury Research estimates for Q2 2026.", 19)
    notes(s, "x86 is still the default: Intel ships about 70 percent of x86 CPUs, AMD about "
             "30. The interesting number is servers, where AMD reached a record 35.5 percent. "
             "The second story is Arm: about 15 percent of PC processors and 14 percent of "
             "server processors, both record highs, from Apple, Qualcomm, Nvidia and the "
             "cloud providers designing their own chips.")
    return s


# ---------------------------------------------------------------- slide 20
def slide_cpu_gpu_npu(prs):
    s = blank(prs)
    header(s, "04 · The CPU today & tomorrow", "CPU, GPU, NPU: three kinds of processor",
           "They share the same chip — each does the job it is shaped for.")
    units = [
        ("CPU", "General purpose", CYAN,
         [("Cores", "4–24 on a laptop; 128+ in a server"),
          ("Built for", "Low latency: one thing at a time, fast"),
          ("Power", "15–80 W for a laptop chip"),
          ("Best at", "OS, apps, databases, game logic")]),
        ("GPU", "Parallel throughput", INDIGO,
         [("Cores", "Thousands — the RTX 5090 has 21,760"),
          ("Built for", "Throughput: same maths, huge arrays"),
          ("Power", "Up to 575 W (RTX 5090)"),
          ("Best at", "Graphics, AI training, simulation")]),
        ("NPU", "AI efficiency", AMBER,
         [("Cores", "Fixed matrix engines"),
          ("Built for", "Efficiency: AI maths per watt"),
          ("Power", "A few watts (40–80 TOPS)"),
          ("Best at", "Always-on AI: blur, captions, voice")]),
    ]
    for i, (name, tag, col, rows) in enumerate(units):
        x = M + i * 4.0
        rect(s, x, 2.05, 3.73, 3.72, fill=PANEL, line=LINE, lw=0.75, radius=0.14)
        band = rect(s, x, 2.05, 3.73, 0.74, fill=col, radius=0.14)
        rect(s, x, 2.55, 3.73, 0.24, fill=col)
        tb, tf = textbox(s, x + 0.26, 2.20, 3.2, 0.5)
        rich_para(tf, [(name, 19, BG, True), ("   " + tag, 11, BG, False)], first=True)
        yy = 2.98
        for label, value in rows:
            text(s, x + 0.26, yy, 3.2, 0.2, label.upper(), size=9, color=col, bold=True, spc=1.2)
            text(s, x + 0.26, yy + 0.21, 3.2, 0.44, value, size=12.5, color=TEXT,
                 line_spacing=1.15)
            yy += 0.70
    callout(s, M, 5.96, CW, 0.78,
            " the app runs on the CPU, video encoding on the GPU, and background blur on the NPU.",
            bold_lead="One video call uses all three:")
    footer(s, "Intel, Nvidia and Qualcomm specifications; Microsoft Copilot+ PC requirement of 40+ TOPS NPU.", 20)
    notes(s, "The CPU is built for latency: a few powerful cores that handle unpredictable, "
             "branch-heavy code. The GPU is built for throughput: thousands of small cores "
             "doing the same maths on huge arrays. The NPU is built for efficiency: fixed "
             "matrix engines that run AI features on a few watts. They are not competitors; "
             "a single video call uses all three at once.")
    return s


# ---------------------------------------------------------------- slide 21
def slide_future(prs):
    s = blank(prs)
    header(s, "04 · The CPU today & tomorrow", "What comes next: stacking, light and new physics",
           "The transistor is approaching its limits, so the package is becoming the new frontier.")
    cards = [
        ("Chiplets", "Smaller dies linked in one package: better yield, mixed process nodes. "
                     "Mainstream since AMD's Ryzen 3000 (2019); UCIe is the open standard."),
        ("3D stacking", "Hybrid bonding joins dies face-to-face with copper pads a few "
                        "micrometres apart: AMD 3D V-Cache, Intel Foveros Direct, TSMC SoIC."),
        ("Photonics", "Light replaces copper between chips. Co-packaged optics — Nvidia "
                      "Quantum-X, built on TSMC COUPE — cut power about 3.5× versus pluggable optics."),
        ("Beyond silicon", "2D materials, CFETs, neuromorphic and quantum processors: "
                           "specialised co-processors for now, not a replacement for the CPU."),
    ]
    for i, (title, body) in enumerate(cards):
        card(s, M + i * 2.99, 2.05, 2.75, 3.50, title, body, accent=AMBER if i == 3 else CYAN,
             num=i + 1, title_size=16.5, body_size=12.5, pad=0.22)
    callout(s, M, 5.84, CW, 0.82,
            " deciding what runs on the cores, the GPU, the NPU and the memory — and moving "
            "the data between them.",
            bold_lead="The CPU's future is as the conductor:")
    footer(s, "AMD, Intel, TSMC and Nvidia packaging and photonics announcements, 2019-2026; imec roadmap.", 21)
    notes(s, "Four directions. Chiplets: stop building one giant die; build small ones and "
             "connect them. 3D stacking: put them on top of each other with hybrid bonding. "
             "Photonics: use light instead of copper for the links between chips. And beyond "
             "silicon: new materials, neuromorphic and quantum processors — all of which are "
             "co-processors today, not replacements.")
    return s


# ---------------------------------------------------------------- slide 22
def slide_takeaways(prs):
    s = blank(prs)
    header(s, "Wrap-up", "Five things to remember")
    points = [
        "A CPU is a loop: fetch, decode, execute, write back — billions of times a second.",
        "Its speed comes from parallelism inside the core: pipelining, prediction, out-of-order execution and cache.",
        "GHz is not performance. Clock × IPC × cores is — and clocks have been stuck near 5 GHz since 2005.",
        "Moore's Law survives through gate-all-around transistors, chiplets and 3D stacking, not shrinking alone.",
        "The CPU no longer works alone: it shares the chip with a GPU and an NPU, and orchestrates them.",
    ]
    for i, pt in enumerate(points):
        y = 1.86 + i * 0.95
        rect(s, M, y, CW, 0.80, fill=PANEL, line=LINE, lw=0.75, radius=0.12)
        chip = rect(s, M + 0.22, y + 0.17, 0.46, 0.46, fill=CYAN, radius=0.1)
        shape_text(chip, str(i + 1), 14, BG, bold=True)
        text(s, M + 0.92, y + 0.20, CW - 1.2, 0.46, pt, size=15.5, color=TEXT,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.15)
    footer(s, "Summary of the deck.", 22)
    notes(s, "Recap slowly. One: the loop. Two: parallelism inside the core. Three: the "
             "performance equation, and the clock plateau. Four: Moore's Law is now about "
             "packaging as much as transistors. Five: the CPU is a conductor. If they remember "
             "only one thing, make it number three.")
    return s


# ---------------------------------------------------------------- slide 23
def slide_close(prs):
    s = blank(prs, BG_ALT)
    text(s, M, 1.72, 7.0, 1.0, "Thank you", size=54, color=TEXT, bold=True, line_spacing=1.0)
    rect(s, M, 2.92, 1.1, 0.05, fill=CYAN)
    text(s, M, 3.20, 7.0, 0.5, "Questions?", size=22, color=CYAN, bold=True)
    text(s, M, 3.86, 6.6, 0.9,
         "Next time you read a spec sheet, look for three numbers: clock speed, "
         "instructions per clock, and core count — then ask what the chip is built for.",
         size=14, color=MUTED, line_spacing=1.35)
    rect(s, 7.55, 1.72, 4.98, 4.35, fill=PANEL, line=LINE, lw=0.75, radius=0.16)
    text(s, 7.85, 1.98, 4.4, 0.24, "SOURCES", size=10.5, color=CYAN, bold=True, spc=1.8)
    sources = [
        "Intel and the Computer History Museum — Intel 4004 history",
        "Mercury Research — Q3 2026 x86 share and Q2 2026 Arm share, via Tom's Hardware and The Register",
        "TSMC N2, Intel 18A and Samsung SF2 process documentation (2025–2026)",
        "TSMC N2 and imec nanosheet papers, IEDM 2024",
        "Nvidia — co-packaged optics technical blog (2025)",
        "TechSpot, 'Anatomy of a CPU'; Hennessy & Patterson on computer architecture",
        "Manufacturer-published transistor counts: Intel, AMD, Apple, Nvidia",
        "Dennard et al., IEEE JSSC (1974); UC San Diego dark-silicon study (2011)",
    ]
    tb, tf = textbox(s, 7.85, 2.36, 4.38, 3.5)
    for i, src in enumerate(sources):
        para(tf, "·  " + src, 10.5, MUTED, first=(i == 0), space_after=7, line_spacing=1.22)
    text(s, M, 6.45, 8.0, 0.3, "The CPU  ·  December 2026", size=11, color=MUTED)
    notes(s, "Close by handing back the practical takeaway: three numbers and one question. "
             "Then open the floor. If asked about buying advice: match the chip to the "
             "workload — cores and cache for compilation and servers, GPU for graphics and "
             "AI, NPU for always-on features, and memory bandwidth for large models.")
    return s


# ---------------------------------------------------------------- build
def build():
    report = check_palette()
    for name, ratio, need, ok in report:
        print(f"  contrast  {name:<16} {ratio:5.2f}:1  (need {need}:1)  {'OK' if ok else 'FAIL'}")
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    prs.core_properties.title = "The CPU — Inside the brain of every computer"
    prs.core_properties.subject = "How a central processing unit works, what makes it fast, and where it is going"
    prs.core_properties.author = "Vendora AI"
    prs.core_properties.keywords = "CPU, computer architecture, Moore's Law, cache, pipeline, transistor"

    slide_title(prs)
    slide_hook(prs)
    divider(prs, "01", "How a CPU works",
            "From a single instruction to billions per second: the loop, the pipeline, "
            "the cache and the core.", 3,
            note="Section one is the machinery. In the next six slides we go from one "
                 "instruction to a full core: what the parts are, the four-step loop, the "
                 "pipeline, the three tricks that keep it busy, the cache, and how many "
                 "cores share a chip. Keep the audience anchored on one idea: a CPU is a "
                 "machine that runs instructions, and everything else exists to make that "
                 "loop fast.")
    slide_anatomy(prs)
    slide_cycle(prs)
    slide_pipeline(prs)
    slide_tricks(prs)
    slide_cache(prs)
    slide_cores(prs)
    divider(prs, "02", "What makes it fast",
            "The performance equation — and the power wall that ended the era of ever-rising "
            "clock speeds.", 10,
            note="Section two answers the question people actually ask: how fast is it? "
                 "The answer is an equation — clock speed times instructions per clock "
                 "times cores — and a story about why one of those terms stopped growing "
                 "in 2005. If the audience remembers only one section, make it this one.")
    slide_equation(prs)
    slide_clock_chart(prs)
    slide_power_wall(prs)
    divider(prs, "03", "From sand to silicon",
            "Fifty-five years of milestones, Moore's Law, and the redesign of the transistor "
            "at 2 nanometres.", 14,
            note="Section three zooms out to history and physics: ten milestones, the "
                 "transistor-count curve, and what a 2 nm transistor actually looks like. "
                 "The message: the transistor count kept doubling, but the way the "
                 "industry gets there changed completely — and the gate itself had to be "
                 "redesigned when flat transistors started leaking.")
    slide_timeline(prs)
    slide_moore(prs)
    slide_transistor(prs)
    divider(prs, "04", "The CPU today & tomorrow",
            "Who ships the chips, how CPUs differ from GPUs and NPUs, and what comes after "
            "silicon.", 18,
            note="Section four brings it up to date: who sells the chips, how a CPU differs "
                 "from a GPU and an NPU, and where the technology goes next — chiplets, 3D "
                 "stacking, photonics and new materials. Close on the idea that the CPU is "
                 "becoming the conductor of a system rather than the only processor in it.")
    slide_market(prs)
    slide_cpu_gpu_npu(prs)
    slide_future(prs)
    slide_takeaways(prs)
    slide_close(prs)

    prs.save(OUT)
    print(f"\nSaved {OUT}  ({len(prs.slides.__iter__.__self__._sldIdLst)} slides)")
    return OUT


if __name__ == "__main__":
    build()
