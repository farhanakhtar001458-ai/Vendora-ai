# SIRT Bhopal — CSE (AI & ML) 1st Year · Sem-1 · Mid-Sem-2 2026 Guide

`SIRT-AIML-MidSem2-2026-Guide.pdf` — 37-page printable research report.

## Andar kya hai
| Section | Content |
|---|---|
| Kaise padho | Badge legend, honesty box (data kahan se aaya), 7-din time budget, probability formula |
| 1 | Poora paper pattern — kaunsa format kitne papers me aaya + marks distribution |
| 2 | Subject-wise deep research (BT-201…BT-205) — top-3 chance topics, unit weightage bars, RGPV unit-wise syllabus, **topic-by-topic probability table (count + session list + chance %)**, Q8 short-notes list, formula sheet, "yahan marks katte hain" |
| 3 | Aakhri 6 papers ke actual questions (verbatim, 2022-2026 + 2012-2019) |
| 4 | Is baar ka predicted Mid-Sem-2 paper — 8 questions × 5 subjects, (a)/(b) choice ke saath |
| 5 | Unit-wise master matrix — har subject ke har unit ka sabse strong topic |
| 6 | 7-din revision plan + last-24-hour sheet |

## Subjects (RGPV Sem-1, CSE-AIML = SET-B)
BT-201 Engineering Physics · BT-202 Mathematics-II · BT-203 Basic Mechanical Engineering · BT-204 Basic Civil Engineering & Mechanics · BT-205 Basic Computer Engineering

## Data sources
- RGPV question papers 2009–2019 (text-verified) — 18 papers
- RGPV papers 2022–2026 reconstructed English text (public web renders) — 15 papers
- Per-question session-tagged question-bank compilations + earlier analysis (J2011→D2022) — 105 papers
- Syllabus: RGPV AICTE flexible curricula (BT-201…BT-205)

**SIRT ka internal mid-sem paper public nahi hota**, isliye analysis RGPV ke asli papers par based hai (SIRT RGPV-affiliated hai, same subject codes).

## Build
```bash
python3 -m pip install --break-system-packages reportlab pymupdf   # ek baar
python3 build.py        # PDF banata hai (toc_pages.json se page numbers)
```

- `data_topics.py` — topics + evidence sessions (edit karke apna data add kar sakte ho)
- `prob.py` — probability engine (frequency 70% + recency 30% + streak 2%, cap 94%)
- `data_extras.py` — predicted paper, MUST_DO, formula sheet, traps, takeaway
- `components.py` — styles, badges, charts, tables
- `build.py` — 37-page layout

> Unofficial study material. Probability = statistical estimate, guarantee nahi.
