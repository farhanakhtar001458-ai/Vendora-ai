# -*- coding: utf-8 -*-
"""Probability engine: frequency + recency + recent-streak -> chance %, calibrated."""
import re
from data_topics import SUBJECTS

# per-subject latest 3 sessions (chronological) used for recency weighting
LATEST3 = {
    "BT-201": ["Jun2022", "Dec2025", "Jun2026"],
    "BT-202": ["Jun2025", "Dec2025", "Jun2026"],
    "BT-203": ["Jun2024", "Dec2025", "Jun2026"],
    "BT-204": ["Nov2022", "Jun2025", "Jun2026"],
    "BT-205": ["Jun2024", "Dec2025", "Jun2026"],
}
PAPERS_ASKED = 6  # "6 previous year papers" mentioned by student

LEVELS = [
    (0.85, "SURE", "SURESHOT", "#B42318"),
    (0.70, "HIGH", "HIGH", "#C2410C"),
    (0.55, "MED", "MEDIUM", "#A16207"),
    (0.00, "LOW", "LOW", "#475467"),
]


def parse(ev):
    out = []
    for tok in ev.split():
        m = re.match(r"([A-Za-z]{3})(\d{4})([a-z]?)", tok)
        if m:
            out.append((f"{m.group(1).title()}{m.group(2)}", m.group(3)))
        elif tok == "olderx":
            out.append(("older", "x"))
    return out


def recency(sessions, latest):
    pr = [s in sessions for s in latest]
    if all(pr):
        return 1.0
    if len(latest) >= 2 and pr[-1] and pr[-2]:
        return 0.80
    if pr[-1] or (len(latest) >= 2 and pr[-2]):
        return 0.50
    if any(pr):
        return 0.25
    return 0.0


def cap_for(N):
    if N >= 10:
        return 0.94
    if N >= 7:
        return 0.90
    return 0.86


def build():
    data = []
    for sub in SUBJECTS:
        N, code = sub["N"], sub["code"]
        latest = LATEST3[code]
        evs = []
        for (unit, topic, ev, kind, note) in sub["topics"]:
            sessions = sorted({p[0] for p in parse(ev) if p[0] != "older"})
            e = dict(unit=unit, topic=topic, ev=ev, kind=kind, note=note, sessions=sessions, k=len(sessions))
            evs.append(e)
        for e in evs:
            freq = e["k"] / N
            rec = recency(e["sessions"], latest)
            streak = 0.02 if all(s in e["sessions"] for s in latest[-2:]) else 0.0
            raw = 0.70 * freq + 0.30 * rec + streak
            p = min(raw, cap_for(N))
            e["freq"], e["rec"], e["p"] = freq, rec, p
            e["level"] = next(name for thr, name, _, _ in LEVELS if p >= thr)
            e["level_full"] = next(full for thr, _, full, _ in LEVELS if p >= thr)
            e["color"] = next(c for thr, _, _, c in LEVELS if p >= thr)
        units = {}
        for e in evs:
            for u in e["unit"].split(","):
                units.setdefault(u.strip(), []).append(e)
        unit_stats = []
        for u in ["U1", "U2", "U3", "U4", "U5"]:
            lst = sorted(units.get(u, []), key=lambda x: -x["p"])
            if not lst:
                continue
            prof = lst[:4]
            unit_stats.append(dict(unit=u, topics=len(lst),
                                   strength=sum(x["p"] for x in prof) / len(prof),
                                   top=prof))
        # "unit strength" = us unit ke top-4 topics ka average chance (koi fake normalisation nahi)
        for u in unit_stats:
            u["share"] = u["strength"]
        data.append(dict(sub=sub, topics=evs, units=unit_stats))
    return data


if __name__ == "__main__":
    for d in build():
        s = d["sub"]
        print("=" * 78)
        print(f"{s['code']} {s['name']}  | N={s['N']} | latest={LATEST3[s['code']]} | topics={len(d['topics'])}")
        for u in d["units"]:
            print(f"  {u['unit']}: strength {u['strength']*100:3.0f}%  top: " +
                  " | ".join(f"{t['p']*100:.0f}% {t['topic'][:36]}" for t in u["top"][:2]))
        print("  TOP 6 overall:")
        for e in sorted(d["topics"], key=lambda x: -x["p"])[:6]:
            print(f"    {e['p']*100:4.0f}% {e['level_full']:9s} {e['k']}/{s['N']} {e['unit']:4s} {e['topic'][:58]}")
