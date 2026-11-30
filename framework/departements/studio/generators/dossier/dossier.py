#!/usr/bin/env python3
"""dossier - dossier projet en slides 16:9 depuis UNE source, avec aller-retour PowerPoint -> HTML.

Tout vit dans le dossier de la mission, profiles/<mission>/dossier/ :
    dossier.json        la source (unique)
    dossier.pptx        le PowerPoint, éditable à la main
    index.html          la version HTML (même contenu, même charte)
    architecture.html   le schéma d'architecture au gabarit dossier (si une slide `archi` existe)
    .state.json         empreintes du dernier build / de la dernière synchro
    .backup/            copies horodatées avant toute réécriture

Usage :
  dossier.py <mission>                       liste des slides, sources, état PPTX (lecture seule)
  dossier.py <mission> --build [--force]     dossier.json -> dossier.pptx + index.html (+ architecture.html)
  dossier.py <mission> --sync [--dry-run]    dossier.pptx retouché -> dossier.json -> index.html
  dossier.py <mission> --html                régénère seulement index.html
  dossier.py <mission> --pptx out.pptx [--only id1,3]   export ponctuel, sans toucher au dossier

Garde-fou : si dossier.pptx a été modifié à la main depuis le dernier build ou la dernière synchro,
--build refuse (on perdrait les retouches) : lancer --sync d'abord, ou --force (copie de sauvegarde faite).
Écrit UNIQUEMENT dans le dossier de la mission. Dépôt dans un espace partagé : déroulé Office, après accord.
"""
import datetime as dt
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "framework" / "lib"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


prof = _load("pmf_profile", ROOT / "framework" / "lib" / "profile.py")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None


class Dossier:
    def __init__(self, mission):
        self.mdir = Path(prof.mission_dir(mission))
        self.dir = self.mdir / "dossier"
        self.json = self.dir / "dossier.json"
        legacy = self.mdir / "dossier.json"
        if not self.json.exists() and legacy.exists():  # first run: move the source into the folder
            self.dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy), str(self.json))
            print(f"source déplacée : {legacy} -> {self.json}")
        self.pptx, self.html, self.state = self.dir / "dossier.pptx", self.dir / "index.html", self.dir / ".state.json"

    def deck(self):
        deck = json.loads(self.json.read_text(encoding="utf-8"))
        for sl in deck.get("slides", []):  # Gantt slides drawn from planning.json (kept in sync with the Excel)
            if sl.get("kind") == "gantt" and sl.get("from_planning"):
                sl["gantt"] = planning_gantt(sl["from_planning"], self.mdir)
            if sl.get("from_gate"):  # gate slides drawn from gate.yml (GTF gates of the mission)
                sl.update(gate_slide(sl["from_gate"], self.mdir, deck.get("lang", "fr")))
            if sl.get("table", {}).get("group"):  # category shown once per group on slides (Excel keeps it on every row)
                group_rows(sl["table"])
        return deck

    def save_deck(self, deck):
        self.backup(self.json)
        self.json.write_text(json.dumps(deck, ensure_ascii=False, indent=1), encoding="utf-8")

    def backup(self, p):
        if Path(p).exists():
            b = self.dir / ".backup"; b.mkdir(exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            shutil.copy2(p, b / f"{stamp}-{Path(p).name}")

    def read_state(self):
        return json.loads(self.state.read_text()) if self.state.exists() else {}

    def write_state(self):
        self.state.write_text(json.dumps({"pptx": sha(self.pptx), "json": sha(self.json),
                                          "at": dt.datetime.now().isoformat(timespec="seconds")}, indent=1))

    def pptx_edited(self):
        st = self.read_state()
        return self.pptx.exists() and st.get("pptx") and sha(self.pptx) != st["pptx"]

    def ensure_ids(self, deck):
        import pptx_render as R
        changed = False
        for sid, sl in zip(R.slide_ids(deck), deck["slides"]):
            if not sl.get("id"):
                sl["id"] = sid; changed = True
        return changed


def render_html(deck, D):
    import html_render as H
    out = H.render_html(deck, D.mdir, D.dir)
    archi = next((sl for sl in deck["slides"] if sl.get("kind") == "archi"), None)
    if archi:
        sys.path.insert(0, str(ROOT / "framework" / "departements" / "studio" / "generators" / "archi"))
        import dossier_skin as K
        model = json.loads((D.mdir / archi["model"]).read_text(encoding="utf-8"))
        lg = (deck.get("logos") or {}).get("light")
        page = K.page(model, K.data_uri(D.mdir / lg) if lg else None, project=deck.get("project", ""),
                      src_label=archi["model"], src_href="#", foot_right="Project file" if str(deck.get("lang", "fr")).startswith("en") else "Dossier projet")
        (D.dir / (archi.get("link") or "architecture.html")).write_text(page, encoding="utf-8")
    return out


def cmd_list(D):
    deck = D.deck()
    import pptx_render as R
    print(f"Dossier projet · {deck.get('project')} · {len(deck['slides'])} slides + sommaire (source : {D.json})")
    for n, (sid, sl) in enumerate(zip(R.slide_ids(deck), deck["slides"]), 1):
        print(f"  {n:02d}  {sl['kind']:<12} {sid:<42} {sl.get('title', '').replace(chr(10), ' ')}")
    st = D.read_state()
    if D.pptx.exists():
        print(f"\nPPTX : {D.pptx}" + ("  ->  MODIFIÉ À LA MAIN depuis le dernier build : lancer --sync" if D.pptx_edited() else "  (à jour)"))
    else:
        print("\nPPTX : pas encore généré (--build)")
    if st.get("at"):
        print(f"Dernier build / synchro : {st['at']}")
    return 0


def cmd_build(D, force=False):
    import pptx_render as R
    deck = D.deck()
    if D.ensure_ids(deck):
        D.save_deck(deck)
    if D.pptx_edited() and not force:
        print(f"REFUS : {D.pptx.name} a été modifié à la main depuis le dernier build. Lancer --sync pour reprendre "
              f"les retouches dans dossier.json, ou --build --force pour l'écraser (une copie sera gardée dans .backup/).")
        return 1
    D.dir.mkdir(parents=True, exist_ok=True)
    D.backup(D.pptx)
    warns = R.render(deck, D.mdir, D.pptx)
    print(f"ok : {D.pptx} ({len(deck['slides']) + 1} slides)")
    for w in warns:
        print("  attention :", w)
    h = render_html(deck, D)
    if h:
        print(f"ok : {h}")
    D.write_state()
    return 0


def cmd_sync(D, dry=False):
    import pptx_sync as Y
    if not D.pptx.exists():
        print("rien à synchroniser : pas de dossier.pptx (--build d'abord)")
        return 1
    deck = D.deck()
    new, report = Y.sync(deck, D.pptx)
    if new == deck:
        print("aucune modification détectée dans le PowerPoint")
    else:
        print("modifications reprises du PowerPoint :")
        for r in report or ["contenu de slides mis à jour"]:
            print("  -", r)
    if dry:
        print("(--dry-run : rien n'est écrit)")
        return 0
    if new != deck:
        D.save_deck(new)
        print(f"ok : {D.json} mis à jour (ancienne version dans .backup/)")
    h = render_html(new, D)
    if h:
        print(f"ok : {h} régénéré")
    D.write_state()
    return 0


# ── Gantt from planning.json ─────────────────────────────────────────────────────────────────────
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]


def _bar_colour(label):
    l = label.lower()
    if "(spec" in l:
        return "taupe"
    if "(build" in l or "clean-up" in l or "atomic" in l:
        return "bordeaux"
    if any(k in l for k in ("analytics", "seo", "webperf")):
        return "or"
    if "uat" in l or "training" in l:
        return "7C5A57"
    if "onboard" in l or "component" in l:
        return "noir"
    return "ardoise"


def planning_gantt(spec, mdir):
    """Detailed Gantt for one or more lanes of planning.json: one line per planning row.

    spec: {"lanes": [lane names], "file": "planning.json", "start": iso, "end": iso, "dense": bool}
    Holidays come from planning.json "holidays" (or the labelled onepager shades) and are drawn as bands."""
    data = json.loads((Path(mdir) / spec.get("file", "planning.json")).read_text(encoding="utf-8"))
    D = lambda v: dt.date.fromisoformat(str(v))  # noqa: E731
    sel = [it for ln in data.get("lanes", []) if ln["name"] in spec["lanes"] for r in ln["rows"] for it in r]
    if spec.get("window", "auto") == "auto" and not spec.get("start"):
        # the slide covers only its own period (first bar or milestone to the last one), whole weeks:
        # empty months are left out, the busy ones get the room
        pts = [D(it["start"]) for it in sel if it["type"] == "bar"] + [D(it["date"]) for it in sel if it["type"] == "milestone"]
        ends = [D(it["end"]) for it in sel if it["type"] == "bar"] + [D(it["date"]) for it in sel if it["type"] == "milestone"]
        lo, hi = min(pts), max(ends)
        gls = [D(it["date"]) for ln in data.get("lanes", []) if ln.get("role") == "golive" for r in ln["rows"] for it in r]
        hi = max([hi] + [g for g in gls if hi < g <= hi + dt.timedelta(days=14)])  # a go-live just after: keep it
        start = lo - dt.timedelta(days=lo.weekday())                 # Monday of the first week
        end = hi + dt.timedelta(days=6 - hi.weekday())               # Sunday of the last week
    else:
        start = D(spec.get("start") or data["start"])
        end = D(spec.get("end") or (data.get("onepager") or {}).get("window_end")
                or (start + dt.timedelta(weeks=int(data.get("weeks", 20)))).isoformat())
    days = (end - start).days + 1
    off = lambda v: (D(v) - start).days  # noqa: E731
    months, m = [], dt.date(start.year, start.month, 1)
    while m <= end:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        if (min(nxt, end) - max(m, start)).days >= 7:   # no label for a month shown for less than a week
            months.append([max(0, (m - start).days), MONTHS_EN[m.month - 1]])
        m = nxt
    first_monday = (7 - start.weekday()) % 7
    weeks = [[k, (start + dt.timedelta(days=k)).strftime("%d/%m")] for k in range(first_monday, days, 7)]
    lanes = []
    for lane in data.get("lanes", []):
        if lane["name"] not in spec["lanes"]:
            continue
        for row in lane.get("rows", []):
            first = row[0]
            name = first.get("row") or first.get("label", "")
            name = re.sub(r"\s*\([^)]*\)|\s+in XX$", "", name).strip()  # short line names: details stay in the Excel
            ln = {"n": name, "segs": [], "ms": []}
            for it in row:
                if it["type"] == "bar":
                    ln["segs"].append({"a": off(it["start"]), "b": off(it["end"]) + 1,
                                       "c": _bar_colour(it.get("label", "")), "t": it.get("label", "")})
                elif it["type"] == "milestone":
                    ln["ms"].append(off(it["date"]))
                elif it["type"] == "note":
                    t = it.get("label", "")
                    ln["note"] = {"d": max(0, off(it["date"])), "t": t.split(":", 1)[1].strip() if ":" in t else t}
            lanes.append(ln)
    hol = data.get("holidays") or [{"start": h["start"], "end": h["end"], "label": h["label"]}
                                   for h in (data.get("onepager") or {}).get("shades", []) if h.get("label")]
    shades = [{"a": off(h["start"]), "b": off(h["end"]) + 1, "label": h.get("label", "")} for h in hol]
    gl = [it for ln in data.get("lanes", []) if ln.get("role") == "golive" for r in ln["rows"] for it in r]
    milestones = [{"d": off(it["date"]), "label": re.sub(r" go-live.*", "", it.get("label", "")), "c": "bordeaux"}
                  for it in gl if 0 <= off(it["date"]) < days]
    today = dt.date.today()
    g = {"days": days, "months": months, "weeks": weeks, "day_ticks": True, "lanes": lanes, "shades": shades, "milestones": milestones,
         "today": {"d": (today - start).days, "label": "Today · " + today.strftime("%d/%m")}}
    if spec.get("dense") or len(lanes) > 7:
        g["dense"] = True
    return g


# ── Grouped tables ───────────────────────────────────────────────────────────────────────────────
def _cell_text(c):
    return c.get("t", "") if isinstance(c, dict) else str(c)


def group_rows(table):
    """Blank the first cell when it repeats the row above: one label per group (area, domain, lane).
    The rows must already be ordered by that column; the source Excel keeps the value on every row."""
    prev = None
    for row in table.get("rows", []):
        cur = _cell_text(row[0])
        if cur and cur == prev:
            row[0] = {"t": "", "muted": True} if isinstance(row[0], dict) else ""
        elif cur:
            prev = cur


# ── Gates from gate.yml ─────────────────────────────────────────────────────────────────────────
def _gates(mdir):
    spec = importlib.util.spec_from_file_location("pmf_yamlmin", Path(__file__).resolve().parents[4] / "lib" / "yamlmin.py")
    ym = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ym)
    return (ym.load((Path(mdir) / "gate.yml").read_text(encoding="utf-8")) or {}).get("gates") or []


def _gate_state(g, en):
    scores = [c.get("score") for c in g.get("criteria") or [] if c.get("score") not in (None, "")]
    if g.get("acte_humain"):
        return ("fait", "Passed" if en else "Franchie")
    if not scores:
        return ("", "Not assessed" if en else "Non évaluée")
    pct = round(100 * sum(float(x) for x in scores) / len(scores))
    if any(float(x) == 0 for x in scores):
        return ("bloque", f"{pct} % · blocker" if en else f"{pct} % · bloquant")
    return ("cours", f"{pct} %")


def _date(v):
    return dt.date.fromisoformat(str(v)).strftime("%d/%m") if v else ""


def _where(g):
    kore, d = g.get("kore", ""), _date(g.get("date"))
    return kore if (not d or d in kore) else " · ".join(x for x in (kore, d) if x)


def gate_slide(which, mdir, lang):
    """which = "all" -> overview table of every gate ; a gate id -> kind gate (criteria, state, owner)."""
    en = str(lang).startswith("en")
    gates = _gates(mdir)
    if which == "all":
        rows = []
        for g in gates:
            pill, st = _gate_state(g, en)
            rows.append([{"t": g["id"].replace("gate", "Gate "), "muted": True}, f"**{g.get('name', '')}**",
                         g.get("summary", ""), _where(g),
                         {"pill": pill, "t": st} if pill else {"t": st, "muted": True}])
        cols = [("Gate", .08), ("Name" if en else "Porte", .16), ("What it locks" if en else "Ce qu'elle verrouille", .34),
                ("On the planning" if en else "Sur le planning", .27), ("State" if en else "État", .15)]
        return {"kind": "table", "table": {"cols": [{"h": h, "w": w} for h, w in cols], "rows": rows}}
    g = next(x for x in gates if x["id"] == which)
    crit = g.get("criteria") or []
    done = sum(1 for c in crit if str(c.get("score", "")) in ("1", "1.0"))
    rows = []
    for c in crit:
        sc = str(c.get("score", ""))
        if sc in ("1", "1.0"):
            cell = {"pill": "fait", "t": "Done" if en else "Fait"}
        elif sc == "0.5":
            cell = {"pill": "risque", "t": "Partial" if en else "Partiel"}
        elif sc in ("0", "0.0"):
            cell = {"pill": "bloque", "t": "Missing" if en else "Manque"}
        else:
            cell = {"t": "Not assessed" if en else "Non évalué", "muted": True}
        rows.append([cell, c.get("label", ""), {"t": c.get("owner", ""), "muted": True}])
    lead = _where(g)
    return {"kind": "gate", "kpi": str(done), "of": f"/{len(crit)}", "lead": lead,
            "table": {"cols": [{"h": "State" if en else "État", "w": .2}, {"h": "Criterion" if en else "Critère", "w": .55},
                               {"h": "Owner" if en else "Porteur", "w": .25}], "nohead": True, "rows": rows}}


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__); return 2
    D = Dossier(argv[0])
    if not D.json.exists():
        print(f"pas de source : {D.json}"); return 1
    if "--build" in argv:
        return cmd_build(D, "--force" in argv)
    if "--sync" in argv:
        return cmd_sync(D, "--dry-run" in argv)
    if "--html" in argv:
        h = render_html(D.deck(), D); print(f"ok : {h}"); return 0
    if "--pptx" in argv:
        import pptx_render as R
        out = Path(argv[argv.index("--pptx") + 1])
        only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
        warns = R.render(D.deck(), D.mdir, out, only)
        print(f"ok : {out}")
        for w in warns:
            print("  attention :", w)
        return 0
    return cmd_list(D)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
