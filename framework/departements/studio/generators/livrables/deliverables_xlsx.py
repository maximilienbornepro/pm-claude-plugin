#!/usr/bin/env python3
"""Editable trackers - the SharePoint face of a mission's YAML lists (deliverables, technical follow-up).

Each workbook is meant to live on SharePoint: people change owners, due dates and statuses there
(status = drop-down list, coloured like the slides). `--pull` reads it back into the YAML source,
which feeds the slides of the project file (from_deliverables, from_technical).

    python3 deliverables_xlsx.py <mission> [--kind deliverables|technical] --out <file>.xlsx   # build
    python3 deliverables_xlsx.py <mission> [--kind deliverables|technical] --pull <file>.xlsx  # take it back

Rows are matched by ID (D-001, T-01...). A row without an ID is a new line (an ID is given);
a line whose row was deleted is removed. The French text (*_fr) stays in the YAML, not in the
workbook: when the English text of a line changes, its French twin is dropped and reported.
Needs openpyxl.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "framework" / "departements" / "studio" / "generators" / "office-templates"))
import yamlmin  # noqa: E402
import profile as prof  # noqa: E402

BLUE, RED, BLACK, SAGE, WHITE = ("2F5D8A", "FFFFFF"), ("B3261E", "FFFFFF"), ("1A1A1A", "FFFFFF"), ("C9D3C2", "1A1A1A"), ("FFFFFF", "6B6560")

KINDS = {
    "deliverables": dict(
        file="deliverables.yml", sheet="Actions", title="Actions", old_sheet="Deliverables", prefix="A-", digits=3, key="name",
        purpose="One line per action, one owner. Change the owner, the due date and the status here: "
                "the project file slides are rebuilt from this workbook.",
        subject="Project actions, one owner per line",
        # (header, field, width, centred)
        cols=[("ID", "id", 8, 1), ("Added on", "added", 13, 1), ("Area", "area", 20, 0), ("Sub-area", "sub", 16, 0), ("Line type", "kind", 18, 0),
              ("Action", "name", 80, 0), ("Owner", "owner", 22, 0),
              ("Baseline due", "due", 13, 1), ("Revised / done date", "revised", 16, 1), ("Slip (working days)", "slip", 12, 1),
              ("Status", "status", 16, 1), ("Impact", "impact", 40, 0), ("Decision", "decision", 30, 0), ("Depends on", "depends", 40, 0),
              ("Replaces", "replaces", 26, 0)],  # one line per topic since 13/12: line type in E, old action IDs in O
        bold="name", group="area", freeze="G7", fr_also=(),
        # no « Problem / Solution » under the action: what it causes goes in Impact, the way out is a decision (RIDA), linked by ID
        text=("area", "sub", "sub2", "name", "desc", "issue", "impact"),
        status=[("to_do", "To do", WHITE), ("in_progress", "In progress", BLUE), ("at_risk", "At risk", RED),
                ("blocked", "Blocked", BLACK), ("done", "Done", SAGE),
                ("to_present", "To present", WHITE), ("presented", "Presented", BLUE), ("in_correction", "In correction", BLUE), ("design_done", "Design done", BLUE),
                ("partially_validated", "Partially validated", BLUE), ("validated", "Validated", SAGE),
                ("components_available", "Components available", SAGE),
                ("components_in_correction", "Component created, in correction", BLUE),
                ("cancelled", "Cancelled", WHITE)],
        fr={"À faire": "to_do", "En cours": "in_progress", "À risque": "at_risk", "Bloqué": "blocked", "Fait": "done"},
        howto=[("Status", "Pick it in the list: To do, In progress, At risk, Blocked, Done. Colours match the slides."),
               ("Design status", "For the mock-ups of a House: To present, Presented, In correction, Partially validated, "
                                 "Validated, Components available."),
               ("Owner", "One person per line, full name. An action carried by several people is cut into steps."),
               ("Due", "A date (dd/mm) or To confirm / To define. Never guessed. Past due and not finished = late on the slides."),
               ("Sub-sub-area", "Optional: a lot, a step or what a phase contains (one item per line, Alt+Enter)."),
               ("Baseline due", "The date agreed at the start, frozen: only the project lead changes it."),
               ("Revised / done date", "The current expected date, then the real date it was done. Compare it with the baseline to see the slips."),
               ("Slip (working days)", "Computed: working days between the baseline and the revised date, weekends and public holidays left out. Red when late."),
               ("Depends on", "Optional: the action(s) this one waits for. Pick one in the list or type several, one per line."),
               ("Add a line", "Add a line with an empty ID: it gets one at the next update."),
               ("Remove a line", "Delete it."),
               ("Missing due date", "In amber: no due date although the action is under way, blocked, vaguely dated or "
                                    "follows a dated step. The note on the cell says why. Type a date (dd/mm) to clear it."),
               ("Upcoming", "The Upcoming sheet is what the weekly reads: late, due within 14 days, and the missing dates. "
                            "It is rebuilt at each update; change the dates here."),
               ("Slides", "The project file shows the upcoming actions and the missing due dates; this workbook holds them all.")]),
    "technical": dict(
        file="technical.yml", sheet="Technical follow-up", title="Technical follow-up", prefix="T-", digits=2, key="topic",
        purpose="One line per topic, grouped by domain. Change the status, the situation, the lever and the due date here: "
                "the « Technical situation » slides are rebuilt from this workbook.",
        subject="Technical follow-up of the project",
        cols=[("ID", "id", 7, 1), ("Domain", "domain", 18, 0), ("Topic", "topic", 26, 0), ("Status", "status", 17, 1),
              ("Situation", "situation", 70, 0), ("Lever", "lever", 36, 0), ("Due", "due", 13, 1)],
        bold="topic", group="domain", freeze="E7", fr_also=(),
        text=("domain", "topic", "situation", "lever", "due"),
        status=[("decided", "Decided", SAGE), ("under_control", "Under control", SAGE), ("in_progress", "In progress", BLUE),
                ("under_discussion", "Under discussion", BLUE), ("to_define", "To define", BLUE), ("to_do", "To do", WHITE),
                ("at_risk", "At risk", RED), ("blocked", "Blocked", BLACK)],
        fr={"Acté": "decided", "Sous contrôle": "under_control", "En cours": "in_progress", "En discussion": "under_discussion",
            "À définir": "to_define", "À faire": "to_do", "À risque": "at_risk", "Bloqué": "blocked"},
        howto=[("Status", "Pick it in the list: Decided, Under control, In progress, Under discussion, To define, To do, "
                          "At risk, Blocked. Colours match the slides."),
               ("Situation", "Short, one idea per line; start a line with « - » for a bullet (Alt+Enter for a new line)."),
               ("Lever", "The single next step, with who carries it."),
               ("Due", "A date (dd/mm) or To confirm. Never guessed."),
               ("Add a line", "Add a line with an empty ID, in its domain: it gets one at the next update."),
               ("Remove a line", "Delete it.")]),
}
FIRST = 7  # first data row (rows 1-5 band, row 6 header)


def fit_heights(wb, first=None):
    """Every data row tall enough for its whole text, computed with the final column widths (the ones kept from
    SharePoint): wrapped lines per cell, at about one character per width unit, 14 pt per line."""
    import math
    first = first or FIRST
    for ws in wb.worksheets:
        widths = {}
        for row in ws.iter_rows(min_row=first):
            lines = 0
            for c in row:
                if c.value is None or not isinstance(c.value, str):
                    continue
                col = c.column_letter
                if col not in widths:
                    widths[col] = ws.column_dimensions[col].width or 8.43
                per = max(4, widths[col] * 1.05)
                lines = max(lines, sum(max(1, math.ceil(len(par) / per)) for par in c.value.split("\n")))
            if lines:
                cur = ws.row_dimensions[row[0].row].height or 15
                ws.row_dimensions[row[0].row].height = max(cur if lines <= 2 else 0, 14 * lines + 12)


def keep_widths(wb, out):
    """Column widths adjusted by hand in the previous version of the workbook (ex. on SharePoint) win over the
    defaults: they are read from the file being replaced and applied to the new one, sheet by sheet."""
    out = Path(out)
    if not out.exists():
        return
    try:
        from openpyxl import load_workbook
        old = load_workbook(out)
    except Exception:
        return
    for ws in wb.worksheets:
        if ws.title not in old.sheetnames:
            continue
        for key, dim in old[ws.title].column_dimensions.items():
            if dim.width and dim.customWidth:
                ws.column_dimensions[key].width = dim.width


def people_dropdown(wb, mission, rng_cells, ws, risks=True):
    """Owner cells: a drop-down list of the owners already named in the trackers (deliverables.yml, risk owners),
    kept in a hidden « Lists » sheet. Another name stays possible (warning only)."""
    import json
    from openpyxl.worksheet.datavalidation import DataValidation
    mdir = prof.mission_dir(mission)
    skip = {"", "to confirm", "to define", "à confirmer", "à définir", "tbc"}
    names = set()
    try:
        dl = yamlmin.load((mdir / "deliverables.yml").read_text(encoding="utf-8"))
        names.update(str(n).strip() for n in dl.get("owners", []))  # the leads, even those with no line yet
        for it in dl.get("items", []):
            names.add(str(it.get("owner") or "").strip())
    except Exception:
        pass
    try:
        for r in (json.loads((mdir / "office-templates.json").read_text(encoding="utf-8")).get("risks", []) if risks else []):
            names.add(str(r.get("porteur") or "").strip())
    except Exception:
        pass
    names = sorted(n for n in names if n.lower() not in skip)
    names += ["To confirm", "To define"]
    if "Lists" in wb.sheetnames:
        ls = wb["Lists"]
    else:
        ls = wb.create_sheet("Lists")
        ls.sheet_state = "hidden"
        ls["A1"] = "People"
        for i, n in enumerate(names, 2):
            ls.cell(i, 1, n)
    dv = DataValidation(type="list", formula1=f"Lists!$A$2:$A${len(names) + 1}", allow_blank=True, showErrorMessage=True)
    dv.errorStyle = "warning"
    dv.errorTitle, dv.error = "Not in the project list", "This name is not in the project contacts. Keep it anyway?"
    ws.add_data_validation(dv)
    dv.add(rng_cells)


def about(O, wb, title, purpose, rules, freq):
    """« About » sheet, same layout as the risk register's: what the workbook is for, where it lives, the rules."""
    rows = [(None, "What this workbook is for"), ("Purpose", purpose),
            ("Where it lives", "SharePoint · 07 - STEERING / 01 - Livrables. The project file slides are built from it."),
            ("Update", "Change the cells here; the delivery manager takes the workbook back into the project file "
                       "(livrables --pull), then rebuilds the decks."),
            (None, "Rules")] + list(rules) + [
            ("Read by the tools", "Headers on row 6, data from row 7. Do not insert rows above; keep the ID of an existing line.")]
    ws = O.about_sheet(wb, title, rows, freq)
    ws.title = "About"
    frame_en(O, wb)
    return ws


def frame_en(O, wb):
    """Band, meta line, footers and About in the mission's language (like localize(), but the data rows stay as typed)."""
    if getattr(O, "LANG", "fr") != "en":
        return
    for ws in wb.worksheets:
        top = ws.max_row if ws.title == "About" else 5
        for row in ws.iter_rows(min_row=1, max_row=top):
            for c in row:
                if isinstance(c.value, str):
                    c.value = O._en_text(c.value)
        ws.oddFooter.left.text = O._en_text(ws.oddFooter.left.text or "")


def src(mission, k):
    return prof.mission_dir(mission) / KINDS[k]["file"]


def build(mission, out, kind):
    import office_templates as O
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    K = KINDS[kind]
    cols = K["cols"]
    O.configure(mission)
    items = yamlmin.load(src(mission, kind).read_text(encoding="utf-8")).get("items", [])
    label = {k: en for k, en, _ in K["status"]}
    wb = Workbook()
    ws = wb.active
    ws.title = K["sheet"]
    n = len(cols)
    O.band(ws, n, K["title"], K["purpose"], "daily", examples=False)
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = c[2]
    O.header_row(ws, 6, [c[0] for c in cols])
    last = FIRST + len(items) + 40
    for r in range(FIRST, last + 1):
        for i, c in enumerate(cols, 1):
            O.body_cell(ws.cell(r, i), center=bool(c[3]))  # same look as the risk register: centred, banded
        ws.row_dimensions[r].height = 42
    bold_col = [c[1] for c in cols].index(K["bold"]) + 1
    for j, it in enumerate(items):
        r = FIRST + j
        lines = 1
        for i, c in enumerate(cols, 1):
            v = it.get(c[1], "")
            v = str(v).replace("\\n", "\n") if v else v  # "\n" in the yml = line break in the cell
            ws.cell(r, i).value = (label.get(v, v) if c[1] == "status" else v) or None
            if c[1] == "slip":  # working days between the baseline and the revised date (weekends, Christmas, New Year, Easter Monday out)
                h, rv = (L([x[1] for x in cols].index(f) + 1) for f in ("due", "revised"))
                hol = "{46381,46388,46475}"
                ws.cell(r, i).value = (f'=IF(AND(ISNUMBER({h}{r}),ISNUMBER({rv}{r})),IF({rv}{r}>={h}{r},NETWORKDAYS({h}{r},{rv}{r},{hol})-1,'
                                       f'1-NETWORKDAYS({rv}{r},{h}{r},{hol})),"")')
                continue
            if c[1] in ("due", "revised") and v:  # dd/mm -> a real date, so that the column sorts and filters by date
                import upcoming as U
                d = U.parse_due(v, dt.date.today())
                if d:
                    ws.cell(r, i).value = dt.datetime(d.year, d.month, d.day)
                    ws.cell(r, i).number_format = "dd/mm/yyyy"
            if v:
                lines = max(lines, sum(1 + len(x) // max(8, int(c[2] * 1.1)) for x in str(v).split("\n")))
        ws.cell(r, bold_col).font = Font(name=O.SANS, size=10, bold=True, color=O.ANTHRACITE)
        ws.row_dimensions[r].height = max(42, 14 * lines + 10)
    sc = L([c[1] for c in cols].index("status") + 1)
    st = f"{sc}{FIRST}:{sc}{last}"
    dv = DataValidation(type="list", formula1='"' + ",".join(en for _, en, _ in K["status"]) + '"', allow_blank=True)
    dv.error, dv.errorTitle, dv.promptTitle = "Pick a status from the list.", "Unknown status", "Status"
    ws.add_data_validation(dv)
    dv.add(st)
    if "depends" in [c[1] for c in cols]:  # dropdown of the deliverable names, free text allowed (several, one per line)
        dc, nc = (L([c[1] for c in cols].index(f) + 1) for f in ("depends", "name"))
        dd = DataValidation(type="list", formula1=f"${nc}${FIRST}:${nc}${last}", allow_blank=True, showErrorMessage=False)
        dd.promptTitle, dd.prompt = "Depends on", "Pick the action this one waits for, or type several (one per line)."
        ws.add_data_validation(dd)
        dd.add(f"{dc}{FIRST}:{dc}{last}")
    if "owner" in [c[1] for c in cols]:
        oc = L([c[1] for c in cols].index("owner") + 1)
        people_dropdown(wb, mission, f"{oc}{FIRST}:{oc}{last}", ws, risks=kind != "deliverables")
    for k, en, (bg, fg) in K["status"]:
        ws.conditional_formatting.add(st, CellIsRule(operator="equal", formula=[f'"{en}"'],
                                                     fill=PatternFill("solid", start_color=bg, end_color=bg),
                                                     font=Font(name=O.SANS, color=fg, bold=True)))
    if kind == "deliverables":
        missing_dates(O, ws, items, cols)
        flags(O, ws, items, cols)
    O.zebra(ws, f"A{FIRST}:{L(n)}{last}", FIRST)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    O.finish(ws, n, K["freeze"], print_rows="6:6")
    if kind == "deliverables":
        upcoming_sheet(O, wb, items)
    about(O, wb, K["title"], K["purpose"], K["howto"], "daily")
    O.props(wb, K["title"], K["subject"])
    keep_widths(wb, out)
    fit_heights(wb)
    wb.save(out)
    print(f"{len(items)} lines -> {out}")


AMBER = ("F6D58E", "1A1A1A")  # a due date that is missing although it should be there


PROPOSED = ("CFE2F3", "1A1A1A")   # due date proposed by the delivery manager, to confirm by the owner
REQUESTED = ("F4D7E6", "1A1A1A")  # line changed at someone's request (changed_by)


def flags(O, ws, items, cols):
    """Proposed due dates in blue with a note; lines changed at someone's request tinted in that person's colour."""
    from openpyxl.comments import Comment
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter as L
    dc = [x[1] for x in cols].index("due") + 1
    # conditional rules added before the zebra banding, so that they win over it (the status pills still win)
    paint = lambda ref, c: ws.conditional_formatting.add(ref, FormulaRule(  # noqa: E731
        formula=["TRUE"], stopIfTrue=True, fill=PatternFill("solid", start_color=c[0], end_color=c[0])))
    for j, it in enumerate(items):
        r = FIRST + j
        if it.get("due_proposed"):
            paint(f"{L(dc)}{r}", PROPOSED)
            ws.cell(r, dc).comment = Comment("Proposed due date, to confirm by the owner.", "KORE")
        if it.get("changed_by"):
            paint(f"A{r}:{L(len(cols))}{r}", REQUESTED)
        if it.get("changed_by"):
            ws.cell(r, 1).comment = Comment(f"Changed at the request of {it['changed_by']}.", "KORE")


def missing_dates(O, ws, items, cols):
    """Due cell in amber, with the reason as a cell note, for each deliverable that has no real due date although it
    should have one (upcoming.should_date). The colour goes away by itself once a dd/mm date is typed in."""
    import upcoming as U
    from openpyxl.comments import Comment
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    c = U.classify(items, horizon=14, lg="en")
    flagged = {id(it): why for why, it, _ in c["to_date"]}
    dc = L([x[1] for x in cols].index("due") + 1)
    for j, it in enumerate(items):
        why = flagged.get(id(it))
        if not why:
            continue
        ref = f"{dc}{FIRST + j}"
        ws.conditional_formatting.add(ref, FormulaRule(formula=[f'ISTEXT({ref})'], stopIfTrue=True,
                                                       fill=PatternFill("solid", start_color=AMBER[0], end_color=AMBER[0]),
                                                       font=Font(name=O.SANS, color=AMBER[1], bold=True)))
        ws[ref].comment = Comment(f"Due date missing: {why}.", "KORE")


def upcoming_sheet(O, wb, items, horizon=14):
    """« Upcoming » sheet: what the weekly reads. Late, due within the horizon, then the deliverables with no due date
    that should have one. Rebuilt at every update (a snapshot: change the dates in the Actions sheet)."""
    import upcoming as U
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    c = U.classify(items, horizon=horizon, lg="en")
    cols = [("Group", 22, 0), ("ID", 8, 1), ("Deliverable", 50, 0), ("Owner", 22, 0), ("Due", 12, 1), ("Status", 16, 1),
            ("Why it should have a due date", 48, 0)]
    ws = wb.create_sheet("Upcoming", 1)
    ws.sheet_properties.tabColor = "2F5D8A"
    O.band(ws, len(cols), f"Deliverables due by {c['end']:%d/%m}",
           f"Snapshot of {c['today']:%d/%m}: late, due within {horizon} days, and the deliverables with no due date that "
           "should have one (in amber). Change the dates in the Actions sheet: this one is rebuilt at each update.",
           "weekly", examples=False)
    for i, (_, w, _) in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = w
    O.header_row(ws, 6, [h for h, _, _ in cols])
    st = {k: en for k, (en, _) in U.STATUS.items()}
    rows = [("Late", it, f"{d:%d/%m}", "") for d, it in c["late"]] \
        + [(f"Due by {c['end']:%d/%m}", it, f"{d:%d/%m}", "") for d, it in c["soon"]] \
        + [("No due date, first" if near else "No due date, later", it, str(it.get("due", "")), why)
           for why, it, near in sorted(c["to_date"], key=lambda r: not r[2])]
    r = FIRST - 1
    for r, (grp, it, due, why) in enumerate(rows, FIRST):
        vals = [grp, it.get("id"), U.label(it, "en"), it.get("owner", ""), due, st.get(it.get("status"), it.get("status")), why]
        for i, v in enumerate(vals, 1):
            O.body_cell(ws.cell(r, i), center=bool(cols[i - 1][2]))
            ws.cell(r, i).value = v or None
        ws.cell(r, 3).font = Font(name=O.SANS, size=10, bold=True, color=O.ANTHRACITE)
        if why:
            ws.cell(r, 5).fill = PatternFill("solid", start_color=AMBER[0], end_color=AMBER[0])
        if grp == "Late":
            ws.cell(r, 5).font = Font(name=O.SANS, size=10, bold=True, color="B3261E")
        ws.row_dimensions[r].height = 32 if len(U.label(it, "en")) < 60 and len(why) < 60 else 44
    r += 1
    ws.cell(r, 1).value = (f"{len(c['later'])} other deliverables come later"
                           + (f", next due date {c['next']:%d/%m}" if c["next"] else "") + ": see the Actions sheet.")
    ws.cell(r, 1).font = Font(name=O.SANS, size=9, italic=True, color="6B6560")
    O.zebra(ws, f"A{FIRST}:{L(len(cols))}{r - 1}", FIRST)
    O.finish(ws, len(cols), None, print_rows="6:6")
    ws.sheet_properties.tabColor = "2F5D8A"


def _q(v):  # yamlmin keeps the text between the quotes as is: line breaks are written "\n", double quotes become single ones
    return '"' + str(v).replace("\r", "").replace("\n", "\\n").replace('"', "'") + '"'


def pull(mission, path, kind):
    from openpyxl import load_workbook
    K = KINDS[kind]
    cols = K["cols"]
    wb = load_workbook(path, data_only=True)
    ws = wb[K["sheet"]] if K["sheet"] in wb.sheetnames else wb[K.get("old_sheet", K["sheet"])]  # renamed tab: older files still read
    back = {en.lower(): k for k, en, _ in K["status"]} | {fr.lower(): k for fr, k in K["fr"].items()} \
        | {k: k for k, _, _ in K["status"]}
    rows = []
    for r in ws.iter_rows(min_row=FIRST, values_only=True):
        rec = {c[1]: ("" if v is None else v.strftime("%d/%m") if hasattr(v, "strftime") else str(v).strip())
               for c, v in zip(cols, list(r) + [None] * len(cols))}  # a real date comes back as dd/mm; a column missing = empty
        if not rec[K["key"]]:
            continue
        rec.setdefault("issue", "")
        if "desc" in K["text"] and "desc" not in [c[1] for c in cols]:  # title and description share one cell: first line = title
            t_, _, d_ = rec[K["key"]].partition("\n")
            d_, pb_ = (re.split(r"(?:^|\n)\s*(?:Problem and solution|Problem):", d_, maxsplit=1) + [""])[:2]  # « Problem: … / Solution: … » under the description
            rec[K["key"]], rec["desc"], rec["issue"] = t_.strip(), d_.strip(), pb_.strip()
        if rec.get("decision"):  # the Decision cell shows « D-xxx - title » (link to the Decisions tab): keep the ID
            rec["decision"] = rec["decision"].split(" - ")[0].strip()
        rec["_label"] = rec["status"]  # a line with its own steps keeps the label picked in its list
        rec["status"] = back.get(rec["status"].lower(), K["status"][0][0])
        rows.append(rec)
    if not rows:
        sys.exit("no line found in the workbook: nothing taken back")
    p = src(mission, kind)
    text = p.read_text(encoding="utf-8")
    old = yamlmin.load(text).get("items", [])
    prev = {x.get("id"): x for x in old}
    stale, frozen = [], []
    PLACEHOLDER = {"", "to define", "to confirm", "tbc", "à définir", "à confirmer"}
    for x in rows:
        o = prev.get(x["id"], {})
        # the baseline due date is frozen once set: a new date goes into « Revised / done date », never into Baseline due
        if "due" in x and "revised" in [c[1] for c in cols] and o:
            od = str(o.get("due", "") or "")
            if od.strip().lower() not in PLACEHOLDER and x["due"] != od:
                if not x.get("revised"):
                    x["revised"] = x["due"]
                frozen.append(f"{x['id']} ({x['due']} kept out of the baseline {od})")
                x["due"] = od
        for f in K["text"]:
            if f not in x:  # a column no longer in the workbook (impact, decision): nothing to take back
                continue
            same = str(o.get(f, "") or "").replace("\\n", "\n") == x[f]
            x[f + "_fr"] = str(o.get(f + "_fr", "") or "") if same else ""
            if not same and o.get(f + "_fr"):
                stale.append(f"{x['id']} {f}")
    pat = re.compile(re.escape(K["prefix"]) + r"\d+")
    used = {int(x["id"][len(K["prefix"]):]) for x in rows if pat.fullmatch(x["id"])}
    nxt = max(used or {0}) + 1
    head = text.split("\nitems:")[0] + "\nitems:\n"
    names_ = [c[1] for c in cols] + [x for x in ("desc", "issue") if x in K["text"] and x not in [c[1] for c in cols]]
    fields = ["id"] + [f for c in names_ if c not in ("id", "status", "slip") for f in
                       ((c, c + "_fr") if c in K["text"] else (c,))]
    out, grp = [], None
    for x in rows:
        if not pat.fullmatch(x["id"]):
            x["id"] = f"{K['prefix']}{nxt:0{K['digits']}d}"
            nxt += 1
        if x[K["group"]] != grp:
            grp = x[K["group"]]
            out.append(f"  # {grp}")
        o = prev.get(x["id"], {})
        extra = ""  # flags kept from the yml: a proposed date stays flagged until its value changes; who asked for a change
        if o.get("due_proposed") and str(o.get("due", "")) == x.get("due", ""):
            extra += ", due_proposed: true"
        if o.get("changed_by"):
            extra += f", changed_by: {_q(str(o['changed_by']))}"
        keep = [f for f in fields if f not in ("added", "depends", "revised", "issue", "issue_fr", "impact", "impact_fr", "decision", "decision_fr", "kind", "replaces") or x.get(f)]  # optional columns: written only when filled
        steps = o.get("steps") or []
        if steps:  # one line per topic: its list of statuses is kept, the status is the label picked in it
            lab = x["_label"] if x["_label"] in steps else str(o.get("status", steps[0]))
            if x["_label"] not in steps:
                print(f"{x['id']}: status « {x['_label']} » not in the list of the line, kept « {lab} »")
            st_ = "steps: [" + ", ".join(_q(v) for v in steps) + f"], status: {_q(lab)}"
        else:
            st_ = f"status: {x['status']}"
        out.append("  - { " + ", ".join(f"{f}: {_q(x[f])}" for f in keep if f in x) + f", {st_}{extra} }}")
    new = head + "\n".join(out) + "\n"
    if new != text:
        p.write_text(new, encoding="utf-8")
    if frozen:
        print("Baseline due dates are frozen, change kept out (put it in « Revised / done date »): " + ", ".join(frozen))
    if stale:
        print("French text to rewrite (English changed in the workbook): " + ", ".join(stale))
    print(f"{len(rows)} lines taken back into {p.name} (before: {len(old)})")


# ---------------------------------------------------------------- planning (planning.json, same look, with a week grid)
PLAN_COLS = [("ID", "id", 7, 1), ("Lane", "lane", 20, 0), ("Line", "line", 24, 0), ("Item", "label", 46, 0),
             ("Type", "type", 11, 1), ("Start", "start", 11, 1), ("End", "end", 11, 1), ("Owner", "owner", 16, 0),
             ("Environment", "env", 13, 1), ("Note", "note", 26, 0)]
PLAN_TYPES = {"bar": "Bar", "milestone": "Milestone", "note": "Note", "span": "Span"}


def _plan_items(data):
    """(lane, line name, item) in display order; gives an ID to the items that have none (saved by the caller)."""
    n = max([int(it["id"][2:]) for ln in data["lanes"] for r in ln["rows"] for it in r
             if re.fullmatch(r"P-\d+", str(it.get("id", "")))] or [0])
    out, changed = [], False
    for ln in data["lanes"]:
        for r in ln["rows"]:
            line = (r[0].get("row") or r[0].get("label", "")) if r else ""
            for it in r:
                if not re.fullmatch(r"P-\d+", str(it.get("id", ""))):
                    n += 1
                    it["id"] = f"P-{n:03d}"
                    changed = True
                out.append((ln["name"], line, it))
    return out, changed


def build_planning(mission, out):
    import datetime as dt
    import json
    import office_templates as O
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule, CellIsRule
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    O.configure(mission)
    pj = prof.mission_dir(mission) / "planning.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    rows, changed = _plan_items(data)
    if changed:
        pj.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    start = dt.date.fromisoformat(str(data["start"]))
    start -= dt.timedelta(days=start.weekday())  # grid starts on a Monday
    days = int(data.get("weeks", 20)) * 7
    wb = Workbook()
    ws = wb.active
    ws.title = "Planning"
    n = len(PLAN_COLS)
    total = n + days
    O.band(ws, n, "Planning", "One line per bar, milestone or note of the Gantt. Change the dates here: the planning slides "
                              "are rebuilt from this workbook. The day grid on the right follows the dates.", "weekly", examples=False)
    for i, c in enumerate(PLAN_COLS, 1):
        ws.column_dimensions[L(i)].width = c[2]
    O.header_row(ws, 6, [c[0] for c in PLAN_COLS])
    ws.row_dimensions[5].height = 18
    month_start = None
    for d in range(days):  # day grid: month on row 5, day number on row 6
        day = start + dt.timedelta(days=d)
        col = n + 1 + d
        c = ws.cell(6, col, day)
        c.number_format = "d"
        we = day.weekday() >= 5
        c.fill = PatternFill("solid", start_color="6B6560" if we else O.NOIR, end_color="6B6560" if we else O.NOIR)
        c.font = Font(name=O.SANS, size=7, bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[L(col)].width = 2.6
        if day.day == 1 or d == 0:
            if month_start is not None and col - 1 > month_start:
                ws.merge_cells(start_row=5, start_column=month_start, end_row=5, end_column=col - 1)
            month_start = col
            m = ws.cell(5, col, day)
            m.number_format = "mmm yyyy"
            m.font = Font(name=O.SANS, size=8, bold=True, color=O.NOIR)
            m.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    if month_start is not None and n + days > month_start:
        ws.merge_cells(start_row=5, start_column=month_start, end_row=5, end_column=n + days)
    last = FIRST + len(rows) + 40
    thin = Side(style="thin", color="E3DCD1")
    for r in range(FIRST, last + 1):
        for i, c in enumerate(PLAN_COLS, 1):
            O.body_cell(ws.cell(r, i), center=bool(c[3]))
        ws.row_dimensions[r].height = 30
        for d in range(days):
            day = start + dt.timedelta(days=d)
            ws.cell(r, n + 1 + d).border = Border(left=thin if day.weekday() == 0 else None, bottom=thin)
    for j, (lane, line, it) in enumerate(rows):
        r = FIRST + j
        d0 = it.get("start") or it.get("date")
        d1 = it.get("end") or it.get("date")
        vals = {"id": it["id"], "lane": lane, "line": line, "label": it.get("label", ""),
                "type": PLAN_TYPES.get(it.get("type"), it.get("type", "")),
                "start": dt.date.fromisoformat(str(d0)) if d0 else None, "end": dt.date.fromisoformat(str(d1)) if d1 else None,
                "owner": it.get("owner", ""), "env": it.get("env", ""), "note": it.get("note", "")}
        for i, c in enumerate(PLAN_COLS, 1):
            cell = ws.cell(r, i, vals[c[1]] or None)
            if c[1] in ("start", "end"):
                cell.number_format = "dd/mm/yy"
        ws.cell(r, 4).font = Font(name=O.SANS, size=10, bold=True, color=O.ANTHRACITE)
        ws.row_dimensions[r].height = max(30, 14 * (1 + len(vals["label"]) // 48) + 10)
    g0, g1 = L(n + 1), L(n + days)
    grid = f"{g0}{FIRST}:{g1}{last}"
    day_ref = f"{g0}$6"
    ws.conditional_formatting.add(grid, FormulaRule(  # milestone: a gold day
        formula=[f'AND($E{FIRST}="Milestone",$F{FIRST}={day_ref})'],
        fill=PatternFill("solid", start_color="B08D57", end_color="B08D57"), stopIfTrue=True))
    ws.conditional_formatting.add(grid, FormulaRule(  # bar: dark over the days it covers
        formula=[f'AND($E{FIRST}="Bar",$F{FIRST}<={day_ref},$G{FIRST}>={day_ref})'],
        fill=PatternFill("solid", start_color="2B2B2B", end_color="2B2B2B"), stopIfTrue=True))
    ws.conditional_formatting.add(grid, FormulaRule(  # weekends: light grey
        formula=[f"WEEKDAY({day_ref},2)>5"], fill=PatternFill("solid", start_color="EEEAE3", end_color="EEEAE3")))
    O.zebra(ws, f"A{FIRST}:{L(n)}{last}", FIRST)
    people_dropdown(wb, mission, f"H{FIRST}:H{last}", ws)
    dv = DataValidation(type="list", formula1='"Bar,Milestone,Note"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"E{FIRST}:E{last}")
    dd = DataValidation(type="date", operator="greaterThan", formula1="DATE(2020,1,1)", allow_blank=True)
    dd.error, dd.errorTitle = "Type a date (dd/mm/yyyy).", "Date expected"
    ws.add_data_validation(dd)
    dd.add(f"F{FIRST}:G{last}")
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    O.finish(ws, total, "E7", print_rows="5:6")
    howto = [("Dates", "Start and End are real dates (dd/mm/yyyy), to the day. A milestone only needs its Start. The day grid recolours itself (dark: bar, gold: milestone, grey: weekend)."),
             ("Type", "Bar, Milestone or Note (pick it in the list)."),
             ("Lane and Line", "Where the item sits in the Gantt. Keep them as they are for an existing line."),
             ("Add an item", "Add a line with an empty ID and its Lane: it gets an ID and its own line in that lane at the next update."),
             ("Remove an item", "Delete its line."),
             ("Update of the slides", "The delivery manager takes this workbook back into the project file "
                                      "(livrables --pull), then rebuilds the decks.")]
    about(O, wb, "Planning", "One line per bar, milestone or note of the Gantt, with a day grid that follows the dates.", howto, "weekly")
    O.props(wb, "Planning", "Project planning, one line per Gantt item")
    keep_widths(wb, out)
    fit_heights(wb)
    wb.save(out)
    print(f"{len(rows)} planning items -> {out}")


def pull_planning(mission, path):
    import datetime as dt
    import json
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["Planning"]
    pj = prof.mission_dir(mission) / "planning.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    items, _ = _plan_items(data)
    by_id = {it["id"]: (lane, it) for lane, _, it in items}
    back_type = {v.lower(): k for k, v in PLAN_TYPES.items()}
    seen, new, changed, stale = set(), [], 0, []

    def iso(v):
        if isinstance(v, dt.datetime):
            return v.date().isoformat()
        if isinstance(v, dt.date):
            return v.isoformat()
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", str(v or "").strip())
        if m:
            y = int(m.group(3)); y += 2000 if y < 100 else 0
            return dt.date(y, int(m.group(2)), int(m.group(1))).isoformat()
        return ""
    for r in ws.iter_rows(min_row=FIRST, max_col=len(PLAN_COLS), values_only=True):
        rec = dict(zip([c[1] for c in PLAN_COLS], r))
        if not (rec["label"] or "").strip():
            continue
        t = back_type.get(str(rec["type"] or "").strip().lower(), "bar")
        a, b = iso(rec["start"]), iso(rec["end"]) or iso(rec["start"])
        upd = {"type": t, "label": str(rec["label"]).strip(), "owner": str(rec["owner"] or "").strip(),
               "env": str(rec["env"] or "").strip(), "note": str(rec["note"] or "").strip()}
        upd.update({"date": a} if t != "bar" else {"start": a, "end": b})
        rid = str(rec["id"] or "").strip()
        if rid in by_id:
            seen.add(rid)
            it = by_id[rid][1]
            before = json.dumps(it, sort_keys=True)
            if upd["label"] != it.get("label") and it.get("label_fr"):
                it.pop("label_fr"); stale.append(rid)
            for k in ("date", "start", "end"):
                if k not in upd:
                    it.pop(k, None)
            for k, v in upd.items():
                if v:
                    it[k] = v
                elif k in ("owner", "env", "note"):
                    it.pop(k, None)
            changed += json.dumps(it, sort_keys=True) != before
        else:
            new.append((str(rec["lane"] or "").strip(), str(rec["line"] or "").strip(), {k: v for k, v in upd.items() if v}))
    removed = [i for i in by_id if i not in seen]
    for ln in data["lanes"]:
        ln["rows"] = [[it for it in r if it.get("id") not in removed] for r in ln["rows"]]
        ln["rows"] = [r for r in ln["rows"] if r]
    for lane, line, it in new:
        ln = next((x for x in data["lanes"] if x["name"] == lane), None)
        if ln is None:
            ln = {"name": lane or "New", "rows": []}
            data["lanes"].append(ln)
        if line:
            it["row"] = line
        ln["rows"].append([it])
    _plan_items(data)  # IDs for the new items
    pj.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if stale:
        print("French label to rewrite (English changed in the workbook): " + ", ".join(stale))
    print(f"planning.json: {changed} updated, {len(new)} added, {len(removed)} removed")


# ---------------------------------------------------------------- risks (office-templates.json « risks », register look)
RISK_COLS = [("ID", "id", 8, 1), ("Category", "categorie", 15, 0), ("Risk", "risque", 42, 0), ("Likelihood", "probabilite", 13, 1),
             ("Impact", "impact", 12, 1), ("Mitigation", "mitigation", 44, 0),
             ("Detail", "detail", 60, 0), ("Owner", "porteur", 20, 0), ("Status", "statut", 13, 1),
             ("Due date", "echeance", 13, 1), ("Last review", "revue", 13, 1)]
RISK_TEXT = ("risque", "mitigation", "detail")
RISK_STATUS = ["Open", "In progress", "Under control", "Closed"]


def _risk_sheet(O, ws, title, purpose, risks, first=FIRST):
    import datetime as dt
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter as L
    n = len(RISK_COLS)
    O.band(ws, n, title, purpose, "at each topics review", examples=False)
    for i, c in enumerate(RISK_COLS, 1):
        ws.column_dimensions[L(i)].width = c[2]
    O.header_row(ws, 6, [c[0] for c in RISK_COLS])
    last = first + len(risks) + 30
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 42
        for i, c in enumerate(RISK_COLS, 1):
            O.body_cell(ws.cell(r, i), center=bool(c[3]))
        for c in (10, 11):
            ws.cell(r, c).number_format = "dd/mm/yyyy"
    for j, x in enumerate(risks):
        r = first + j
        lines = 1
        for i, c in enumerate(RISK_COLS, 1):
            if c[1] == "crit":
                continue
            v = x.get(c[1], "")
            if c[1] in ("echeance", "revue") and v:
                try:
                    v = dt.date.fromisoformat(str(v))
                except ValueError:
                    pass
            ws.cell(r, i).value = v or None
            if isinstance(v, str) and v:
                lines = max(lines, 1 + len(v) // max(8, int(c[2] * 1.05)))
        ws.cell(r, 3).font = Font(name=O.SANS, size=10, bold=True, color=O.ANTHRACITE)
        ws.row_dimensions[r].height = max(42, 14 * lines + 10)
    O.level_colors(ws, f"D{first}:E{last}", "High", "Medium", "Low")
    O.dropdown(ws, f"D{first}:E{last}", ["Low", "Medium", "High"])
    O.dropdown(ws, f"I{first}:I{last}", RISK_STATUS)
    people_dropdown(ws.parent, MISSION_FOR_PEOPLE[0], f"H{first}:H{last}", ws)
    O.zebra(ws, f"A{first}:{L(n)}{last}", first)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    O.finish(ws, n, "D7", print_rows="6:6")
    return last


MISSION_FOR_PEOPLE = [""]


def build_risks(mission, out):
    import json
    MISSION_FOR_PEOPLE[0] = mission
    import office_templates as O
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Side, Font
    O.configure(mission)
    risks = json.loads((prof.mission_dir(mission) / "office-templates.json").read_text(encoding="utf-8")).get("risks", [])
    lv = {"Low": 1, "Medium": 2, "High": 3}
    opened = sorted([x for x in risks if x.get("statut") != "Closed"],
                    key=lambda x: (-lv.get(x.get("probabilite"), 2) * lv.get(x.get("impact"), 2), x["id"]))
    closed = [x for x in risks if x.get("statut") == "Closed"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    last = _risk_sheet(O, ws, "Risk register", "Open risks, with their likelihood, impact, mitigation and owner. "
                                                "The risk slides of the project file are rebuilt from this workbook.", opened)
    cs = wb.create_sheet("Closed")
    _risk_sheet(O, cs, "Closed risks", "Risks closed or merged into another one. Set a risk back to Open to move it "
                                        "to the register at the next update.", closed)
    cs.sheet_properties.tabColor = "A39E96"
    hm = wb.create_sheet("Matrix")  # open risks by likelihood and impact (formulas: follows the register)
    O.band(hm, 6, "Risk matrix", "Number of open risks by likelihood and impact.", "automatic", examples=False)
    for col, w in zip("ABCDEF", (22, 18, 18, 18, 4, 30)):
        hm.column_dimensions[col].width = w
    hm["A7"] = "Likelihood  ↓   /   Impact  →"
    hm["A7"].font = O.font(9, bold=True, color=O.GRIS)
    levels = ["Low", "Medium", "High"]
    for j, imp in enumerate(levels):
        c = hm.cell(7, 2 + j, imp)
        c.fill, c.font, c.alignment = O.fill(O.NOIR), O.font(10, True, O.BLANC), O.CENTER
    hm.row_dimensions[7].height = 26
    white = Side(style="medium", color=O.BLANC)
    for i, prob in enumerate(reversed(levels)):
        r = 8 + i
        hm.row_dimensions[r].height = 58
        c = hm.cell(r, 1, prob)
        c.fill, c.font, c.alignment = O.fill(O.NOIR), O.font(10, True, O.BLANC), O.CENTER
        for j, imp in enumerate(levels):
            score = (3 - i) * (j + 1)
            bg, fg = O.HAUT if score >= 6 else O.MOYEN if score >= 3 else O.BAS
            cell = hm.cell(r, 2 + j, f'=COUNTIFS(Register!$D$7:$D${last},"{prob}",Register!$E$7:$E${last},"{imp}")')
            cell.fill, cell.font, cell.alignment = O.fill(bg), Font(name=O.SERIF, size=24, color=fg), O.CENTER
            cell.border = Border(left=white, right=white, top=white, bottom=white)
    hm["A12"] = "Red: high likelihood and impact; sand: medium; green: low."
    hm["A12"].font = O.font(9, color=O.GRIS, italic=True)
    hm.merge_cells("A12:F12")
    O.finish(hm, 6, "A6", landscape=True)
    about(O, wb, "Risk register", "List the project risks, rate them and follow their mitigation until closure.", [
        ("Likelihood", "Low: unlikely on the project · Medium: plausible · High: expected without action."),
        ("Impact", "Low: no effect on milestones · Medium: moves an internal milestone · High: hits a client milestone, the budget or security."),
        ("Mitigation", "How the risk is lifted, in one short sentence. The context goes in Detail."),
        ("Status", "Open, In progress, Under control or Closed. A closed risk moves to the Closed tab at the next update."),
        ("Add a risk", "Add a line with an empty ID: it gets the next R- number.")], "at each topics review")
    O.props(wb, "Risk register", "Project risks")
    keep_widths(wb, out)
    fit_heights(wb)
    wb.save(out)
    print(f"{len(opened)} open and {len(closed)} closed risks -> {out}")


def pull_risks(mission, path):
    import datetime as dt
    import json
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    pj = prof.mission_dir(mission) / "office-templates.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    old = data.get("risks", [])
    prev = {x["id"]: x for x in old}
    rows, stale = [], []

    def d(v):
        if isinstance(v, dt.datetime):
            return v.date().isoformat()
        if isinstance(v, dt.date):
            return v.isoformat()
        return str(v or "").strip()
    for sheet in ("Register", "Closed"):
        if sheet not in wb.sheetnames:
            continue
        for r in wb[sheet].iter_rows(min_row=FIRST, max_col=len(RISK_COLS), values_only=True):
            rec = {c[1]: v for c, v in zip(RISK_COLS, r)}
            if not str(rec.get("risque") or "").strip():
                continue
            x = {k: (d(v) if k in ("echeance", "revue") else str(v or "").strip()) for k, v in rec.items() if k != "crit"}
            o = prev.get(x["id"], {})
            for f in RISK_TEXT:
                same = str(o.get(f, "") or "") == x[f]
                if o.get(f + "_fr") and same:
                    x[f + "_fr"] = o[f + "_fr"]
                elif o.get(f + "_fr"):
                    stale.append(f"{x['id']} {f}")
            rows.append(x)
    if not rows:
        sys.exit("no risk found in the workbook: nothing taken back")
    nxt = max([int(x["id"][2:]) for x in rows if re.fullmatch(r"R-\d+", x["id"])] or [0]) + 1
    for x in rows:
        if not re.fullmatch(r"R-\d+", x["id"]):
            x["id"] = f"R-{nxt:02d}"
            nxt += 1
    order = ["id", "categorie", "risque", "probabilite", "impact", "porteur", "statut", "echeance", "revue", "detail",
             "risque_fr", "detail_fr", "mitigation", "mitigation_fr"]
    rows = [{k: x[k] for k in order if k in x and (x[k] or k in prev.get(x["id"], {}))}
            for x in sorted(rows, key=lambda x: int(x["id"][2:]))]
    for x in rows:  # an empty cell stays as the source had it (null or absent)
        for k in list(x):
            if x[k] == "" and k in prev.get(x["id"], {}) and prev[x["id"]][k] is None:
                x[k] = None
    old_cmp = [{k: v for k, v in x.items() if k in order} for x in old]
    if rows != old_cmp:
        data["risks"] = rows
        pj.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if stale:
        print("French text to rewrite (English changed in the workbook): " + ", ".join(stale))
    print(f"{len(rows)} risks taken back into office-templates.json (before: {len(old)})")


# ---------------------------------------------------------------- RIDA (risks, information, decisions, actions in the actions file)
RIDA_D_COLS = [("ID", "id", 9, 1), ("Added on", "added", 12, 1), ("Area", "area", 20, 0), ("Sub-area", "sub", 18, 0),
               ("Decision", "name", 62, 0), ("Owner", "owner", 20, 0), ("Status", "status", 12, 1),
               ("Status date", "status_date", 12, 1), ("Due date", "due", 12, 1),
               ("Impact", "impact", 36, 0), ("Linked actions", "linked", 46, 0)]  # no Source column (user, 08/12)
RIDA_I_COLS = [c for c in RIDA_D_COLS if c[1] not in ("impact", "due")]
RIDA_I_COLS[4] = ("Information", "name", 62, 0)
RIDA_D_STATUS = [("Open", BLUE), ("In discussion", ("CFE2F3", "1A1A1A")), ("Decided", BLACK), ("Postponed", ("EFE4CF", "6B4F18")),
                 ("Cancelled", ("C9C2BA", "1A1A1A"))]
RIDA_I_STATUS = [("New", ("CFE2F3", "1A1A1A")), ("Presented", SAGE), ("Shared", BLUE), ("Archived", ("C9C2BA", "1A1A1A"))]


def _rida_date(v):
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v or "").strip())
    return dt.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else (v or None)


def _rida_sheet(O, ws, title, purpose, items, cols, statuses):
    """Decisions or Information: the actions-file look; the subject in bold with its detail under it, in one cell."""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    n = len(cols)
    O.band(ws, n, title, purpose, "at each project meeting", examples=False)
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = c[2]
    O.header_row(ws, 6, [c[0] for c in cols])
    last = FIRST + len(items) + 40
    keys = [c[1] for c in cols]
    for r in range(FIRST, last + 1):
        for i, c in enumerate(cols, 1):
            O.body_cell(ws.cell(r, i), center=bool(c[3]))
            if c[1] in ("added", "date", "status_date", "due"):
                ws.cell(r, i).number_format = "dd/mm/yyyy"
        ws.row_dimensions[r].height = 42
    bold = InlineFont(rFont=O.SANS, sz=10, b=True, color=O.ANTHRACITE)
    plain = InlineFont(rFont=O.SANS, sz=10, color=O.ANTHRACITE)
    for j, it in enumerate(items):
        r = FIRST + j
        lines = 1
        for i, c in enumerate(cols, 1):
            v = str(it.get(c[1], "") or "").replace("\\n", "\n")
            if c[1] == "name":
                d = str(it.get("desc", "") or "").replace("\\n", "\n")
                ws.cell(r, i).value = CellRichText(TextBlock(bold, v), TextBlock(plain, "\n" + d)) if d else CellRichText(TextBlock(bold, v))
                v = v + "\n" + d
            elif c[1] in ("added", "date", "status_date", "due"):
                ws.cell(r, i).value = _rida_date(v)
            elif c[1] == "linked":  # filled by a formula from the Links tab (see _rida_links)
                continue
            else:
                ws.cell(r, i).value = v or None
            if v:
                lines = max(lines, sum(1 + len(x) // max(8, int(c[2] * 1.1)) for x in v.split("\n")))
        ws.row_dimensions[r].height = max(42, 14 * lines + 10)
    sc = L(keys.index("status") + 1)
    O.dropdown(ws, f"{sc}{FIRST}:{sc}{last}", [s_ for s_, _ in statuses])
    for s_, (bg, fg) in statuses:
        ws.conditional_formatting.add(f"{sc}{FIRST}:{sc}{last}", CellIsRule(operator="equal", formula=[f'"{s_}"'],
                                      fill=PatternFill("solid", start_color=bg, end_color=bg), font=Font(name=O.SANS, color=fg, bold=True)))
    oc = L(keys.index("owner") + 1)
    people_dropdown(ws.parent, MISSION_FOR_PEOPLE[0], f"{oc}{FIRST}:{oc}{last}", ws)
    O.zebra(ws, f"A{FIRST}:{L(n)}{last}", FIRST)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    O.finish(ws, n, "E7", print_rows="6:6")
    return last



def _rida_linked_formula(ws, col, first, last, idcol="B"):
    """« Linked actions »: every action linked to the line in the Links tab, with its status, one per line."""
    from openpyxl.worksheet.formula import ArrayFormula
    for r in range(first, last + 1):
        ref = f"{col}{r}"
        ws[ref] = ArrayFormula(ref, f'=IF({idcol}{r}="","",_xlfn.TEXTJOIN(CHAR(10),TRUE,'
                                    f'IFERROR(_xlfn._xlws.FILTER(Links!$C$7:$C$600,Links!$A$7:$A$600={idcol}{r}),"")))')


def _rida_links(O, wb, mission, rida_ids, links):
    """Links tab (one line per link, both cells from drop-down lists) and the hidden list of actions it reads."""
    from openpyxl.utils import get_column_letter as L
    mdir = prof.mission_dir(mission)
    acts = yamlmin.load((mdir / "deliverables.yml").read_text(encoding="utf-8")).get("items", [])
    st = {k: en for k, en, _ in KINDS["deliverables"]["status"]}
    lst = wb.create_sheet("ActionList")
    lst["A1"] = f"Actions of the actions workbook and RIDA lines, synced on {dt.date.today():%d/%m/%Y}. Do not edit: rebuilt at each sync."
    for i, h in enumerate(("ID", "Name", "Label", "Owner", "Due", "Status"), 1):
        lst.cell(2, i, h)
    rows = [(a["id"], a.get("name", ""), a.get("owner", ""), a.get("revised") or a.get("due", ""), st.get(a.get("status"), a.get("status", "")))
            for a in acts] + [(i_, n_, o_, d_, s_) for i_, n_, o_, d_, s_ in rida_ids]
    for j, (i_, n_, o_, d_, s_) in enumerate(rows):
        r = 3 + j
        for k, v in enumerate((i_, n_, f"{i_} - {n_}", o_, d_, s_), 1):
            lst.cell(r, k, v)
    lr = 2 + len(rows)
    lst.cell(2, 8, "RIDA ID")
    for j, (i_, *_r) in enumerate(rida_ids):
        lst.cell(3 + j, 8, i_)
    lst.sheet_state = "hidden"
    ws = wb.create_sheet("Links")
    cols = [("RIDA line", "rid", 14, 1), ("Linked action (pick in the list)", "act", 70, 0), ("Shown in the RIDA", "lab", 70, 0)]
    O.band(ws, 3, "Links", "One line per link between a RIDA line (decision, risk, information) and an action. Pick both in the "
                           "lists; add or delete lines freely. The « Linked actions » column of each tab follows.", "at each project meeting", examples=False)
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = c[2]
    O.header_row(ws, 6, [c[0] for c in cols])
    last = FIRST + max(len(links) + 150, 300)
    for r in range(FIRST, last + 1):
        for i, c in enumerate(cols, 1):
            O.body_cell(ws.cell(r, i), center=bool(c[3]))
        ws.row_dimensions[r].height = 20
        ws.cell(r, 3).value = (f'=IF(B{r}="","",B{r}&IFERROR("  ("&_xlfn.XLOOKUP(TRIM(LEFT(B{r},FIND(" - ",B{r}&" - ")-1)),'
                               f'ActionList!$A$3:$A${lr},ActionList!$F$3:$F${lr})&")",""))')
    labels = {r_[0]: f"{r_[0]} - {r_[1]}" for r_ in rows}
    for j, (rid, aid) in enumerate(links):
        ws.cell(FIRST + j, 1, rid)
        ws.cell(FIRST + j, 2, labels.get(aid, aid))
    from openpyxl.worksheet.datavalidation import DataValidation
    d1 = DataValidation(type="list", formula1=f"ActionList!$H$3:$H${2 + len(rida_ids)}", allow_blank=True)
    d2 = DataValidation(type="list", formula1=f"ActionList!$C$3:$C${lr}", allow_blank=True)
    for d_, rng in ((d1, f"A{FIRST}:A{last}"), (d2, f"B{FIRST}:B{last}")):
        d_.errorTitle, d_.error = "Not in the list", "Pick a line of the list."
        ws.add_data_validation(d_)
        d_.add(rng)
    O.zebra(ws, f"A{FIRST}:C{last}", FIRST)
    ws.auto_filter.ref = f"A6:C{last}"
    O.finish(ws, 3, "A7", print_rows="6:6")
    return ws

def build_rida(mission, out):
    """RIDA workbook: Dashboard, Decisions, Risks (the risk register), Information, Closed risks, Matrix, About.
    Decisions and information come from rida.yml, the risks from office-templates.json (same source as the register)."""
    import json
    MISSION_FOR_PEOPLE[0] = mission
    import office_templates as O
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side
    O.configure(mission)
    mdir = prof.mission_dir(mission)
    items = yamlmin.load((mdir / "rida.yml").read_text(encoding="utf-8")).get("items", [])
    risks = json.loads((mdir / "office-templates.json").read_text(encoding="utf-8")).get("risks", [])
    lv = {"Low": 1, "Medium": 2, "High": 3}
    opened = sorted([x for x in risks if x.get("statut") != "Closed"],
                    key=lambda x: (-lv.get(x.get("probabilite"), 0) * lv.get(x.get("impact"), 0), x["id"]))
    closed = [x for x in risks if x.get("statut") == "Closed"]
    dec = sorted([x for x in items if x.get("type") == "D"], key=lambda x: (x.get("status") != "Decided", x["id"]))
    inf = [x for x in items if x.get("type") == "I"]
    for x in dec + inf:
        closed_ = x.get("status") in ("Decided", "Noted", "Presented", "Cancelled", "Archived")
        x.setdefault("status_date", x.get("date") if closed_ else x.get("added"))
        x.setdefault("due", "" if closed_ else x.get("date"))
    wb = Workbook()
    db = wb.active
    db.title = "Dashboard"
    ds = wb.create_sheet("Decisions")
    dl = _rida_sheet(O, ds, "Decisions", "Decisions taken and decisions awaited, one line each, with the actions they open "
                     "in the actions file. A decision taken is not edited afterwards: a new decision gets a new line.", dec,
                     RIDA_D_COLS, RIDA_D_STATUS)
    rs = wb.create_sheet("Risks")
    rl = _risk_sheet(O, rs, "Risks", "Open risks, with their likelihood, impact, mitigation and owner. "
                                     "This tab is the project risk register.", opened)
    isht = wb.create_sheet("Information")
    il = _rida_sheet(O, isht, "Information", "What the team must know, with no decision and no action. Archive a line "
                     "when it is no longer useful.", inf, RIDA_I_COLS, RIDA_I_STATUS)
    cs = wb.create_sheet("Closed")
    _risk_sheet(O, cs, "Closed risks", "Risks closed or merged into another one.", closed)
    cs.sheet_properties.tabColor = "A39E96"
    hm = wb.create_sheet("Matrix")
    O.band(hm, 6, "Risk matrix", "Number of open risks by likelihood and impact.", "automatic", examples=False)
    for col, w in zip("ABCDEF", (22, 18, 18, 18, 4, 30)):
        hm.column_dimensions[col].width = w
    hm["A7"] = "Likelihood  ↓   /   Impact  →"
    hm["A7"].font = O.font(9, bold=True, color=O.GRIS)
    levels = ["Low", "Medium", "High"]
    for j, imp in enumerate(levels):
        c = hm.cell(7, 2 + j, imp)
        c.fill, c.font, c.alignment = O.fill(O.NOIR), O.font(10, True, O.BLANC), O.CENTER
    white = Side(style="medium", color=O.BLANC)
    for i, p_ in enumerate(reversed(levels)):
        r = 8 + i
        hm.row_dimensions[r].height = 58
        c = hm.cell(r, 1, p_)
        c.fill, c.font, c.alignment = O.fill(O.NOIR), O.font(10, True, O.BLANC), O.CENTER
        for j, imp in enumerate(levels):
            score = (3 - i) * (j + 1)
            bg, fg = O.HAUT if score >= 6 else O.MOYEN if score >= 3 else O.BAS
            cell = hm.cell(r, 2 + j, f'=COUNTIFS(Risks!$D$7:$D${rl},"{p_}",Risks!$E$7:$E${rl},"{imp}",Risks!$I$7:$I${rl},"<>Closed")')
            cell.fill, cell.font, cell.alignment = O.fill(bg), Font(name=O.SERIF, size=24, color=fg), O.CENTER
            cell.border = Border(left=white, right=white, top=white, bottom=white)
    hm["A12"] = '=COUNTIFS(Risks!$C$7:$C$' + str(rl) + ',"<>",Risks!$D$7:$D$' + str(rl) + ',"")&" open risk(s) not rated yet"'
    hm["A12"].font = O.font(9, color=O.GRIS, italic=True)
    hm.merge_cells("A12:F12")
    O.finish(hm, 6, "A6", landscape=True)
    # dashboard: key figures, all formulas
    O.band(db, 3, "RIDA dashboard", "Risks, information, decisions: what needs attention. Actions are in the actions file.", "automatic", examples=False)
    for col, w in zip("ABC", (46, 14, 60)):
        db.column_dimensions[col].width = w
    O.header_row(db, 6, ["Indicator", "Value", "Where to look"])
    D_, R_, I_ = f"Decisions!$H$7:$H${dl}", f"Risks!$I$7:$I${rl}", f"Information!$H$7:$H${il}"
    rows_ = [("Decisions taken in the last 7 days", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Decided",{D_},">="&TODAY()-7)', "Decisions, status Decided"),
             ("Decisions awaited", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Open")', "Decisions, status Open"),
             ("Decisions awaited past their date", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Open",Decisions!$I$7:$I${dl},"<"&TODAY())', "Decisions, status Open, date passed"),
             ("Open risks", f'=COUNTIFS(Risks!$C$7:$C${rl},"<>",{R_},"<>Closed")', "Risks"),
             ("Critical risks (high likelihood and impact)", f'=COUNTIFS(Risks!$D$7:$D${rl},"High",Risks!$E$7:$E${rl},"High",{R_},"<>Closed")', "Risks, red in the matrix"),
             ("Risks not rated yet", f'=COUNTIFS(Risks!$C$7:$C${rl},"<>",Risks!$D$7:$D${rl},"")', "Risks, likelihood empty"),
             ("Information of the last 7 days", f'=COUNTIFS({I_},">="&TODAY()-7,Information!$G$7:$G${il},"Noted")', "Information")]
    for k, (lab, fml, where) in enumerate(rows_):
        r = 7 + k
        db.row_dimensions[r].height = 30
        for i, v in enumerate((lab, fml, where), 1):
            c = db.cell(r, i, v)
            O.body_cell(c, center=(i == 2))
        db.cell(r, 2).font = Font(name=O.SERIF, size=16, color=O.NOIR)
    O.zebra(db, f"A7:C{6 + len(rows_)}", 7)
    O.finish(db, 3, "A7", landscape=False)
    about(O, wb, "RIDA", "Risks, information and decisions of the project; the actions stay in the actions file "
                         "(Deliverables_<file_tag>.xlsx), linked by their ID.", [
        ("Decisions", "One line per decision, taken (Decided) or awaited (Open), dated. A taken decision is not changed: a new one gets a new line."),
        ("Risks", "The project risk register: likelihood, impact, mitigation, owner. A closed risk moves to the Closed tab."),
        ("Information", "What the team must know, with no decision and no action. Archived when no longer useful."),
        ("Linked actions", "IDs of the actions file (D-xxx) or of other RIDA lines."),
        ("Subject", "Title in bold on the first line, detail under it, in the same cell.")], "at each project meeting")
    # links: from rida.yml (« linked ») and from the risks (« Linked actions: » in their detail)
    rid_rows = [(x["id"], x.get("name", ""), x.get("owner", ""), x.get("date", ""), x.get("status", "")) for x in dec + inf] + \
               [(x["id"], x.get("risque", ""), x.get("porteur", ""), x.get("echeance", ""), x.get("statut", "")) for x in opened + closed]
    def ids_of(t):
        out_ = []
        for a_, b_ in re.findall(r"\b([DR]-\d+)(?:\s+to\s+([DR]-\d+))?", t or ""):
            if b_ and a_[0] == b_[0]:
                w = len(a_) - 2
                out_ += [f"{a_[0]}-{k:0{w}d}" for k in range(int(a_[2:]), int(b_[2:]) + 1)]
            else:
                out_.append(a_)
        return out_
    links = [(x["id"], a_) for x in dec + inf for a_ in ids_of(x.get("linked", ""))]
    links += [(x["id"], a_) for x in opened + closed for a_ in ids_of((x.get("detail") or "").split("Linked action")[-1]) if "Linked action" in (x.get("detail") or "")]
    _rida_links(O, wb, mission, rid_rows, links)
    lk = [c[1] for c in RIDA_D_COLS].index("linked") + 1
    from openpyxl.utils import get_column_letter as L
    _rida_linked_formula(ds, L(lk), FIRST, dl)
    _rida_linked_formula(isht, L([c[1] for c in RIDA_I_COLS].index("linked") + 1), FIRST, il)
    rs.cell(6, 12).value = "Linked actions"
    rs.column_dimensions["L"].width = 44
    from copy import copy
    rs.cell(6, 12)._style = copy(rs.cell(6, 11)._style)
    for r in range(FIRST, rl + 1):
        rs.cell(r, 12)._style = copy(rs.cell(r, 8)._style)
    _rida_linked_formula(rs, "L", FIRST, rl, idcol="A")
    rs.auto_filter.ref = f"A6:L{rl}"
    for r in (2, 3, 4):
        for m_ in list(rs.merged_cells.ranges):
            if m_.min_row == r and m_.max_row == r:
                rs.unmerge_cells(str(m_))
                rs.merge_cells(f"A{r}:L{r}")
    wb.calculation.fullCalcOnLoad = True
    order = ["Dashboard", "Decisions", "Risks", "Information", "Links", "Closed", "Matrix", "About", "ActionList", "Lists"]
    wb._sheets = sorted(wb._sheets, key=lambda w: order.index(w.title) if w.title in order else 99)
    O.props(wb, "RIDA", "Risks, information, decisions")
    fit_heights(wb)
    wb.save(out)
    print(f"{len(dec)} decisions, {len(opened)} open and {len(closed)} closed risks, {len(inf)} information -> {out}")



def build_rida_tabs(mission, out):
    """RIDA tabs meant to be added to the actions workbook (Deliverables_<file_tag>.xlsx): RIDA (dashboard), Decisions,
    Risks, Information, Links, Closed risks, Risk matrix and a hidden « RIDA lists ». Everything reads the « Actions »
    tab live: the action drop-down of Links and the « Linked actions » column follow the actions without any sync."""
    import json
    MISSION_FOR_PEOPLE[0] = mission
    import office_templates as O
    from openpyxl import Workbook
    from openpyxl.styles import Border, Font, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    O.configure(mission)
    mdir = prof.mission_dir(mission)
    items = yamlmin.load((mdir / "rida.yml").read_text(encoding="utf-8")).get("items", [])
    risks = json.loads((mdir / "office-templates.json").read_text(encoding="utf-8")).get("risks", [])
    lv = {"Low": 1, "Medium": 2, "High": 3}
    opened = sorted([x for x in risks if x.get("statut") != "Closed"],
                    key=lambda x: (-lv.get(x.get("probabilite"), 0) * lv.get(x.get("impact"), 0), x["id"]))
    closed = [x for x in risks if x.get("statut") == "Closed"]
    dec = sorted([x for x in items if x.get("type") == "D"], key=lambda x: (x.get("status") != "Decided", x["id"]))
    inf = [x for x in items if x.get("type") == "I"]
    for x in dec + inf:  # status date: when the line took its current status; due date: for a decision still awaited
        closed_ = x.get("status") in ("Decided", "Noted", "Presented", "Cancelled", "Archived")
        x.setdefault("status_date", x.get("date") if closed_ else x.get("added"))
        x.setdefault("due", "" if closed_ else x.get("date"))
    wb = Workbook()
    db = wb.active
    db.title = "RIDA"
    ds = wb.create_sheet("Decisions")
    dl = _rida_sheet(O, ds, "Decisions", "Decisions taken and decisions awaited, one line each. A decision taken is not "
                     "edited afterwards: a new decision gets a new line. Linked actions: see the Links tab.", dec, RIDA_D_COLS, RIDA_D_STATUS)
    rs = wb.create_sheet("Risks")
    rl = _risk_sheet(O, rs, "Risks", "Open risks, with their likelihood, impact, mitigation and owner: the project risk register.", opened)
    isht = wb.create_sheet("Information")
    il = _rida_sheet(O, isht, "Information", "What the team must know, with no decision and no action. Archive a line when "
                     "it is no longer useful.", inf, RIDA_I_COLS, RIDA_I_STATUS)
    # hidden lists, all formulas: labels « ID - name » of the actions and of the RIDA lines, and the RIDA IDs
    hl = wb.create_sheet("RIDA lists")
    hl["A1"], hl["B1"] = "Label (ID - name), computed from the tabs", "RIDA line IDs"
    src_ = [("Actions", "A", "F", 7, 400), ("Decisions", "A", "E", 7, dl), ("Risks", "A", "C", 7, rl), ("Information", "A", "E", 7, il)]
    r = 2
    for sh, idc, nc, a_, z_ in src_:
        for k in range(a_, z_ + 1):
            name = f"LEFT({sh}!{nc}{k},FIND(CHAR(10),{sh}!{nc}{k}&CHAR(10))-1)"
            hl.cell(r, 1).value = f'=IF({sh}!{idc}{k}="","",{sh}!{idc}{k}&" - "&{name})'
            r += 1
    lab_last = r - 1
    r = 2
    for sh, idc, nc, a_, z_ in src_[1:]:
        for k in range(a_, z_ + 1):
            hl.cell(r, 2).value = f'=IF({sh}!{idc}{k}="","",{sh}!{idc}{k})'
            r += 1
    rid_last = r - 1
    hl.sheet_state = "hidden"
    # Links: one line per link, both cells from the lists; column C shows the label and the live status
    lk = wb.create_sheet("Links")
    O.band(lk, 3, "Links", "One line per link between a RIDA line and an action (or another RIDA line). Pick both in the lists; "
                           "add or delete lines freely. The « Linked actions » column of the RIDA tabs follows.", "at each project meeting", examples=False)
    for i, w in enumerate((14, 72, 80), 1):
        lk.column_dimensions[L(i)].width = w
    O.header_row(lk, 6, ["RIDA line", "Linked item (pick in the list)", "Shown in the RIDA (with its current status)"])
    def ids_of(t):
        out_ = []
        for a_, b_ in re.findall(r"\b([DR]-\d+)(?:\s+to\s+([DR]-\d+))?", t or ""):
            if b_ and a_[0] == b_[0]:
                w = len(a_) - 2
                out_ += [f"{a_[0]}-{k:0{w}d}" for k in range(int(a_[2:]), int(b_[2:]) + 1)]
            else:
                out_.append(a_)
        return out_
    links = [(x["id"], a_) for x in dec + inf for a_ in ids_of(x.get("linked", ""))]
    links += [(x["id"], a_) for x in opened + closed if "Linked action" in (x.get("detail") or "")
              for a_ in ids_of((x.get("detail") or "").split("Linked action")[-1])]
    acts = {a["id"]: a.get("name", "") for a in yamlmin.load((mdir / "deliverables.yml").read_text(encoding="utf-8")).get("items", [])}
    acts.update({x["id"]: x.get("name", "") for x in dec + inf})
    acts.update({x["id"]: x.get("risque", "") for x in opened + closed})
    last = FIRST + max(len(links) + 150, 300)
    st = ('IFERROR(_xlfn.XLOOKUP({i},Actions!$A$7:$A$400,Actions!$K$7:$K$400),IFERROR(_xlfn.XLOOKUP({i},Decisions!$A$7:$A${dl},Decisions!$G$7:$G${dl}),'
          'IFERROR(_xlfn.XLOOKUP({i},Risks!$A$7:$A${rl},Risks!$I$7:$I${rl}),IFERROR(_xlfn.XLOOKUP({i},Information!$A$7:$A${il},Information!$G$7:$G${il}),""))))')
    for rr in range(FIRST, last + 1):
        for i in (1, 2, 3):
            O.body_cell(lk.cell(rr, i), center=(i == 1))
        lk.row_dimensions[rr].height = 20
        i_ = f'TRIM(LEFT(B{rr},FIND(" - ",B{rr}&" - ")-1))'
        lk.cell(rr, 3).value = f'=IF(B{rr}="","",B{rr}&"  ("&' + st.format(i=i_, dl=dl, rl=rl, il=il) + '&")")'
    for j, (rid, aid) in enumerate(links):
        lk.cell(FIRST + j, 1, rid)
        lk.cell(FIRST + j, 2, f"{aid} - {acts[aid]}" if aid in acts else aid)
    for col, rng in (("A", f"'RIDA lists'!$B$2:$B${rid_last}"), ("B", f"'RIDA lists'!$A$2:$A${lab_last}")):
        d_ = DataValidation(type="list", formula1=rng, allow_blank=True)
        d_.errorTitle, d_.error = "Not in the list", "Pick a line of the list."
        lk.add_data_validation(d_)
        d_.add(f"{col}{FIRST}:{col}{last}")
    O.zebra(lk, f"A{FIRST}:C{last}", FIRST)
    lk.auto_filter.ref = f"A6:C{last}"
    O.finish(lk, 3, "A7", print_rows="6:6")
    # Links: due date of the linked item (read in the Actions tab)
    lk.cell(6, 4).value = "Due date of the linked action"
    from copy import copy as _c2
    lk.cell(6, 4)._style = _c2(lk.cell(6, 3)._style)
    lk.column_dimensions["D"].width = 16
    for rr in range(FIRST, last + 1):
        lk.cell(rr, 4)._style = _c2(lk.cell(rr, 1)._style)
        lk.cell(rr, 4).number_format = "dd/mm/yyyy"
        lk.cell(rr, 4).value = (f'=IF(B{rr}="","",IFERROR(_xlfn.XLOOKUP(TRIM(LEFT(B{rr},FIND(" - ",B{rr}&" - ")-1)),'
                                f'Actions!$A$7:$A$400,Actions!$I$7:$I$400),""))')
    lk.auto_filter.ref = f"A6:D{last}"
    # Decisions: the status date is stamped when the status becomes « Decided » (iterative calculation keeps it);
    # the due date comes from the Actions tab: the action with the same ID, else the earliest linked action
    for rr in range(FIRST, dl + 1):
        ds.cell(rr, 8).value = f'=IF(G{rr}="Decided",IF(H{rr}="",TODAY(),H{rr}),"")'
        ds.cell(rr, 9).value = (f'=IF(OR(A{rr}="",G{rr}="Decided",G{rr}="Cancelled"),"",IFERROR(_xlfn.XLOOKUP(A{rr},Actions!$A$7:$A$400,Actions!$I$7:$I$400),'
                                f'_xlfn.LET(_xlpm.m,_xlfn.MINIFS(Links!$D$7:$D${last},Links!$A$7:$A${last},A{rr}),IF(_xlpm.m=0,"",_xlpm.m))))')
    # « Linked actions » columns, live
    _rida_linked_formula(ds, L([c[1] for c in RIDA_D_COLS].index("linked") + 1), FIRST, dl, idcol="A")
    _rida_linked_formula(isht, L([c[1] for c in RIDA_I_COLS].index("linked") + 1), FIRST, il, idcol="A")
    from copy import copy
    rs.cell(6, 12).value = "Linked actions"
    rs.column_dimensions["L"].width = 44
    rs.cell(6, 12)._style = copy(rs.cell(6, 11)._style)
    for rr in range(FIRST, rl + 1):
        rs.cell(rr, 12)._style = copy(rs.cell(rr, 8)._style)
    _rida_linked_formula(rs, "L", FIRST, rl, idcol="A")
    rs.auto_filter.ref = f"A6:L{rl}"
    O.band(db, 3, "RIDA", "Risks, information, decisions: what needs attention. The actions are in the Actions tab.", "automatic", examples=False)
    for col, w in zip("ABC", (46, 14, 60)):
        db.column_dimensions[col].width = w
    O.header_row(db, 6, ["Indicator", "Value", "Where to look"])
    D_, R_, I_ = f"Decisions!$H$7:$H${dl}", f"Risks!$I$7:$I${rl}", f"Information!$H$7:$H${il}"
    rows_ = [("Decisions taken in the last 7 days", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Decided",{D_},">="&TODAY()-7)', "Decisions, status Decided, status date"),
             ("Decisions awaited", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Open")', "Decisions, status Open"),
             ("Decisions awaited past their due date", f'=COUNTIFS(Decisions!$G$7:$G${dl},"Open",Decisions!$I$7:$I${dl},"<"&TODAY())', "Decisions, status Open, due date passed"),
             ("Open risks", f'=COUNTIFS(Risks!$C$7:$C${rl},"<>",{R_},"<>Closed")', "Risks"),
             ("Critical risks (high likelihood and impact)", f'=COUNTIFS(Risks!$D$7:$D${rl},"High",Risks!$E$7:$E${rl},"High",{R_},"<>Closed")', "Risks, likelihood and impact High"),
             ("Risks not rated yet", f'=COUNTIFS(Risks!$C$7:$C${rl},"<>",Risks!$D$7:$D${rl},"")', "Risks, likelihood empty"),
             ("Information of the last 7 days", f'=COUNTIFS({I_},">="&TODAY()-7,Information!$G$7:$G${il},"Noted")', "Information"),
             ("Late actions", '=COUNTIFS(Actions!$A$7:$A$400,"<>",Actions!$I$7:$I$400,"<"&TODAY(),Actions!$K$7:$K$400,"<>Done",Actions!$K$7:$K$400,"<>Validated",Actions!$K$7:$K$400,"<>Components available")', "Actions, Upcoming")]
    for k, (lab, fml, where) in enumerate(rows_):
        rr = 7 + k
        db.row_dimensions[rr].height = 30
        for i, v in enumerate((lab, fml, where), 1):
            O.body_cell(db.cell(rr, i, v), center=(i == 2))
        db.cell(rr, 2).font = Font(name=O.SERIF, size=16, color=O.NOIR)
    O.zebra(db, f"A7:C{6 + len(rows_)}", 7)
    O.finish(db, 3, "A7", landscape=False)
    from copy import copy as _cp
    for sh in (ds, isht, rs):  # the ID stays first, hidden, as in the Actions tab; the wordmark moves to B1
        sh.column_dimensions["A"].hidden = True
        if sh["A1"].value:
            sh["B1"].value, sh["B1"]._style = sh["A1"].value, _cp(sh["A1"]._style)
            sh["A1"].value = None
    fit_heights(wb)
    for rr in range(FIRST, last + 1):  # Links: one short line each (the long formula of column C must not inflate the rows)
        lk.row_dimensions[rr].height = 20
    from collections import Counter
    nl = Counter(rid for rid, _ in links)
    for sh, idc in ((ds, 1), (rs, 1), (isht, 1)):  # room for every linked action (about two lines each in the column)
        for rr in range(FIRST, sh.max_row + 1):
            n_ = nl.get(sh.cell(rr, idc).value, 0)
            if n_:
                sh.row_dimensions[rr].height = max(sh.row_dimensions[rr].height or 42, 26 * n_ + 8)
    wb.save(out)
    print(f"RIDA tabs: {len(dec)} decisions, {len(opened)} open and {len(closed)} closed risks, {len(inf)} information, {len(links)} links -> {out}")

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mission")
    ap.add_argument("--kind", choices=sorted(KINDS) + ["planning", "risks", "rida", "rida-tabs"], default="deliverables")
    ap.add_argument("--out")
    ap.add_argument("--pull")
    a = ap.parse_args()
    if a.kind == "rida" and a.out:
        build_rida(a.mission, Path(a.out))
        return
    if a.kind == "rida-tabs" and a.out:
        build_rida_tabs(a.mission, Path(a.out))
        return
    if a.kind == "risks" and (a.pull or a.out):
        pull_risks(a.mission, Path(a.pull)) if a.pull else build_risks(a.mission, Path(a.out))
    elif a.kind == "planning" and (a.pull or a.out):
        pull_planning(a.mission, Path(a.pull)) if a.pull else build_planning(a.mission, Path(a.out))
    elif a.pull:
        pull(a.mission, Path(a.pull), a.kind)
    elif a.out:
        build(a.mission, Path(a.out), a.kind)
    else:
        ap.error("--out or --pull")


if __name__ == "__main__":
    main()
