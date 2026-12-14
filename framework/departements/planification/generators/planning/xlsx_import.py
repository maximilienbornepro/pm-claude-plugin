"""xlsx_import - bring the edits made in the Gantt Excel back into planning.json.

The Gantt workbook (planning.py --xlsx) is the file people edit: one row per task, section in B,
task in E, team F, owner G, entity H, progress I, start J, end K (rows 8 to 127). This module
reads it and updates planning.json so every other rendering (one-slide planning, deck, HTML)
follows the Excel:

  - a task found in the Excel (same section, same label) takes its dates, team, owner, progress;
  - a renamed task is matched by its position in the section and takes the new label;
  - a task deleted from the Excel is deleted from planning.json;
  - a task added in the Excel is added to its section (bar when start < end, milestone otherwise).

Layout-only fields of planning.json (row, note, band, tag...) are kept for matched tasks.
"""
import datetime as dt

EPOCH = dt.date(1899, 12, 30)
FIRST, LAST = 8, 127


def _date(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, (int, float)):
        return EPOCH + dt.timedelta(days=int(v))
    try:
        return dt.date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def read_rows(path):
    """Task rows of the Gantt workbook, in order: dicts with lane, label, start, end, team, owner, entity, progress."""
    import warnings
    from openpyxl import load_workbook
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # conditional-format extensions of the template
        ws = load_workbook(path, data_only=True).worksheets[0]
    lane, out = None, []
    for r in range(FIRST, LAST + 1):
        b = ws.cell(r, 2).value
        if b not in (None, ""):
            lane = str(b).strip()
        label = ws.cell(r, 5).value
        start, end = _date(ws.cell(r, 10).value), _date(ws.cell(r, 11).value)
        if label in (None, "") or not start or not lane:
            continue
        prog = ws.cell(r, 9).value
        out.append({"lane": lane, "label": str(label).strip(), "start": start, "end": end or start,
                    "team": ws.cell(r, 6).value or "", "owner": ws.cell(r, 7).value or "",
                    "entity": ws.cell(r, 8).value or "",
                    "progress": (int(prog) if float(prog).is_integer() else float(prog))
                    if isinstance(prog, (int, float)) else None})
    return out


def _in_excel(it):
    t = it.get("type")
    return t in ("bar", "run") or (t in ("milestone", "note") and it.get("label") and it.get("in_table") is not False)


def sync(data, rows):
    """Update data (planning.json content) in place from the Excel rows. Returns a short report."""
    en = str(data.get("lang", "")).startswith("en")
    vdomain = data.get("vlines_domain", "Milestones" if en else "Jalons")
    existing = []  # (lane name, container list, item)
    for lane in data.get("lanes", []):
        for row in lane.get("rows", []):
            for it in row:
                if _in_excel(it):
                    existing.append((lane["name"], row, it))
    for v in data.get("vlines", []):
        existing.append((vdomain, data["vlines"], v))

    used, pairs, todo = set(), [], []
    for x in rows:  # 1. same section, same label
        k = next((i for i, (ln, _, it) in enumerate(existing)
                  if i not in used and ln == x["lane"] and it.get("label", "").strip() == x["label"]), None)
        if k is None:
            todo.append(x)
        else:
            used.add(k)
            pairs.append((x, existing[k]))
    added = []
    for x in todo:  # 2. renamed: next unmatched task of the same section
        k = next((i for i, (ln, _, it) in enumerate(existing) if i not in used and ln == x["lane"]), None)
        if k is None:
            added.append(x)
        else:
            used.add(k)
            pairs.append((x, existing[k]))

    changed = 0
    for x, (_, cont, it) in pairs:
        before = dict(it)
        it["label"] = x["label"] if it.get("label") or x["label"] else it.get("label")
        if it.get("type") in ("bar", "run"):
            it["start"] = x["start"].isoformat()
            if it.get("type") == "bar":
                it["end"] = x["end"].isoformat()
        else:
            it["date"] = x["start"].isoformat()
        for key in ("team", "owner", "entity"):
            if x[key] or it.get(key):
                it[key] = x[key]
        if x["progress"] is not None and (x["progress"] or it.get("progress")):
            it["progress"] = x["progress"]
        changed += before != it

    removed = 0
    for i, (_, cont, it) in enumerate(existing):
        if i not in used:
            cont.remove(it)
            removed += 1
    for lane in data.get("lanes", []):
        lane["rows"] = [r for r in lane.get("rows", []) if r]

    for x in added:
        lane = next((ln for ln in data.setdefault("lanes", []) if ln["name"] == x["lane"]), None)
        if lane is None:
            lane = {"name": x["lane"], "rows": []}
            data["lanes"].append(lane)
        if x["end"] > x["start"]:
            it = {"type": "bar", "label": x["label"], "start": x["start"].isoformat(), "end": x["end"].isoformat()}
        else:
            it = {"type": "milestone", "label": x["label"], "date": x["start"].isoformat()}
        for key in ("team", "owner", "entity"):
            if x[key]:
                it[key] = x[key]
        if x["progress"]:
            it["progress"] = x["progress"]
        lane["rows"].append([it])
    return {"rows": len(rows), "updated": changed, "added": len(added), "removed": removed}
