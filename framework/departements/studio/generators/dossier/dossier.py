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
  dossier.py <mission> --html --deck dossier.fr.json [--html-out dir]   version dans une autre langue (défaut : dossier/fr/)
  dossier.py <mission> --pptx out.pptx [--only id1,3]   export ponctuel, sans toucher au dossier
  dossier.py <mission> --pptx out.pptx --deck synchro.json   support de réunion : slides du dossier + slides propres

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
        if deck.get("base"):  # a focused view: {"base": "dossier.json", "only": [slide ids], "slides": [own slides], ...overrides}
            base = json.loads((self.json.parent / deck["base"]).read_text(encoding="utf-8"))
            while base.get("base"):  # a meeting deck built on another meeting deck: settings and slides of the whole chain
                up = json.loads((self.json.parent / base["base"]).read_text(encoding="utf-8"))
                own = base.get("slides", [])
                base = {**{k: v for k, v in up.items() if k != "slides"},
                        **{k: v for k, v in base.items() if k not in ("base", "only", "slides")},
                        "slides": up.get("slides", []) + own, **({"base": up["base"]} if up.get("base") else {})}
            by_id = {sl.get("id"): sl for sl in base.get("slides", [])}
            by_id.update({sl.get("id"): sl for sl in deck.get("slides", [])})  # meeting decks: own slides, placed by « only »
            missing = [i for i in deck.get("only", []) if i not in by_id]
            if missing:
                raise ValueError(f"{self.json.name} : slides absentes de {deck['base']} : {', '.join(missing)}")
            view = {k: v for k, v in base.items() if k != "slides"}
            view.update({k: v for k, v in deck.items() if k not in ("base", "only", "slides")})
            view["slides"] = [by_id[i] for i in deck.get("only", [])]
            deck = view
        for sl in deck.get("slides", []):  # Gantt slides drawn from planning.json (kept in sync with the Excel)
            if sl.get("kind") == "gantt" and sl.get("from_planning"):
                sl["gantt"] = planning_gantt(sl["from_planning"], self.mdir)
            if sl.get("from_plan1"):  # one-slide planning, dates from planning.json
                sl["plan1"] = plan1_data(sl["from_plan1"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_gate"):  # gate slides drawn from gate.yml (GTF gates of the mission)
                sl.update(gate_slide(sl["from_gate"], self.mdir, deck.get("lang", "fr"),
                                     owner=sl.get("gate_owner", True), dates=sl.get("gate_dates", True),
                                     state=sl.get("gate_state", True)))
            if sl.get("from_datasets"):  # test data sets from office-templates.json (same source as Datasets_<tag>.xlsx)
                sl["table"] = datasets_table(sl["from_datasets"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_contacts"):  # contacts from office-templates.json (same source as Contacts_<tag>.xlsx)
                sl["table"] = contacts_table(sl["from_contacts"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_risks"):  # risk register / matrix from office-templates.json (same source as Risks_<tag>.xlsx)
                if sl.get("kind") == "matrix":
                    sl.update(risk_matrix(sl["from_risks"], self.mdir, deck.get("lang", "fr")))
                else:
                    sl["table"] = risks_table(sl["from_risks"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_design_blocks"):  # design per House in 4 blocks (stakeholders)
                sl["blocks4"] = design_blocks(sl["from_design_blocks"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_design"):  # design tracker: one row per House, one column per step (mockups, components)
                sl["table"] = design_table(sl["from_design"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_deliverables"):  # project deliverables and their status from deliverables.yml
                sl["table"] = deliverables_table(sl["from_deliverables"], self.mdir, deck.get("lang", "fr"))
                if not sl["table"]["rows"]:
                    sl["_drop"] = True  # more pages declared than needed: the slide is left out
            if sl.get("from_kpi") is not None:  # timeline per House and Jira KPIs on one slide
                sl["kpi_data"] = kpi_data(sl["from_kpi"], self.mdir, deck.get("lang", "fr"))
            if sl.get("from_phases"):  # build progress per phase, from the Jira snapshots (phases.yml + state/phases_history.json)
                PH = _phases_mod()
                v, lg = sl["from_phases"].get("view", "progress"), deck.get("lang", "fr")
                if v == "progress":
                    sl.update(PH.progress_slide(self.mdir, lg, build_only=sl["from_phases"].get("build_only", False)))
                    if sl["from_phases"].get("lead") is False:  # the figures speak for themselves
                        sl.pop("lead", None)
                    if sl["from_phases"].get("timeline"):  # milestones strip under the bars, from planning.json
                        sl["timeline"] = planning_strip(sl["from_phases"]["timeline"], self.mdir, deck.get("lang", "fr"))
                    if sl["from_phases"].get("summary"):  # blocks of the Jira project summary page: status, priority, epics
                        sl["jira"] = PH.jira_summary(self.mdir, lg)
                elif v == "table":
                    sl["table"] = PH.table_slide(self.mdir, lg)
                elif v == "areas":
                    sl["table"] = PH.areas_slide(self.mdir, lg)
                elif v == "burndown":
                    sl["chart"] = PH.burndown_slide(self.mdir, lg)
            if sl.get("from_technical"):  # technical follow-up from technical.yml (same source as Technical_follow-up_<tag>.xlsx)
                sl["table"] = technical_table(sl["from_technical"], self.mdir, deck.get("lang", "fr"))
                if not sl["table"]["rows"]:
                    sl["_drop"] = True  # more pages declared than needed: the slide is left out
            if sl.get("from_rida"):  # decisions / information of the RIDA tabs (rida.yml), word for word
                if sl.get("kind") == "cards":  # same lines as the table, shown as cards
                    sl["cards"] = rida_table({**sl["from_rida"], "cards": True}, self.mdir, deck.get("lang", "fr"))["cards"]
                    if not sl["cards"]:
                        sl["_drop"] = True
                else:
                    sl["table"] = rida_table(sl["from_rida"], self.mdir, deck.get("lang", "fr"))
                    if not sl["table"]["rows"]:
                        sl["_drop"] = True
            if sl.get("from_scope"):  # scope from office-templates.json (same source as Scope_<tag>.xlsx)
                sl["table"] = scope_table(sl["from_scope"], self.mdir, deck.get("lang", "fr"))
            if sl.get("table", {}).get("group"):  # category shown once per group on slides (Excel keeps it on every row)
                group_rows(sl["table"])
        deck["slides"] = [sl for sl in deck.get("slides", []) if not sl.get("_drop")]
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


def planning_strip(spec, mdir, lang="en"):
    """Milestones strip of planning.json, as on the planning one-pager: sprint names on top, one diamond per item
    with « dd/mm Label » alternately above and below. spec: {"ids": [planning item ids], "sprints": true}.
    Offsets are fractions of the window (0..1)."""
    data = json.loads((Path(mdir) / spec.get("file", "planning.json")).read_text(encoding="utf-8"))
    D = lambda v: dt.date.fromisoformat(str(v))  # noqa: E731
    by = {it.get("id"): (it, ln) for ln in data.get("lanes", []) for r in ln.get("rows", []) for it in r}
    items = [by[i] for i in spec.get("ids", []) if i in by]
    dates = [D(it.get("date") or it.get("end")) for it, _ in items]
    sprints = [it for ln in data.get("lanes", []) if ln.get("role") == "sprints" or ln.get("name") == "Sprints"
               for r in ln.get("rows", []) for it in r if it.get("type") == "bar"] if spec.get("sprints", True) else []
    start = min(dates + [D(sp["start"]) for sp in sprints if D(sp["end"]) >= min(dates) - dt.timedelta(days=14)])
    end = max(dates) + dt.timedelta(days=3)
    span = max(1, (end - start).days)
    f = lambda d: round((d - start).days / span, 4)  # noqa: E731
    out = []
    for (it, ln), d in sorted(zip(items, dates), key=lambda p: p[1]):
        lab = it.get("label", "")
        if str(lang).startswith("fr"):  # French deck: planning.json « i18n.fr » (exact wording), else the item's label_fr
            lab = it.get("label_fr") or ((data.get("i18n") or {}).get("fr") or {}).get(lab, lab)
        lab = re.sub(r"\s*\(.*", "", lab).split(" - ")[0].strip()
        out.append({"x": f(d), "date": d.strftime("%d/%m"), "label": lab, "golive": ln.get("role") == "golive"})
    sps = [{"a": max(0, f(D(sp["start"]))), "b": min(1, f(D(sp["end"]))), "label": sp.get("label", "")}
           for sp in sprints if D(sp["end"]) >= start and D(sp["start"]) <= end]
    today = dt.date.today()
    return {"items": out, "sprints": sps, "today": f(today) if start <= today <= end else None,
            "today_label": today.strftime("%d/%m")}


def plan1_data(spec, mdir, lang="en"):
    """One-slide planning: one row per stream or House, bars and milestones labelled in place. Dates come from
    planning.json when an item refers to a planning id (« P-… »), so the slide follows the planning.
    spec: {"window": [a, z], "rows": [{"l", "l_fr", "items": [{"type", "a", "b", "d", "lab", "lab_fr", "pos", "tone"}]}]}"""
    data = json.loads((Path(mdir) / spec.get("file", "planning.json")).read_text(encoding="utf-8"))
    by = {it.get("id"): it for ln in data.get("lanes", []) for r in ln.get("rows", []) for it in r}
    fr = str(lang).startswith("fr")
    D = lambda v: dt.date.fromisoformat(str(v))  # noqa: E731

    def when(v, end=False):
        if isinstance(v, str) and v in by:
            it = by[v]
            v = it.get("end" if end else "start") or it.get("date")
        return D(v)
    A, Z = D(spec["window"][0]), D(spec["window"][1])
    span = (Z - A).days
    f = lambda d: round((d - A).days / span, 4)  # noqa: E731
    sprints = [it for ln in data.get("lanes", []) if ln.get("role") == "sprints" or ln.get("name") == "Sprints"
               for r in ln.get("rows", []) for it in r if it.get("type") == "bar"]
    sps = [{"a": max(0, f(D(sp["start"]))), "b": min(1, f(D(sp["end"]) + dt.timedelta(days=1))), "label": sp.get("label", "")}
           for sp in sprints if D(sp["end"]) >= A and D(sp["start"]) <= Z]
    months, m = [], dt.date(A.year, A.month, 1)
    while m <= Z:
        if m >= A:
            months.append({"x": f(m), "label": m.strftime("%b") if not fr else ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."][m.month - 1]})
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    rows = []
    for r in spec["rows"]:
        items = []
        for it in r.get("items", []):
            o = {"type": it.get("type", "dot"), "pos": it.get("pos", "r"), "tone": it.get("tone", "team")}
            if o["type"] in ("bar", "tbc"):
                a, b = when(it["a"]), when(it["b"], end=True)
                o.update(a=f(a), b=f(b + dt.timedelta(days=1)), da=a.strftime("%d/%m"), db=b.strftime("%d/%m"))
            else:
                d = when(it["d"], end=True)
                o.update(x=f(d), d=d.strftime("%d/%m"))
            lab = (it.get("lab_fr") if fr else None) or it.get("lab", "")
            o["lab"] = lab.format(d=o.get("d", ""), a=o.get("da", ""), b=o.get("db", ""))
            items.append(o)
        rows.append({"l": (r.get("l_fr") if fr else None) or r["l"], "items": items, "sep": r.get("sep", False)})
    today = dt.date.today()
    return {"rows": rows, "sprints": sps, "months": months, "today": f(today) if A <= today <= Z else None, "fr": fr}


def planning_gantt(spec, mdir):
    """Detailed Gantt for one or more lanes of planning.json: one line per planning row.

    spec: {"lanes": [lane names], "file": "planning.json", "start": iso, "end": iso, "dense": bool}
    Holidays come from planning.json "holidays" (or the labelled onepager shades) and are drawn as bands."""
    data = json.loads((Path(mdir) / spec.get("file", "planning.json")).read_text(encoding="utf-8"))
    D = lambda v: dt.date.fromisoformat(str(v))  # noqa: E731
    if spec.get("ids"):  # a timeline of a few planning items only (phase deliveries, end of build, go-lives)
        for ln in data.get("lanes", []):
            ln["rows"] = [r for r in ([it for it in row if it.get("id") in spec["ids"]] for row in ln.get("rows", [])) if r]
            if spec.get("split"):  # one line per item, named « Phase 1 - 11/12 », in the order of spec["lanes"]
                ln["rows"] = [[dict(it, row=f'{re.sub(r"[(].*", "", it.get("label", "")).split(" - ")[0].strip()} - '
                                         f'{D(it.get("date") or it.get("end")).strftime("%d/%m")}')] for r in ln["rows"] for it in r]
        if spec.get("split"):
            data["lanes"] = sorted(data.get("lanes", []), key=lambda ln: spec["lanes"].index(ln["name"]) if ln["name"] in spec["lanes"] else 99)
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
    lanes, infos, titles = [], {}, {}
    for lane in data.get("lanes", []):
        if lane["name"] not in spec["lanes"]:
            continue
        grp = re.sub(r"\s*\([^)]*\)", "", lane["name"]).replace("Deliveries to the Boosted Sandbox", "Deliveries")
        for row in lane.get("rows", []):
            first = row[0]
            name = first.get("row") or first.get("label", "")
            name = re.sub(r"\s*\([^)]*\)|\s+in XX$", "", name).strip()  # short line names: details stay in the Excel
            ln = {"n": name, "segs": [], "ms": []}
            if spec.get("headers"):  # overview: the phase goes in a left column
                ln["grp"] = grp
            for it in row:
                env = it.get("env") or lane.get("env")  # key of planning.json "environments" (card on click in the HTML)
                if env:
                    ln.setdefault("e", env)
                    ln.setdefault("t0", it.get("label", ""))
                if it.get("info"):
                    infos[it.get("label", "")] = it["info"]
                if it.get("label_fr"):
                    titles[it.get("label", "")] = {"en": it.get("label", ""), "fr": it["label_fr"]}
                if it.get("start") or it.get("date"):  # row span, shown when the row name is clicked
                    a_, b_ = D(it.get("start") or it["date"]), D(it.get("end") or it.get("date") or it["start"])
                    ln["_a"] = min(ln.get("_a", a_), a_); ln["_b"] = max(ln.get("_b", b_), b_)
                if it["type"] == "bar":
                    sg = {"a": off(it["start"]), "b": off(it["end"]) + 1,
                          "c": _bar_colour(it.get("label", "")), "t": it.get("label", ""),
                          "dt": f'{D(it["start"]).strftime("%d/%m")} - {D(it["end"]).strftime("%d/%m")}'}
                    if env:
                        sg["e"] = env
                    ln["segs"].append(sg)
                elif it["type"] == "milestone":
                    ln["ms"].append(off(it["date"]))
                    ln.setdefault("msi", []).append({"d": off(it["date"]), "t": it.get("label", ""),
                                                     "dt": D(it["date"]).strftime("%d/%m"), **({"e": env} if env else {})})
                elif it["type"] == "note":
                    t = it.get("label", "")
                    ln["note"] = {"d": max(0, off(it["date"])), "t": t.split(":", 1)[1].strip() if ":" in t else t}
            if ln.get("_a"):
                a_, b_ = ln.pop("_a"), ln.pop("_b")
                ln["dt0"] = a_.strftime("%d/%m") if a_ == b_ else f'{a_.strftime("%d/%m")} - {b_.strftime("%d/%m")}'
            lanes.append(ln)
    hol = data.get("holidays") or [{"start": h["start"], "end": h["end"], "label": h["label"]}
                                   for h in (data.get("onepager") or {}).get("shades", []) if h.get("label")]
    shades = [{"a": off(h["start"]), "b": off(h["end"]) + 1, "label": h.get("label", "")} for h in hol]
    gl = [it for ln in data.get("lanes", []) if ln.get("role") == "golive" for r in ln["rows"] for it in r]
    gl_env = {id(it): it.get("env") or ln.get("env") for ln in data.get("lanes", []) if ln.get("role") == "golive"
              for r in ln["rows"] for it in r}
    milestones = [{"d": off(it["date"]), "label": re.sub(r" go-live.*", "", it.get("label", "")), "c": "bordeaux",
                   "t": it.get("label", ""), "dt": D(it["date"]).strftime("%d/%m"),
                   **({"e": gl_env[id(it)]} if gl_env.get(id(it)) else {})}
                  for it in gl if 0 <= off(it["date"]) < days]
    today = dt.date.today()
    g = {"days": days, "months": months, "weeks": weeks, "day_ticks": True, "lanes": lanes, "shades": shades, "milestones": milestones,
         "today": {"d": (today - start).days, "label": "Today · " + today.strftime("%d/%m")}}
    if spec.get("dense") or len(lanes) > 7:
        g["dense"] = True
    if len(lanes) > 18:  # whole planning on one slide
        g["xs"] = True
    if spec.get("headers"):
        g["grouped"] = True
    used = {sg.get("e") for ln in lanes for sg in ln["segs"] + ln.get("msi", [])} | {ln.get("e") for ln in lanes} \
        | {m.get("e") for m in milestones}
    envs = {k: v for k, v in (data.get("environments") or {}).items() if k in used}
    for it in gl:
        if it.get("info"):
            infos[it.get("label", "")] = it["info"]
        if it.get("label_fr"):
            titles[it.get("label", "")] = {"en": it.get("label", ""), "fr": it["label_fr"]}
    if envs:  # cards on click: which environment, realm and instance per House, which systems are connected
        g["envs"] = envs
        g["infos"] = infos
        g["titles"] = titles
    return g


# ── Test data sets from office-templates.json ───────────────────────────────────────────────────
def datasets_table(spec, mdir, lang):
    """spec: {"part": 1, "per": 7} -> one page of the test data sets."""
    en = str(lang).startswith("en")
    rows = json.loads((Path(mdir) / "office-templates.json").read_text(encoding="utf-8")).get("datasets", [])
    per, part = int(spec.get("per", 7)), int(spec.get("part", 1))
    page = rows[(part - 1) * per: part * per]
    h = (["ID", "Data set", "Customer state", "Maison", "Environment", "Needed by", "Volume", "Used to test", "Owner"] if en else
         ["ID", "Jeu de données", "État du client", "Maison", "Environnement", "Nécessaire pour", "Volume", "Sert à tester", "Porteur"])
    w = [.05, .13, .19, .08, .1, .12, .08, .18, .07]
    f = ("id", "jeu", "etat", "maison", "env", "besoin", "volume", "usage", "porteur")
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)],
            "rows": [[{"t": x.get("id", ""), "muted": True}, f"**{x.get('jeu', '')}**"] + [x.get(k, "") for k in f[2:]] for x in page],
            "compact": True}


# ── Risks and scope from office-templates.json ──────────────────────────────────────────────────
# One source for the register: the slides, the matrix and Risks_<tag>.xlsx read the same rows. A field may carry
# a translation in <field>_fr (used by a French deck); without it the source text is shown.
_LEVELS = {("High", "High"): 4, ("High", "Medium"): 3, ("Medium", "High"): 3, ("Medium", "Medium"): 2,
           ("Low", "High"): 2, ("High", "Low"): 2, ("Low", "Medium"): 1, ("Medium", "Low"): 1, ("Low", "Low"): 1}
_LEVEL_T = {"en": {4: "Critical", 3: "High", 2: "Medium", 1: "Low"}, "fr": {4: "Critique", 3: "Élevé", 2: "Moyen", 1: "Faible"}}


def _tr(row, key, lang):
    return (row.get(f"{key}_fr") if str(lang).startswith("fr") else None) or row.get(key) or ""


def _risk_level(r):
    return _LEVELS.get((r.get("probabilite"), r.get("impact")), 2)


def _risks(mdir):
    return json.loads((Path(mdir) / "office-templates.json").read_text(encoding="utf-8")).get("risks", [])


def risks_table(spec, mdir, lang):
    """spec: {"part": 1, "per": 8} -> one page of the register: open risks by level then id, closed ones last."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    rows = sorted(_risks(mdir), key=lambda r: (r.get("statut") == "Closed", -_risk_level(r), r["id"]))
    if spec.get("status") == "open":
        rows = [r for r in rows if r.get("statut") != "Closed"]
    elif spec.get("status") == "closed":
        rows = [r for r in rows if r.get("statut") == "Closed"]
    per, part = int(spec.get("per", 8)), int(spec.get("part", 1))
    h = (["Id", "Risque", "Niveau", "Mitigation", "Porteur", "Échéance"] if lg == "fr" else
         ["Id", "Risk", "Level", "Mitigation", "Owner", "Due"])
    w = [.06, .36, .1, .26, .12, .1]

    def due(r):
        if r.get("statut") == "Closed":
            return "Clos" if lg == "fr" else "Closed"
        e = r.get("echeance")
        if e:
            try:
                return dt.date.fromisoformat(str(e)).strftime("%d/%m")
            except ValueError:
                return str(e)
        return "À confirmer" if lg == "fr" else "TBC"

    out = []
    for r in rows[(part - 1) * per: part * per]:
        lv = 0 if r.get("statut") == "Closed" else _risk_level(r)
        lvl = {"dot": f"l{lv}", "t": _LEVEL_T[lg][lv]} if lv else {"t": "Clos" if lg == "fr" else "Closed", "muted": True}
        owner = r.get("porteur") or ""
        if owner == "To confirm" and lg == "fr":
            owner = "À confirmer"
        out.append([{"t": r["id"], "muted": True}, {"t": _tr(r, "risque", lg)}, lvl, {"t": _tr(r, "mitigation", lg) or _tr(r, "detail", lg)},
                    {"t": owner}, {"t": due(r)}])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "compact": True}


def risk_matrix(spec, mdir, lang):
    """Matrix chips (probability row, impact column) and the top critical risks, open risks only."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    prow, icol = {"High": 1, "Medium": 2, "Low": 3}, {"High": 2, "Medium": 1, "Low": 0}
    chips, top = {}, []
    open_r = [r for r in _risks(mdir) if r.get("statut") != "Closed"]
    for r in open_r:
        k = f'{prow.get(r.get("probabilite"), 2)},{icol.get(r.get("impact"), 1)}'
        chips.setdefault(k, []).append(r["id"])
    crit = sorted([r for r in open_r if _risk_level(r) == 4], key=lambda r: (str(r.get("echeance") or "9999"), r["id"]))
    for r in crit[: int(spec.get("top", 5))]:
        top.append({"id": r["id"], "t": _tr(r, "risque", lg), "lev": _tr(r, "detail", lg), "lvl": "l4", "lt": _LEVEL_T[lg][4]})
    return {"chips": chips, "top": top}


def scope_table(spec, mdir, lang):
    """spec: {"part": 1, "per": 7} -> one page of the scope (Area, Requirement, Description, Scope)."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    rows = json.loads((Path(mdir) / "office-templates.json").read_text(encoding="utf-8")).get("scope", [])
    if spec.get("view") == "summary":  # one line per area: what is in V1, what is not (and when), what is validated
        areas = []
        for r in rows:
            a = _tr(r, "domaine", lg)
            if a not in areas:
                areas.append(a)
        h = (["Domaine", "Dans le périmètre V1", "Hors V1", "Validés"] if lg == "fr" else ["Area", "In scope V1", "Not in V1", "Validated"])
        out = []
        for a in areas:
            rs = [r for r in rows if _tr(r, "domaine", lg) == a]
            inn = [r for r in rs if r.get("perimetre") == "In scope"]
            outr = [r for r in rs if r not in inn]
            val = sum(1 for r in rs if str(r.get("valide", "")).startswith("Validated"))
            def lab(r):
                v = r.get("version")
                return _tr(r, "exigence", lg) + (f" ({v})" if v and v not in ("-", "V1") else "")
            out.append([{"t": a, "muted": True}, ", ".join(_tr(r, "exigence", lg) for r in inn) or "-",  # one line per area: fits one slide
                        ", ".join(lab(r) for r in outr) or "-", f"{val} / {len(rs)}"])
        return {"cols": [{"h": a_, "w": b_} for a_, b_ in zip(h, [.15, .4, .33, .12])], "rows": out, "compact": True}
    per, part = int(spec.get("per", 7)), int(spec.get("part", 1))
    h = ["Domaine", "Besoin", "Description", "Périmètre"] if lg == "fr" else ["Area", "Requirement", "Description", "Scope"]
    w = [.12, .2, .5, .18]
    lab = {"en": {"In scope": "In scope", "Out of scope": "Out of scope", "To decide": "To decide"},
           "fr": {"In scope": "Dans le périmètre", "Out of scope": "Hors périmètre", "To decide": "À décider"}}
    pill = {"In scope": "ok", "Out of scope": "afaire", "To decide": "risque"}
    order = {"In scope": 0, "To decide": 1, "Out of scope": 2}
    rows = sorted(rows, key=lambda r: order.get(r.get("perimetre"), 1))  # stable: in scope, to decide, out of scope
    out = []
    for r in rows[(part - 1) * per: part * per]:
        p = r.get("perimetre", "")
        t = lab[lg].get(p, p) + (f' {r["version"]}' if p == "In scope" and r.get("version") else "")
        out.append([{"t": _tr(r, "domaine", lg), "muted": True}, f'**{_tr(r, "exigence", lg)}**', _tr(r, "description", lg),
                    {"pill": pill.get(p, "cours"), "t": t}])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "group": True, "compact": True}


def _upcoming_mod():
    p = Path(__file__).resolve().parents[1] / "livrables" / "upcoming.py"
    spec = importlib.util.spec_from_file_location("upcoming", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ISSUE_STATUS = {"done": ("ok", "Done", "Fait"), "in_progress": ("cours", "In progress", "En cours"), "to_do": ("afaire", "To do", "À faire"),
                "at_risk": ("risque", "At risk", "À risque"), "blocked": ("bloque", "Blocked", "Bloqué"),
                "to_present": ("afaire", "To present", "À présenter"), "presented": ("cours", "Presented", "Présenté"),
                "in_correction": ("cours", "In correction", "En correction"),
          "design_done": ("cours", "Design done", "Design fait"),
                "components_in_correction": ("cours", "Components in correction", "Composants en correction"),
                "partially_validated": ("cours", "Partially validated", "Validé partiellement"),
                "validated": ("ok", "Validated", "Validé"), "components_available": ("ok", "Components available", "Composants disponibles"), "cancelled": ("afaire", "Cancelled", "Annulé")}
HOLIDAYS = {dt.date(2026, 12, 25), dt.date(2027, 1, 1), dt.date(2027, 3, 29)}  # same list as the workbook's slip formula


def _wd_slip(a, b):
    """Working days from a to b (negative when b is earlier), as the « Slip » column of the workbook."""
    if not a or not b or a == b:
        return 0
    s, e, sign = (a, b, 1) if b > a else (b, a, -1)
    n = sum(1 for k in range(1, (e - s).days + 1) if (s + dt.timedelta(days=k)).weekday() < 5
            and s + dt.timedelta(days=k) not in HOLIDAYS)
    return sign * n


def _issues_table(spec, items, late, lg):
    """One line per action: what is expected (bold) with its House / step, the owner, the due date with the revised one and
    the slip in working days, the status, and the « Problem and solution » column of the workbook ("Solution:" in bold)."""
    fr = lg == "fr"
    today = dt.date.today()

    def d(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        dd, mm = int(m.group(1)), int(m.group(2))
        return min((dt.date(y, mm, dd) for y in (today.year - 1, today.year, today.year + 1)), key=lambda x: abs((x - today).days))
    h = (["Domaine", "Sous-domaine", "Action", "Porteur", "Échéance", "Statut", "Impact et décision"] if fr else
         ["Area", "Sub-area", "Action", "Owner", "Due", "Status", "Impact and decision"])  # the « Problem and solution » column became Impact + Decision
    w = [.08, .09, .29, .1, .08, .1, .26]
    per, part = int(spec.get("per", 11)), int(spec.get("part", 1))
    out, prev = [], (None, None, None)
    if spec.get("weight"):  # pages cut by height (a long description counts more), never by a fixed number of lines
        def wt(it):
            side = "\n".join(t for t in (_tr(it, k, lg).replace("\\n", "\n") for k in ("issue", "impact", "decision")) if t.strip())
            n_desc = sum(max(1, -(-len(ln) // 80)) for ln in _tr(it, "desc", lg).replace("\\n", "\n").split("\n"))
            n_side = sum(max(1, -(-len(ln) // 55)) for ln in side.split("\n")) if side else 1  # narrower column
            return max(1.0, max(n_desc, n_side) * .55 + .6)
        pages, cur, acc = [], [], 0.0
        for it in items:
            if cur and acc + wt(it) > float(spec["weight"]):
                pages.append(cur); cur, acc = [], 0.0
            cur.append(it); acc += wt(it)
        if cur:
            pages.append(cur)
        page = pages[part - 1] if part <= len(pages) else []
    else:
        page = items[(part - 1) * per: part * per]
    for it in page:  # every text comes from the workbook as it is: title, area, sub-area, description
        p, en, frs = _status_cell(it, ISSUE_STATUS, lg)
        area, sub, sub2 = (_tr(it, k, lg).replace("\\n", "\n") for k in ("area", "sub", "sub2"))
        subcell = "\n".join([t for t in (sub, sub2) if t])  # on every row: the list is sorted by date, not grouped
        desc = _tr(it, "desc", lg).replace("\\n", "\n").strip()
        name = {"title": _tr(it, "name", lg), "sub": desc}
        base, rev = d(it.get("due")), d(it.get("revised"))
        txt = str(it.get("due", "")) if not base else base.strftime("%d/%m")
        if base and rev and rev != base:
            sl = _wd_slip(base, rev)
            txt = f'{base.strftime("%d/%m")} → {rev.strftime("%d/%m")}\n({"+" if sl > 0 else ""}{sl} {"j" if fr else "d"})'
        if id(it) in late and base and (not rev or rev < today):  # past due and no new date planned: counted up to today, flagged
            sl = _wd_slip(base, today)
            txt = (f'{base.strftime("%d/%m")} → {"aujourd'hui" if fr else "today"} (+{sl} {"j" if fr else "d"})\n'
                   + ("⚠ Pas de nouvelle date prévue" if fr else "⚠ No new date planned"))
        due = {"t": f"**{txt}**", "c": "B3261E"} if id(it) in late else txt
        iss = _tr(it, "issue", lg).replace("\\n", "\n")
        iss = re.sub(r"(^|\n)(Solution\s?:)", r"\1**\2**", iss)
        for k_, lab in (("impact", "Impact"), ("decision", "Décision" if fr else "Decision")):  # extra columns of the workbook, when filled
            t_ = _tr(it, k_, lg).replace("\\n", "\n").strip()
            if t_:
                iss = (iss + "\n" if iss else "") + f"**{lab} :** {t_}" if fr else (iss + "\n" if iss else "") + f"**{lab}:** {t_}"
        own = str(it.get("owner", "") or "")
        own = {"To define": "À définir", "To confirm": "À confirmer"}.get(own, own) if fr else own
        out.append([{"t": area, "muted": True}, {"t": subcell, "muted": True}, name, own, due,
                    {"tag": p, "t": frs if fr else en}, {"t": iss, "bg": "FBF1EE"} if iss else ""])
        prev = (area, sub, sub2)
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "compact": True,
            **({"dense": True} if spec.get("dense") else {})}


def kpi_data(spec, mdir, lang):
    """One « Build KPIs and House plan » slide: the project timeline with the QA / UAT / bugfix dates of each House
    (proposal lane of planning.json), then the Jira KPIs of the last snapshot: done / total, last 7 days, pace
    needed to end the build, bugs (type Bug), progress per phase with the environment where it is available,
    tickets done per week. Nothing is invented: a missing figure is said missing."""
    fr = str(lang).startswith("fr")
    PH = _phases_mod()
    D = lambda v: dt.date.fromisoformat(str(v))  # noqa: E731
    plan = json.loads((Path(mdir) / "planning.json").read_text(encoding="utf-8"))
    items = {it["id"]: it for ln in plan["lanes"] for row in ln["rows"] for it in row if it.get("id")}
    hist = json.loads((Path(mdir) / "state" / "phases_history.json").read_text(encoding="utf-8"))
    snap = hist["snapshots"][-1]
    day = D(snap["date"])
    rows, _ = PH.phase_rows(mdir, lang)
    build = [r for r in rows if r["id"] != "OPS"]
    tot = sum(r["total"] for r in build)
    done = sum(r["counts"].get("done", 0) for r in build)
    pts = sorted(hist.get("burndown", []), key=lambda p: p["date"])
    week_ago = [p for p in pts if D(p["date"]) <= day - dt.timedelta(days=7)]
    last7 = done - week_ago[-1]["done"] if week_ago else None
    end = D(PH.config(mdir).get("build_end"))
    hol = {dt.date(2026, 12, 25), dt.date(2027, 1, 1)}
    wd = sum(1 for k in range(1, (end - day).days + 1) if (day + dt.timedelta(days=k)).weekday() < 5 and day + dt.timedelta(days=k) not in hol)
    need = round((tot - done) / max(.2, wd / 5), 1)
    weeks = {}
    for p in pts:  # done at the last snapshot of each ISO week, then the difference week over week
        y, w, _ = D(p["date"]).isocalendar()
        weeks[(y, w)] = p["done"]
    keys = sorted(weeks)
    vel = [{"w": f"S{w}", "mon": dt.date.fromisocalendar(y, w, 1).isoformat(), "v": weeks[k] - (weeks[keys[i - 1]] if i else 0),
            "partial": k == keys[-1] and day.weekday() < 4} for i, k in enumerate(keys) for y, w in [k]]
    # Where the build tickets stand after development, one point per relevé with the status of each ticket:
    # dev done, then QA, then staging, then done. A ticket counts for a stage when it is at that stage or beyond.
    # KORE workflow (Jira, 10/12): ... DEV DONE -> READY TO QA -> ... -> Terminé
    FINAL = ("TERMINÉ", "DONE", "CLOSED", "FERMÉ")
    def rank(st):
        s = str(st or "").upper()
        if s in FINAL:
            return 4
        if any(k in s for k in ("STAGING", "STG", "UAT", "PROD")):
            return 3
        if "QA" in s or s in ("TESTING", "TO BE VALIDATED", "IN TEST", "TEST"):
            return 2
        if s == "DEV DONE":
            return 1
        return 0
    curve = []
    for sn in hist["snapshots"]:
        tk = [t for t in (sn.get("tickets") or []) if t.get("phase") not in (None, "", "OPS") and t.get("st") != "Rejeté"]
        if tk:
            r = [rank(t.get("st")) for t in tk]
            curve.append({"d": sn["date"], "scope": len(tk), "dev": sum(1 for x in r if x >= 1), "qa": sum(1 for x in r if x >= 2),
                          "stg": sum(1 for x in r if x >= 3), "fin": sum(1 for x in r if x >= 4)})
    T = snap.get("tickets") or []
    bugs = [t for t in T if (t.get("type") or "").lower() in ("bug", "défaut", "defect")]
    stories = [t for t in T if t.get("type") == "Story"]
    tasks = [t for t in T if t.get("type") in ("Tâche", "Task", "Sous-tâche", "Sub-task")]
    dl = yamlmin_items(Path(mdir) / "deliverables.yml")
    def env(pid):  # where the phase can be tested: the « DEV DONE tickets made available on Dev test » action
        n = pid[1:]
        a = next((x for x in dl if x.get("sub") == f"Phase {n}" and str(x.get("name", "")).startswith("DEV DONE")), None)
        if a is None:  # one line per phase (since 13/12): available once the line reached « On Dev test »
            ln = next((x for x in dl if x.get("sub") == f"Phase {n}" and x.get("steps")), None)
            if ln is not None:
                import action_status as AS
                a = dict(ln, status="done" if AS.reached(ln, "On Dev test") else "to_do")
        stg = items.get("P-015")
        if stg and day >= D(stg["date"]):
            return ("STG Live", True)
        if not a:
            return ("À définir" if fr else "To define", False)
        if a.get("status") == "done":
            return ("Dev test", True)
        when = a.get("revised") or a.get("due")
        return ((f"Dev test le {when}" if fr else f"Dev test on {when}"), False)
    phases = []
    for r in build:
        c = r["counts"]
        st = {"done": ("Terminé", "Done"), "on_track": ("Dans les temps", "On track"), "behind": ("En retard", "Late"),
              "late": ("En retard", "Late")}[r["status"]]
        if r["status"] != "done" and not c.get("done") and not c.get("dev") and not c.get("review"):
            st = ("Pas démarrée", "Not started")
        e = env(r["id"])
        phases.append({"n": f'P{r["id"][1:]}', "due": D(r["due"]).strftime("%d/%m"), "tot": r["total"], "done": c.get("done", 0),
                       "dev": c.get("dev", 0) + c.get("review", 0), "exp": r["elapsed"] / 100, "st": st[0] if fr else st[1],
                       "late": r["status"] in ("behind", "late"), "env": e[0], "env_ok": e[1]})
    # timeline: sprints, phase deliveries, STG Live, the proposal lane per House, go-lives
    lane = next((ln for ln in plan["lanes"] if ln.get("highlight")), {"rows": []})
    gl = {it.get("entity"): it for ln in plan["lanes"] if ln.get("role") == "golive" for row in ln["rows"] for it in row}
    houses = []
    for row in lane["rows"]:
        name = row[0].get("row") or ""
        if not name or name == "KORE":
            continue
        bars = [it for it in row if it.get("type") == "bar"]
        def rng(kind):
            b = sorted((x for x in bars if (x.get("in_label") or "") == kind), key=lambda x: x["start"])
            if not b:
                return None
            segs = []
            for x in b:
                if segs and (D(x["start"]) - segs[-1][1]).days <= 3:
                    segs[-1][1] = max(segs[-1][1], D(x["end"]))
                else:
                    segs.append([D(x["start"]), D(x["end"])])
            def f(a, z):  # compact: 21-25/01, 28/01-02/02, 12/02
                if a == z:
                    return a.strftime("%d/%m")
                return f'{a.strftime("%d")}-{z.strftime("%d/%m")}' if a.month == z.month else f'{a.strftime("%d/%m")}-{z.strftime("%d/%m")}'
            return ", ".join(f(a, z) for a, z in segs)
        g = gl.get(name) or gl.get(" + ".join(reversed(name.split(" + "))))
        houses.append({"name": name, "bars": [{"a": x["start"], "b": x["end"], "k": x.get("in_label") or ""} for x in bars],
                       "dates": [(k, rng(k)) for k in ("QA", "QA bugfix", "UAT", "UAT bugfix") if rng(k)], "golive": g["date"] if g else None})
    sprints = [{"l": it["label"], "a": it["start"], "b": it["end"]} for ln in plan["lanes"] if ln.get("role") == "sprints"
               for it in ln["rows"][0]]
    ms = [{"l": f'P{i}', "d": items[pid]["date"]} for i, pid in enumerate(("P-050", "P-051", "P-052", "P-053"), 1) if pid in items]
    stg = items.get("P-015", {}).get("date")
    stg0 = items.get("P-015", {}).get("date")  # QA on Dev test stops before the switch to STG Live (call of 08/12)
    stop_qa = D(stg0) if stg0 else None
    qa = []  # progressive QA on Dev test: one bar per phase, from its start (actions file) for two weeks
    for n in (1, 2, 3, 4):
        a = next((x for x in dl if x.get("sub") == f"Phase {n}" and str(x.get("name", "")).startswith("QA on Dev test")), None)
        when = (a or {}).get("revised") or (a or {}).get("due")
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(when or ""))
        if not m:
            continue
        dd, mm = int(m.group(1)), int(m.group(2))
        st = min((dt.date(y, mm, dd) for y in (day.year - 1, day.year, day.year + 1)), key=lambda x: abs((x - day).days))
        en = st + dt.timedelta(days=14)  # two weeks, brought back to the last working day (24/12 rather than 25/12)
        if stop_qa and en >= stop_qa:  # decision of 08/12: QA on Dev test stops before the switch to STG Live
            en = stop_qa - dt.timedelta(days=1)
            while en.weekday() >= 5 or en in hol:
                en -= dt.timedelta(days=1)
        while en.weekday() >= 5 or en in hol:
            en -= dt.timedelta(days=1)
        qa.append({"l": f"P{n}", "a": st.isoformat(), "b": en.isoformat(),
                   "done": a.get("status") == "done"})
    rel = [{"d": items[i]["date"] if items[i].get("date") else items[i]["start"], "l": items[i].get("in_label") or items[i].get("label", "")}
           for i in ("P-099", "P-100", "P-140") if i in items]
    qa_house = sorted(b["a"] for h in houses for b in h["bars"] if b["k"] == "QA")
    freeze = {"a": qa_house[0], "b": rel[0]["d"]} if qa_house and rel else None  # KORE code on STG Live, no release (call of 07/12)
    cfg = PH.config(mdir)
    areas = []
    for a_ in cfg.get("areas", []):
        c = snap.get("areas", {}).get(a_["name"])
        if c and sum(c.values()):
            areas.append({"n": a_.get("name_fr") if fr and a_.get("name_fr") else a_["name"], "done": c.get("done", 0),
                          "dev": c.get("dev", 0) + c.get("review", 0), "tot": sum(c.values())})
    return {"fr": fr, "qa": qa, "areas": areas, "releases": rel, "freeze": freeze, "part": spec.get("part", "all"), "build_end": end.isoformat(), "day": day.isoformat(), "tot": tot, "done": done, "last7": last7, "need": need,
            "end": end.strftime("%d/%m"), "bugs": len(bugs), "bugs_open": sum(1 for t in bugs if t.get("state") != "done"),
            "stories": (sum(1 for t in stories if t["state"] == "done"), len(stories)),
            "tasks": (sum(1 for t in tasks if t["state"] == "done"), len(tasks)), "phases": phases, "vel": vel, "curve": curve,
            "fin": curve[-1]["fin"] if curve else None, "devdone": curve[-1]["dev"] if curve else None,
            "houses": houses, "sprints": sprints, "ms": ms, "stg": stg, "uat_sessions": spec.get("uat_sessions", []),
            "window": (spec.get("start", "2026-11-23"), spec.get("end", "2027-03-21"))}


def yamlmin_items(p, virtual=False):
    """Actions of deliverables.yml, statuses normalised (lines with their own steps, see lib/action_status.py)."""
    import action_status as AS
    return AS.normalize(_yaml(Path(p).read_text(encoding="utf-8")).get("items", []), virtual=virtual)


def deliv_by_id(mdir, file="deliverables.yml"):
    """{id: action}, with the virtual design steps (<id>#mock, <id>#comp, <id>#spec) of the one-line-per-topic actions."""
    return {it.get("id"): it for it in yamlmin_items(Path(mdir) / file, virtual=True)}


def _status_cell(it, table, lg):
    """(pill, en, fr) of an action: its own label when the line has its own steps, else the table of codes."""
    import action_status as AS
    if "status_label" in it:
        return AS.pill(it), it["status_label"], it["status_fr"]
    return table.get(it.get("status"), ("cours", it.get("status", ""), it.get("status", "")))


def deliverables_table(spec, mdir, lang):
    """spec: {"part": 1, "per": 11} -> one page of deliverables.yml: Area, Sub-area (when the items carry one:
    a House, an environment type, a test type), Deliverable, Owner, Due, Status. Area and sub-area are shown once
    per group on the page."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    items = yamlmin_items(Path(mdir) / spec.get("file", "deliverables.yml"))
    has_sub = any(it.get("sub") for it in items)
    per, part = int(spec.get("per", 11)), int(spec.get("part", 1))
    late = set()
    if spec.get("only") == "issues":  # the stakes only: blocked, at risk, or past due and not finished
        today = dt.date.today()
        finished = ("done", "validated", "components_available", "cancelled")

        def due_date(v):
            m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
            if not m:
                return None
            d_, m_ = int(m.group(1)), int(m.group(2))
            cands = [dt.date(y, m_, d_) for y in (today.year - 1, today.year, today.year + 1)]
            return min(cands, key=lambda x: abs((x - today).days))  # dd/mm: the closest year to today
        for it in items:
            dd = due_date(it.get("due"))
            if it.get("status") not in finished and dd and dd < today:
                late.add(id(it))
        items = [it for it in items if it.get("status") in ("blocked", "at_risk") or id(it) in late]
    why = {}
    if spec.get("only") in ("upcoming", "to_date", "late", "week"):  # what the weekly reads (livrables/upcoming.py)
        U = _upcoming_mod()
        hz = 6 - dt.date.today().weekday() if spec["only"] == "week" else int(spec.get("horizon", 14))  # week: today to Sunday
        if spec.get("use_revised"):  # sort on the current target (revised date when set), the baseline stays shown in the row
            orig = {}
            def _cur(it):
                rv = str(it.get("revised") or "")
                cp = dict(it, due=rv) if re.fullmatch(r"\d{1,2}/\d{1,2}", rv.strip()) else dict(it)
                orig[id(cp)] = it
                return cp
            c = U.classify([_cur(it) for it in items], horizon=hz, lg=lg)
            for k in ("late", "soon"):
                c[k] = [(d_, orig[id(it)]) for d_, it in c[k]]
        else:
            c = U.classify(items, horizon=hz, lg=lg)
        if spec["only"] in ("upcoming", "late", "week"):  # late, then due within the horizon (late only / this week only)
            late = {id(it) for _, it in c["late"]}
            soon = {id(it) for _, it in c["soon"]}
            keep = late if spec["only"] == "late" else soon if spec["only"] == "week" else late | soon
        else:  # no due date although it should have one, the ones that matter in the coming weeks
            why = {id(it): r for r, it, near in c["to_date"] if near or spec.get("all")}
            keep = set(why)
        items = [it for it in items if id(it) in keep]
    if spec.get("layout") == "issues":  # what is expected, the slip, the problem and how it is solved (meeting decks)
        return _issues_table(spec, items, late, lg)
    has_type = any(it.get("type") for it in items)
    if has_sub:
        h = (["Domaine", "Sous-domaine", spec.get("item_label_fr", "Livrable"), "Porteur", "Échéance", "Statut"] if lg == "fr" else
             ["Area", "Sub-area", spec.get("item_label", "Deliverable"), "Owner", "Due", "Status"])
        w = [.15, .13, .39, .12, .09, .12]
        if has_type:  # the kind of document expected (Figma mock-ups, QA report, written approval...)
            h.insert(3, "Type de livrable" if lg == "fr" else "Deliverable type")
            w = [.11, .11, .3, .13, .13, .11, .11]
    else:
        h = (["Domaine", spec.get("item_label_fr", "Livrable"), "Porteur", "Échéance", "Statut"] if lg == "fr" else
             ["Area", spec.get("item_label", "Deliverable"), "Owner", "Due", "Status"])
        w = [.2, .42, .14, .1, .14]
    st = {"done": ("ok", "Done", "Fait"), "in_progress": ("cours", "In progress", "En cours"), "to_do": ("afaire", "To do", "À faire"),
          "at_risk": ("risque", "At risk", "À risque"), "blocked": ("bloque", "Blocked", "Bloqué"),
          # design stages: where a House's mock-ups stand
          "to_present": ("afaire", "To present", "À présenter"), "presented": ("cours", "Presented", "Présenté"),
          "in_correction": ("cours", "In correction", "En correction"),
          "design_done": ("cours", "Design done", "Design fait"),
          "partially_validated": ("cours", "Partially validated", "Validé partiellement"),
          "validated": ("ok", "Validated", "Validé"), "components_available": ("ok", "Components available", "Composants disponibles"), "cancelled": ("afaire", "Cancelled", "Annulé")}
    fr_map = {"To define": "À définir", "To confirm": "À confirmer", "Before QA": "Avant la QA", "Mid-Dec": "Mi-décembre",
              "Done": "Fait", "Tracking team": "Équipe tracking", "This week": "Cette semaine", "Week of 14/12": "Semaine du 14/12"}
    tx = (lambda v: fr_map.get(v, v)) if lg == "fr" else (lambda v: v)  # noqa: E731
    out, prev = [], (None, None, None)
    for it in items[(part - 1) * per: part * per]:
        p, en, fr = _status_cell(it, st, lg)  # the real status, always
        area, sub, sub2 = (_tr(it, k, lg).replace("\\n", "\n") for k in ("area", "sub", "sub2"))  # "\n" in the yml = line break
        row = [{"t": area, "muted": True}]
        if has_sub:  # sub-area once per group, then the optional sub-sub-area (a lot, a step) when it changes
            new_sub = (area, sub) != prev[:2]
            parts = ([sub] if new_sub else []) + ([sub2] if sub2 and (new_sub or sub2 != prev[2]) else [])
            row.append({"t": "\n".join(parts), "muted": True})
        reason = why.get(id(it), "")
        desc = "" if spec.get("desc") is False else (reason[:1].upper() + reason[1:] + ".") if reason else _tr(it, "desc", lg).replace("\\n", "\n")  # one sentence under the title: what it is, or why it needs a date
        row.append(f'**{_tr(it, "name", lg)}**' + (f"\n{desc}" if desc else "") if (has_type or desc) else _tr(it, "name", lg))
        if has_sub and has_type:
            row.append(_tr(it, "type", lg))
        due = tx(str(it.get("due", "")))
        if id(it) in why:
            due = {"pill": "risque", "t": "Date manquante" if lg == "fr" else "Missing date"}
        elif id(it) in late:  # past due: the date itself is flagged, the status column keeps the real status
            due = {"pill": "risque", "t": due}
        row += [tx(str(it.get("owner", ""))), due, {"pill": p, "t": fr if lg == "fr" else en}]
        out.append(row)
        prev = (area, sub, sub2)
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "group": True, **({"compact": True} if spec.get("compact") else {}), **({"dense": True} if spec.get("dense") else {})}


def design_blocks(spec, mdir, lang):
    """Same spec as from_design ({"houses": {House: [lot 1 mockups, lot 1 components, lot 2 mockups, lot 2 components,
    specifications]}, "extra": [Flows...], "names": {House: full name}}) -> one block per House, its steps sorted in three
    groups: validated, with the House (presented, validation expected), still to come. Read from deliverables.yml."""
    fr = str(lang).startswith("fr")
    items = deliv_by_id(mdir)
    today = dt.date.today()
    steps = (["Maquettes lot 1", "Composants lot 1", "Maquettes lot 2", "Composants lot 2", "Spécifications"] if fr else
             ["Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components", "Specifications"])
    ok = ("done", "validated", "components_available")
    house_side = ("presented", "design_done", "partially_validated", "in_correction")

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        cands = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(cands, key=lambda x: abs((x - today).days))
    labels = {"ok": "Validé" if fr else "Validated", "house": "En attente de validation" if fr else "Awaiting validation",
              "todo": "À venir" if fr else "To come"}
    out = []
    for house, ids in spec["houses"].items():
        g = {"ok": [], "house": [], "todo": []}
        for ex in spec.get("extra", []):  # flows shown in Figma: a cell, not an action
            c = (ex.get("cells") or {}).get(house) or {}
            t = c.get("t_fr" if fr else "t", "")
            key = "ok" if c.get("tag") == "ok" else "house" if t else "todo"
            g[key].append({"t": ex.get("h_fr" if fr else "h", ""), "d": "" if key == "ok" else t.split("\n", 1)[-1] if "\n" in t else ""})
        for n, i in enumerate(ids):
            it = items.get(i)
            if not it or it.get("status") == "cancelled":
                continue
            st = it.get("status"); raw = str(it.get("revised") or it.get("due") or ""); d = as_date(raw)
            key = "ok" if st in ok else "house" if st in house_side else "todo"
            late = bool(d and d < today and key != "ok")
            if key == "ok":
                when = ""
            elif not d:
                when = "date à définir" if fr else "date to define"
            elif key == "house":
                when = (f"validation attendue le {raw}" if fr else f"validation expected {raw}")
            else:
                when = (f"attendu le {raw}" if fr else f"expected {raw}")
            if late:
                when += " (en retard)" if fr else " (late)"
            g[key].append({"t": steps[n] if n < len(steps) else it.get("name", ""), "d": when, "late": late})
        out.append({"name": (spec.get("names") or {}).get(house, house),
                    "groups": [{"key": k, "label": labels[k], "items": g[k], "empty": "Rien encore" if fr else "Nothing yet"}
                               for k in ("ok", "house", "todo")]})
    return {"houses": out}


def design_table(spec, mdir, lang):
    """spec: {"houses": {"YSL": ["D-001", "D-126", "D-002", "D-127"], ...}, "lots": {"1": "...", "2": "..."}} -> one row per
    House, one column per step (lot 1 mockups, lot 1 components, lot 2 mockups, lot 2 components). Each cell reads the
    action in deliverables.yml: its status and its date (revised, else due); a date passed on an unfinished step is flagged."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    items = deliv_by_id(mdir)
    st = {"done": ("ok", "Done", "Fait"), "in_progress": ("cours", "In progress", "En cours"), "to_do": ("afaire", "To do", "À faire"),
          "at_risk": ("risque", "At risk", "À risque"), "blocked": ("bloque", "Blocked", "Bloqué"),
          "to_present": ("afaire", "To present", "À présenter"), "presented": ("cours", "Presented", "Présenté"),
          "in_correction": ("cours", "In correction", "En correction"),
          "design_done": ("cours", "Design done", "Design fait"),
          "partially_validated": ("cours", "Partially validated", "Validé partiellement"),
          "validated": ("ok", "Validated", "Validé"), "components_available": ("ok", "Available", "Disponibles"), "cancelled": ("afaire", "Cancelled", "Annulé")}
    finished = ("done", "validated", "components_available", "cancelled")
    today = dt.date.today()

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        cands = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(cands, key=lambda x: abs((x - today).days))

    def cell(i):
        it = items.get(i)
        if not it:
            return {"t": "", "muted": True}
        p, en, fr = st.get(it.get("status"), ("cours", it.get("status", ""), it.get("status", "")))
        raw = str(it.get("revised") or it.get("due") or "")
        d = as_date(raw)
        when = raw if d else ("date à définir" if lg == "fr" else "date to define")
        late = d and d < today and it.get("status") not in finished
        comp = str(it.get("sub2", "")).lower().startswith("component")
        lab = fr if lg == "fr" else en
        if str(it.get("sub2", "")).lower().startswith("specification") and it.get("status") == "to_do":
            lab = "Pas encore présentées" if lg == "fr" else "Not presented yet"
        # say what the date is: a validation (or delivery) expected on that day, or the day it was done
        if it.get("status") in finished:
            what = (f"dans Figma depuis le {raw}" if comp else f"le {raw}") if lg == "fr" else (f"in Figma since {raw}" if comp else f"on {raw}")
        elif not d:
            what = "date à définir" if lg == "fr" else "date to define"
        elif lg == "fr":
            what = (f"attendus dans Figma le {raw}" if comp else f"validation attendue le {raw}")
        else:
            what = (f"expected in Figma on {raw}" if comp else f"validation expected on {raw}")
        base = str(it.get("due") or "")
        moved = as_date(base) and base != raw and it.get("status") not in finished  # a revised date: say it was planned earlier
        if moved:
            what += f" (initialement le {base})" if lg == "fr" else f" (initially {base})"
        txt = f"{lab}\n{what}" + ((" (en retard)" if lg == "fr" else " (late)") if late else "")
        return {"tag": "risque" if late else p, "t": txt}
    h = (["Maison", "Maquettes lot 1", "Composants lot 1", "Maquettes lot 2", "Composants lot 2"] if lg == "fr" else
         ["House", "Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components"])
    # column headers can name what the lot feeds, e.g. "Maquettes lot 1\nsprint TB201, depuis le 04/12"
    for k, v in (spec.get("headers_fr" if lg == "fr" else "headers") or {}).items():
        h[int(k)] = v
    lots = spec.get("lots_fr" if lg == "fr" else "lots", {})
    rows = []
    if lots:
        rows.append([{"t": "Contenu" if lg == "fr" else "Content", "muted": True},
                     {"t": lots.get("1", ""), "muted": True}, {"t": "", "muted": True},
                     {"t": lots.get("2", ""), "muted": True}, {"t": "", "muted": True}])
    if any(len(ids) > 4 for ids in spec["houses"].values()):  # 5th action per House: functional specifications validated
        h.append("Spécifications" if lg == "fr" else "Specifications")
        for r in rows:
            r.append({"t": spec.get("specs_note_fr" if lg == "fr" else "specs_note", ""), "muted": True})
    for house, ids in spec["houses"].items():
        rows.append([f"**{house}**"] + [cell(i) for i in ids])
    w = [.12, .22, .22, .22, .22] + [.18] * (len(h) - 5)
    # optional columns not driven by an action (flows shown in Figma, specifications...): {"h", "h_fr", "pos": "first"|"last",
    # "cells": {House: {"tag": .., "t": .., "t_fr": ..}}}
    for ex in spec.get("extra", []):
        at = 1 if ex.get("pos") == "first" else len(h)
        h.insert(at, ex.get("h_fr" if lg == "fr" else "h", ""))
        for r in rows:
            if r and isinstance(r[0], dict) and r[0].get("muted"):
                r.insert(at, {"t": ex.get("content_fr" if lg == "fr" else "content", ""), "muted": True}); continue
            house = str(r[0]).strip("*")
            c = dict(ex.get("cells", {}).get(house, {}))
            if lg == "fr" and "t_fr" in c:
                c["t"] = c["t_fr"]
            c.pop("t_fr", None)
            r.insert(at, c or {"t": "", "muted": True})
        w.insert(at, .16)
    tot = sum(w)
    cols = []
    for a, b in zip(h, w):  # "title\nsprint ..." -> the second line is highlighted under the column title
        t1, _, t2 = str(a).partition("\n")
        cols.append({"h": t1, "w": b / tot, **({"h2": t2, "hfill": "E9DFD1"} if t2 else {})})
    return {"cols": cols, "rows": rows, "compact": True}


TECH_STATUS = {"decided": ("ok", "Decided", "Acté"), "under_control": ("ok", "Under control", "Sous contrôle"),
               "in_progress": ("cours", "In progress", "En cours"), "under_discussion": ("cours", "Under discussion", "En discussion"),
               "to_define": ("cours", "To define", "À définir"), "to_do": ("afaire", "To do", "À faire"),
               "at_risk": ("risque", "At risk", "À risque"), "blocked": ("bloque", "Blocked", "Bloqué")}


def technical_table(spec, mdir, lang):
    """spec: {"page": 1, "ids": [optional subset]} -> one page of technical.yml (Domain, Topic, Status, Situation, Lever, Due). Pages are cut by
    weight (a multi-line situation counts more), so a page never overflows; declare more pages than needed, the empty
    ones are dropped from the deck."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    items = _yaml((Path(mdir) / spec.get("file", "technical.yml")).read_text(encoding="utf-8")).get("items", [])
    if spec.get("ids"):  # a meeting deck shows only the topics on its agenda, same format, in the given order
        by = {it.get("id"): it for it in items}
        items = [by[i] for i in spec["ids"] if i in by]
    cap = float(spec.get("weight", 6))  # 7 overflowed the footer when the situations run on three lines
    pages, cur, w = [], [], 0.0
    for it in items:
        txt = _tr(it, "situation", lg).replace("\\n", "\n")
        rw = 1 + txt.count("\n") / 2
        if cur and w + rw > cap:
            pages.append(cur); cur, w = [], 0.0
        cur.append(it); w += rw
    if cur:
        pages.append(cur)
    page = pages[int(spec.get("page", 1)) - 1] if int(spec.get("page", 1)) <= len(pages) else []
    if spec.get("layout") == "issues":  # one precise problem per row: topic + one-line situation, its impact, the next step
        h = (["Domaine", "Sujet", "Statut", "Impact", "Prochaine étape", "Échéance"] if lg == "fr" else
             ["Area", "Topic", "Status", "Impact", "Next step", "Due"])
        w_ = [.1, .3, .1, .21, .2, .09]
        rows = []
        for it in page:
            p, en, fr = TECH_STATUS.get(it.get("status"), ("cours", it.get("status", ""), it.get("status", "")))
            f = lambda k: _tr(it, k, lg).replace("\\n", "\n")  # noqa: E731
            # status as a coloured dot + bold text, like the design slide: no coloured block
            rows.append([{"t": f("domain"), "muted": True}, f"**{f('topic')}**\n{f('situation')}",
                         {"tag": p, "t": fr if lg == "fr" else en}, f("impact"), f("lever"), f("due")])
        return {"cols": [{"h": a, "w": b} for a, b in zip(h, w_)], "rows": rows, "group": True, "compact": True}
    h = (["Domaine", "Sujet", "Statut", "Situation", "Levier", "Échéance"] if lg == "fr" else
         ["Domain", "Topic", "Status", "Situation", "Lever", "Due"])
    w_ = [.1, .13, .1, .37, .22, .08]
    rows = []
    for it in page:
        p, en, fr = TECH_STATUS.get(it.get("status"), ("cours", it.get("status", ""), it.get("status", "")))
        f = lambda k: _tr(it, k, lg).replace("\\n", "\n")  # noqa: E731
        rows.append([{"t": f("domain"), "muted": True}, {"t": f("topic")}, {"pill": p, "t": fr if lg == "fr" else en},
                     f("situation"), f("lever"), f("due")])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w_)], "rows": rows, "group": True, "compact": True}


def rida_table(spec, mdir, lang):
    """spec: {"type": "D" | "I", "status": ["Decided"], "days": 7, "page": 1, "weight": 7, "ids": [...]} -> one page of the
    Decisions or Information tab (rida.yml), the text exactly as in the file: ID, title + description, date, owner, linked
    actions. « days »: only the lines whose date (or added date) falls in the last n days. Pages cut by weight."""
    lg = "fr" if str(lang).startswith("fr") else "en"
    items = [it for it in _yaml((Path(mdir) / "rida.yml").read_text(encoding="utf-8")).get("items", [])
             if it.get("type") == spec.get("type", "D")]
    def day(v):
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", str(v or ""))
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
    if spec.get("ids"):
        by = {it.get("id"): it for it in items}
        items = [by[i] for i in spec["ids"] if i in by]
    if spec.get("status"):
        items = [it for it in items if it.get("status") in spec["status"]]
    if spec.get("days") or spec.get("since"):  # « since »: a fixed day (dd/mm/yyyy), e.g. the previous meeting
        since = day(spec["since"]) if spec.get("since") else dt.date.today() - dt.timedelta(days=int(spec["days"]))
        items = [it for it in items if (day(it.get("date")) or day(it.get("added")) or since) >= since]
    items.sort(key=lambda it: (day(it.get("date")) or day(it.get("added")) or dt.date.max, it.get("id", "")))
    if spec.get("cards"):  # one card per line: title, description, date; « per » cards a page
        per = int(spec.get("per", 6)); n = int(spec.get("page", 1))
        page = items[(n - 1) * per:n * per]
        cards = []
        for it in page:
            d0 = str((it.get("date") if day(it.get("date")) else it.get("added", "")) or "")[:5]
            chg = d0  # the date only: the linked actions stay in the table version and the workbook
            cards.append({"t": it.get("name", ""), "d": it.get("desc", ""), "change": chg})
        return {"cards": cards, "rows": cards}
    brief = bool(spec.get("brief"))  # macro view for a steering audience: the title only, no description, no linked actions
    cap = float(spec.get("weight", 12.5))
    pages, cur, w = [], [], 0.0
    for it in items:
        rw = 1 if brief else 1 + len(str(it.get("desc", ""))) / 230
        if cur and w + rw > cap:
            pages.append(cur); cur, w = [], 0.0
        cur.append(it); w += rw
    if cur:
        pages.append(cur)
    n = int(spec.get("page", 1))
    page = pages[n - 1] if n <= len(pages) else []
    isd = spec.get("type", "D") == "D"
    if brief:
        h = (["Décision" if isd else "Information", "Date", "Porteur"] if lg == "fr" else
             ["Decision" if isd else "Information", "Date", "Owner"])
        w_ = [.66, .12, .22]
        rows = [[f"**{it.get('name', '')}**", str((it.get("date") if day(it.get("date")) else it.get("added", "")) or "")[:5],
                 it.get("owner", "")] for it in page]
        return {"cols": [{"h": a, "w": b} for a, b in zip(h, w_)], "rows": rows}
    h = (["ID", "Décision" if isd else "Information", "Date", "Porteur", "Actions liées"] if lg == "fr" else
         ["ID", "Decision" if isd else "Information", "Date", "Owner", "Linked actions"])
    w_ = [.07, .6, .09, .13, .11]
    rows = []
    for it in page:
        d0 = it.get("date") if day(it.get("date")) else it.get("added", "")
        rows.append([{"t": it.get("id", ""), "muted": True}, f"**{it.get('name', '')}**\n{it.get('desc', '')}",
                     str(d0 or "")[:5], it.get("owner", ""), {"t": it.get("linked", ""), "muted": True}])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w_)], "rows": rows, "compact": True}


def _phases_mod():
    p = Path(__file__).resolve().parents[3] / "planification" / "generators" / "phases" / "phases.py"
    spec = importlib.util.spec_from_file_location("pmf_phases", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _yaml(text):
    spec = importlib.util.spec_from_file_location("pmf_yamlmin", Path(__file__).resolve().parents[4] / "lib" / "yamlmin.py")
    ym = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ym)
    return ym.load(text)


# ── Contacts from office-templates.json ─────────────────────────────────────────────────────────
def contacts_table(spec, mdir, lang):
    """spec: {"part": 1, "per": 15} -> one page of the contacts (team, name, role), grouped by team."""
    en = str(lang).startswith("en")
    rows = json.loads((Path(mdir) / "office-templates.json").read_text(encoding="utf-8")).get("contacts", [])
    if spec.get("teams"):  # only these teams (ex. the programme contacts on their own page)
        rows = [x for x in rows if x.get("equipe") in spec["teams"]]
    if spec.get("except"):  # every team but these
        rows = [x for x in rows if x.get("equipe") not in spec["except"]]
    h = ["Team" if en else "Équipe", "Name" if en else "Nom", "Role" if en else "Rôle"]
    if spec.get("two_up") or spec.get("columns"):  # every contact on one slide: n lists side by side
        n = int(spec.get("columns", 2))
        size = (len(rows) + n - 1) // n
        parts = [rows[i * size:(i + 1) * size] for i in range(n)]

        def cellsof(lst):
            out, prev = [], None
            for x in lst:
                t = x.get("equipe", "")
                out.append([{"t": t if t != prev else "", "muted": True}, f"**{x.get('nom', '')}**", x.get("role", "")])
                prev = t
            return out
        blocks = [cellsof(p) for p in parts]
        blank = [{"t": ""}, "", ""]
        rws = [sum((b[i] if i < len(b) else blank for b in blocks), []) for i in range(size)]
        w = [x / n for x in (.2, .27, .53)]
        return {"cols": [{"h": x, "w": y} for _ in range(n) for x, y in zip(h, w)], "rows": rws, "compact": True, "dense": True}
    per, part = int(spec.get("per", 15)), int(spec.get("part", 1))
    page = rows[(part - 1) * per: part * per]
    return {"cols": [{"h": h[0], "w": .24}, {"h": h[1], "w": .26}, {"h": h[2], "w": .5}],
            "rows": [[{"t": x.get("equipe", ""), "muted": True}, f"**{x.get('nom', '')}**", x.get("role", "")] for x in page],
            "group": True, "compact": True}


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
    crit = g.get("criteria") or []
    scores = [c.get("score") for c in crit if c.get("score") not in (None, "")]
    if g.get("acte_humain"):
        return ("fait", "Passed" if en else "Franchie")
    # over ALL criteria: an unscored criterion counts as 0, so the % matches the "done / total" count.
    # Always a %, never "Not assessed" nor "blocker" (user feedback 30/11/2026).
    pct = round(100 * sum(float(x) for x in scores) / len(crit)) if crit else 0
    return ("cours" if pct else "afaire", f"{pct} %")


def _date(v):
    return dt.date.fromisoformat(str(v)).strftime("%d/%m") if v else ""


def _where(g):
    kore, d = g.get("kore", ""), _date(g.get("date"))
    return kore if (not d or d in kore) else " · ".join(x for x in (kore, d) if x)


def _crit_cell(c, en):
    sc = str(c.get("score", ""))
    if sc in ("1", "1.0"):
        return {"pill": "fait", "t": "Done" if en else "Fait"}
    if sc == "0.5":
        return {"pill": "risque", "t": "In progress" if en else "En cours"}
    if sc in ("0", "0.0"):
        return {"pill": "bloque", "t": "Missing" if en else "Manque"}
    return {"pill": "afaire", "t": "To check" if en else "À vérifier"}


def gate_slide(which, mdir, lang, owner=True, dates=True, state=True):
    """which = "all" -> overview table of every gate ; a gate id -> kind gate (criteria, state, owner).
    dates=False drops the planning column / lead date ; state=False drops the % and blocker labels."""
    en = str(lang).startswith("en")
    gates = _gates(mdir)
    if which == "all":
        rows = []
        for g in gates:
            pill, st = _gate_state(g, en)
            when = _where(g) if dates else ("To define" if en else "À définir")
            row = [{"t": g["id"].replace("gate", "Gate "), "muted": True}, f"**{g.get('name', '')}**", g.get("summary", "")]
            if dates:
                row.append(when)
            if state:
                row.append({"pill": pill, "t": st} if pill else {"t": st, "muted": True})
            rows.append(row)
        cols = [("Gate", .08), ("Name" if en else "Porte", .2), ("Content" if en else "Contenu", .34 + (0 if dates else .2) + (0 if state else .18))]
        if dates:
            cols.append(("On the planning" if en else "Sur le planning", .2))
        if state:
            cols.append(("State" if en else "État", .18))
        return {"kind": "table", "table": {"cols": [{"h": h, "w": w} for h, w in cols], "rows": rows}}
    if which.startswith("status"):  # "status:gate0,gate1" -> one page, every criterion of those gates with its state
        ids = which.split(":", 1)[1].split(",") if ":" in which else [x["id"] for x in gates]
        rows, tiles = [], []
        for g in (x for x in gates if x["id"] in ids):
            crit = g.get("criteria") or []
            done = sum(1 for c in crit if str(c.get("score", "")) in ("1", "1.0"))
            gid = g["id"].replace("gate", "Gate ")
            tiles.append({"k": gid, "v": f"{done}/{len(crit)}", "s": g.get("name", "")})
            for c in crit:  # only what is still open under the counters
                if str(c.get("score", "")) not in ("1", "1.0"):
                    rows.append([{"t": gid, "muted": True}, c.get("label", ""), _crit_cell(c, en)])
        cols = [("Gate", .16), ("Still open" if en else "Reste ouvert", .6), ("State" if en else "État", .24)]
        return {"kind": "tiles_table", "tiles": tiles,
                "table": {"cols": [{"h": h, "w": w} for h, w in cols], "rows": rows, "group": True, "compact": True}}
    g = next(x for x in gates if x["id"] == which)
    crit = g.get("criteria") or []
    done = sum(1 for c in crit if str(c.get("score", "")) in ("1", "1.0"))
    rows = []
    for c in crit:  # same checklist as the plugin's gate slide: Done / In progress / Missing / To check
        sc = str(c.get("score", ""))
        if sc in ("1", "1.0"):
            cell = {"pill": "fait", "t": "Done" if en else "Fait"}
        elif sc == "0.5":
            cell = {"pill": "risque", "t": "In progress" if en else "En cours"}
        elif sc in ("0", "0.0"):
            cell = {"pill": "bloque", "t": "Missing" if en else "Manque"}
        else:
            cell = {"pill": "afaire", "t": "To check" if en else "À vérifier"}
        ev = any(x.get("evidence") for x in crit)
        rows.append([cell, c.get("label", "")] + ([c.get("evidence", "")] if ev else [])
                    + ([{"t": c.get("owner", ""), "muted": True}] if owner else []))
    pill, st = _gate_state(g, en)
    when = _where(g) if dates else ("To define" if en else "À définir")
    lead = " · ".join(x for x in ((when if dates else ""), (st if (pill and state) else "")) if x)
    ev = any(x.get("evidence") for x in crit)  # what was done, in its own column
    cols = [{"h": "State" if en else "État", "w": .14}]
    cols.append({"h": "Criterion" if en else "Critère", "w": (.3 if ev else .64) if owner else (.36 if ev else .86)})
    if ev:
        cols.append({"h": "What was done" if en else "Ce qui a été fait", "w": .34 if owner else .5})
    if owner:
        cols.append({"h": "Owner" if en else "Porteur", "w": .22})
    return {"kind": "gate", "kpi": str(done), "of": f"/{len(crit)}", "lead": lead,
            "table": {"cols": cols, "nohead": not ev, "rows": rows}}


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
        if "--deck" in argv:  # another language version, e.g. --deck dossier.fr.json --html-out <dir>
            import html_render as H
            D.json = D.dir / argv[argv.index("--deck") + 1]
            outdir = Path(argv[argv.index("--html-out") + 1]) if "--html-out" in argv else D.dir / D.json.stem.split(".")[-1]
            outdir.mkdir(parents=True, exist_ok=True)
            h = H.render_html(D.deck(), D.mdir, outdir); print(f"ok : {h}"); return 0
        h = render_html(D.deck(), D); print(f"ok : {h}"); return 0
    if "--pptx" in argv:
        import pptx_render as R
        out = Path(argv[argv.index("--pptx") + 1])
        if "--deck" in argv:  # a focused deck (meeting support), e.g. --deck synchro-delivery.json
            D.json = D.dir / argv[argv.index("--deck") + 1]
        only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
        warns = R.render(D.deck(), D.mdir, out, only)
        print(f"ok : {out}")
        for w in warns:
            print("  attention :", w)
        return 0
    return cmd_list(D)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
