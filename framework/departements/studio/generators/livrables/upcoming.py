#!/usr/bin/env python3
"""Upcoming deliverables - the short list read at each weekly instead of the whole deliverables.yml.

Three groups, computed from deliverables.yml and today's date:
  - late      : a dd/mm due date already past, not finished;
  - due soon  : a dd/mm due date within the horizon (14 days by default);
  - to date   : no real due date although it should have one (see should_date()).
Everything else is counted only (« N other deliverables later, next due date dd/mm »).

    python3 upcoming.py <mission> [--horizon 14] [--today 2026-12-04] [--lang fr|en] [--json]

Used by cr_partenaire.py (key « deliverables » of a CR JSON), deliverables_xlsx.py (« Upcoming » sheet, missing
dates highlighted) and dossier.py (from_deliverables: {"only": "upcoming" | "to_date"}). Read only.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
import yamlmin  # noqa: E402

FINISHED = ("done", "validated", "components_available", "cancelled")
ACTIVE = ("in_progress", "blocked", "at_risk", "in_correction", "design_done", "presented", "partially_validated")
UNKNOWN = ("to confirm", "to define", "à confirmer", "à définir", "")
STATUS = {"done": ("Done", "Fait"), "in_progress": ("In progress", "En cours"), "to_do": ("To do", "À faire"),
          "at_risk": ("At risk", "À risque"), "blocked": ("Blocked", "Bloqué"), "to_present": ("To present", "À présenter"),
          "presented": ("Presented", "Présenté"), "in_correction": ("In correction", "En correction"), "design_done": ("Design done", "Design fait"),
          "partially_validated": ("Partially validated", "Validé partiellement"), "validated": ("Validated", "Validé"),
          "components_available": ("Components available", "Composants disponibles"), "cancelled": ("Cancelled", "Annulé")}
VAGUE_FR = {"Mid-Dec": "mi-décembre", "This week": "cette semaine", "Before QA": "avant la QA"}


def parse_due(v, today):
    """dd/mm -> the date of that day closest to today (the list spans less than a year), else None."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
    if not m:
        return None
    d_, m_ = int(m.group(1)), int(m.group(2))
    cands = []
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            cands.append(dt.date(y, m_, d_))
        except ValueError:
            pass
    return min(cands, key=lambda x: abs((x - today).days)) if cands else None


def tr(it, k, lg):
    return str((it.get(f"{k}_fr") if lg == "fr" else None) or it.get(k, "") or "").replace("\\n", " ")


def label(it, lg):
    """Deliverable name with its sub-area (a House, a phase) so that « Lot 1 mockups » stays unambiguous."""
    name, sub = tr(it, "name", lg), tr(it, "sub", lg)
    if sub and sub not in ("All Houses", "Toutes maisons") and sub.lower() not in name.lower():
        return f"{name} ({sub})"
    return name


def should_date(it, items, today, lg):
    """(reason, anchor date or None) when an undated deliverable should have a due date, or None when « later » is
    acceptable: it is under way or blocked, its date is vague, or another step of the same deliverable (same area,
    sub-area and sub-sub-area) is already dated. The anchor date tells whether it matters for the coming weeks."""
    due = str(it.get("due", "") or "").strip()
    fr = lg == "fr"
    if due.lower() not in UNKNOWN:
        return (f"échéance floue ({VAGUE_FR.get(due, due)})" if fr else f"vague due date ({due})"), today
    st = it.get("status")
    if st == "blocked":
        return ("bloqué, sans date de déblocage" if fr else "blocked, no unblocking date"), today
    if st in ACTIVE:
        return ("en cours, sans échéance" if fr else "in progress, no due date"), today
    key = (it.get("area"), it.get("sub"), it.get("sub2"))
    sib = [x for x in items if x is not it and (x.get("area"), x.get("sub"), x.get("sub2")) == key
           and parse_due(x.get("due"), today)]
    sib = [x for x in sib if x.get("status") not in FINISHED] or sib  # an unfinished step is the better anchor
    if sib:
        x = min(sib, key=lambda y: parse_due(y.get("due"), today))
        d = parse_due(x.get("due"), today)
        return (f"« {tr(x, 'name', lg)} » est prévu le {d:%d/%m}" if fr else
                f"« {tr(x, 'name', lg)} » is due {d:%d/%m}"), d
    return None


def classify(items, today=None, horizon=14, lg="en"):
    today = today or dt.date.today()
    end = today + dt.timedelta(days=horizon)
    late, soon, to_date, later = [], [], [], []
    for it in items:
        if it.get("status") in FINISHED:
            continue
        d = parse_due(it.get("due"), today)
        if d and d < today:
            late.append((d, it))
        elif d and d <= end:
            soon.append((d, it))
        elif d:
            later.append((d, it))
        else:
            why = should_date(it, items, today, lg)
            if why:
                to_date.append((why[0], it, why[1] <= end))
            else:
                later.append((None, it))
    late.sort(key=lambda p: p[0])
    soon.sort(key=lambda p: p[0])
    nxt = min((d for d, _ in later if d), default=None)
    return {"today": today, "end": end, "late": late, "soon": soon, "to_date": to_date, "later": later, "next": nxt}


def load(mdir):
    import action_status as AS  # lines with their own steps: status code for the classification, label kept
    return AS.normalize(yamlmin.load((Path(mdir) / "deliverables.yml").read_text(encoding="utf-8")).get("items", []))


def cr_text(c, lg="fr"):
    """CR style: one line per deliverable, title in bold, owner, due date in bold, status."""
    fr = lg == "fr"

    def st(it):
        en, f = STATUS.get(it.get("status"), (it.get("status", ""), it.get("status", "")))
        return f.lower() if fr else en.lower()

    def owner(it):
        o = str(it.get("owner", "") or "")
        return ("porteur à confirmer" if fr else "owner to confirm") if o.lower() in UNKNOWN else o

    out = []
    if c["late"]:
        out.append("En retard :" if fr else "Late:")
        out += [f"- **{label(it, lg)}**, {owner(it)}, **{d:%d/%m}**, {st(it)}" for d, it in c["late"]]
    if c["soon"]:
        out.append((f"D'ici le {c['end']:%d/%m} :") if fr else f"Due by {c['end']:%d/%m}:")
        out += [f"- **{label(it, lg)}**, {owner(it)}, **{d:%d/%m}**, {st(it)}" for d, it in c["soon"]]
    near = [(why, it) for why, it, n in c["to_date"] if n]
    if near:
        out.append("Sans échéance, à dater en priorité :" if fr else "No due date, to be dated first:")
        groups = {}  # the same deliverable for several Houses or phases, same owner: one line
        for why, it in near:
            groups.setdefault((tr(it, "name", lg), owner(it)), []).append((why, it))
        for (name, own), rows in groups.items():
            subs = [tr(it, "sub", lg) for _, it in rows]
            subs = [x for x in subs if x and x not in ("All Houses", "Toutes maisons") and x.lower() not in name.lower()]
            lab = f"{name} ({', '.join(dict.fromkeys(subs))})" if subs else name
            out.append(f"- **{lab}**, {own} : {rows[0][0]}" if fr else f"- **{lab}**, {own}: {rows[0][0]}")
    far = len(c["to_date"]) - len(near)
    if far:
        out.append(f"{far} autres livrables sans échéance devront être datés plus tard ; ils sont surlignés dans l'Excel."
                   if fr else f"{far} other deliverables with no due date will need one later; they are highlighted in the workbook.")
    n = len(c["later"])
    if n:
        nx = f", prochaine échéance le {c['next']:%d/%m}" if fr and c["next"] else \
             (f", next due date {c['next']:%d/%m}" if c["next"] else "")
        out.append(f"{n} autres livrables sont prévus plus tard{nx} ; la liste complète est dans l'Excel des livrables."
                   if fr else f"{n} other deliverables come later{nx}; the full list is in the deliverables workbook.")
    return "\n".join(out)


def title(c, lg="fr"):
    return f"Livrables attendus d'ici le {c['end']:%d/%m}" if lg == "fr" else f"Deliverables due by {c['end']:%d/%m}"


def main():
    sys.path.insert(0, str(ROOT / "framework" / "lib"))
    import profile as prof
    ap = argparse.ArgumentParser()
    ap.add_argument("mission")
    ap.add_argument("--horizon", type=int, default=14)
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--lang", choices=["fr", "en"], default="fr")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else None
    c = classify(load(prof.mission_dir(a.mission)), today, a.horizon, a.lang)
    if a.json:
        f = lambda rows: [{"id": it["id"], "label": label(it, a.lang), "owner": it.get("owner"), "due": it.get("due"),  # noqa: E731
                           "status": it.get("status"), "note": str(r[0]) if not isinstance(r[0], dt.date) else f"{r[0]:%d/%m}",
                           **({"near": r[2]} if len(r) > 2 else {})}
                          for r in rows for it in [r[1]]]
        print(json.dumps({"end": f"{c['end']:%d/%m}", "late": f(c["late"]), "soon": f(c["soon"]),
                          "to_date": f(c["to_date"]), "later": len(c["later"])}, ensure_ascii=False, indent=1))
    else:
        print(f"**{title(c, a.lang)}**\n{cr_text(c, a.lang)}")


if __name__ == "__main__":
    main()
