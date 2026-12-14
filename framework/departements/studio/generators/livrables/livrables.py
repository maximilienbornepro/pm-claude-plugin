#!/usr/bin/env python3
"""livrables - every deliverable of a mission linked to its source, and a two-way sync.

The map lives in profiles/<mission>/livrables.json:
    {"root": "<folder of the deliverables>",
     "items": [
       {"file": "02 - Gouvernance/Gates_<tag>.pptx", "from": "dossier", "only": ["gates", "gate-0"]},
       {"file": "Project_file_<tag>.pptx",            "from": "dossier"},                 # the whole deck
       {"file": "Project_file_<tag>.pdf",             "from": "pdf"},                     # print of index.html
       {"file": "Project_file_<tag>.html",            "from": "html"},                    # the interactive page itself
       {"file": "02 - Gouvernance/RACI_<tag>.xlsx",    "from": "office", "only": "RACI"},  # office-templates
       {"file": "04 - Planning/Planning_<tag>.xlsx",   "from": "planning"},                # Gantt Excel
       {"file": "Steering/03 - Suivi technique/Technical_follow-up_<tag>.xlsx", "from": "deliverables", "kind": "technical"},
       {"file": "10 - CR/Weekly_CR_<tag>.html",        "from": "cr", "input": "cr/*_weekly.en.json", "lang": "en"},  # latest weekly CR
       {"file": "Planning_<tag>.pptx",                 "from": "couture", "deck": "planning-couture.json"},  # couture deck
       {"file": "07 - Architecture/x.html",            "from": "manual"}]}                 # listed, not generated

Sources: dossier/dossier.json, gate.yml, planning.json, office-templates.json (all in the mission folder).
The fingerprints of the last build are kept in profiles/<mission>/state/livrables.lock.json.

Usage:
  livrables.py <mission>            status: which deliverable was edited by hand since the last build
  livrables.py <mission> --pull     take the hand edits back into the sources (see below), nothing rebuilt
  livrables.py <mission> --build    rebuild every deliverable from the sources, then record the fingerprints
  livrables.py <mission> --sync     --pull then --build (refuses to build if an edit could not be taken back)

What --pull takes back:
  - a PowerPoint made from the dossier (unit file or whole deck): the slides are found by their `dx:slide:<id>`
    title, the edits go into dossier.json (pptx_sync). Slides drawn from gate.yml or planning.json are reported:
    their edits go into those files, by hand (Claude);
  - the planning Excel: planning.json is updated from it (planning.py --from-xlsx);
  - an office-templates Excel: the cells that differ from a fresh build are listed, sheet by sheet, to be
    reported into office-templates.json by hand (Claude);
  - a pdf or a manual file: reported only.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
FW = ROOT / "framework"
DOSSIER = FW / "departements/studio/generators/dossier"
OFFICE = FW / "departements/studio/generators/office-templates/office_templates.py"
PLANNING = FW / "departements/planification/generators/planning/planning.py"
CR = FW / "departements/communication/generators/partner-report/cr_partenaire.py"
sys.path.insert(0, str(DOSSIER))
sys.path.insert(0, str(FW / "lib"))


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None


def py_with(module):
    """A python3 that can import `module` (openpyxl lives in another interpreter on some machines)."""
    cands = [os.environ.get("PMF_PYTHON", ""), str(ROOT / ".venv" / "bin" / "python3"), sys.executable,
             "python3", "python3.13", "python3.12"]  # the generators need python >= 3.12
    for c in filter(None, cands):
        try:
            chk = f"import sys, {module}; sys.exit(sys.version_info < (3, 12))"
            if subprocess.run([c, "-c", chk], capture_output=True).returncode == 0:
                return c
        except FileNotFoundError:
            continue
    return None


class Mission:
    def __init__(self, name):
        prof = _load("pmf_profile", FW / "lib" / "profile.py")
        self.name = name
        self.mdir = Path(prof.mission_dir(name))
        self.map = json.loads((self.mdir / "livrables.json").read_text(encoding="utf-8"))
        self.root = Path(os.path.expanduser(self.map["root"]))
        if not self.root.is_absolute():
            self.root = (self.mdir / self.root).resolve()
        self.lockf = self.mdir / "state" / "livrables.lock.json"

    def items(self):
        for it in self.map["items"]:
            yield it, self.root / it["file"]

    def lock(self):
        return json.loads(self.lockf.read_text()) if self.lockf.exists() else {}

    def save_lock(self, lock):
        self.lockf.parent.mkdir(parents=True, exist_ok=True)
        self.lockf.write_text(json.dumps(lock, indent=1, ensure_ascii=False), encoding="utf-8")

    def edited(self):
        lock = self.lock().get("files", {})
        return [(it, p) for it, p in self.items() if p.exists() and lock.get(it["file"]) and sha(p) != lock[it["file"]]]


# ── build ────────────────────────────────────────────────────────────────────────────────────────
def run(cmd, env=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def build_one(M, it, out, tmp):
    src = it["from"]
    out.parent.mkdir(parents=True, exist_ok=True)
    if src == "dossier":
        cmd = [sys.executable, DOSSIER / "dossier.py", M.name, "--pptx", out]
        if it.get("deck"):  # slides taken from another deck (e.g. the delivery sync)
            cmd += ["--deck", it["deck"]]
        if it.get("only"):
            cmd += ["--only", ",".join(it["only"])]
        run(cmd)
    elif src == "couture":
        # a deck in the couture style (dossier/couture.py), from its own JSON in the mission's dossier folder
        cmd = [py_with("pptx"), DOSSIER / "couture.py", M.name, "--deck", it["deck"], "--pptx", out]
        run(cmd)
    elif src == "office":
        py = py_with("openpyxl")
        if not py:
            raise RuntimeError("openpyxl not found in any python3 (pip install openpyxl)")
        d = Path(tmp) / "office"
        shutil.rmtree(d, ignore_errors=True)
        run([py, OFFICE, M.name, "--out", d, "--apply", "--force", "--only", it["only"]])
        built = next(d.rglob(f"{it['only']}_*.xlsx"))
        shutil.copy2(built, out)
    elif src == "planning":
        py = py_with("openpyxl")
        run([py, PLANNING, M.name, "--xlsx", out])
    elif src == "html":
        # the interactive dossier (self-contained page), copied as built by dossier.py --build
        if it.get("deck"):  # another language version, rendered fresh from its own source
            d = Path(tmp) / "html"
            run([sys.executable, DOSSIER / "dossier.py", M.name, "--html", "--deck", it["deck"], "--html-out", d])
            shutil.copy2(d / "index.html", out)
        else:
            shutil.copy2(M.mdir / it.get("source", "dossier/index.html"), out)
    elif src == "deliverables":
        # the editable deliverables workbook (SharePoint), built from deliverables.yml and read back by --pull
        run([py_with("openpyxl"), Path(__file__).parent / "deliverables_xlsx.py", M.name, "--kind", it.get("kind", "deliverables"),
             "--out", out])
    elif src == "cr":
        # a team CR (partner-report JSON) rendered as a standalone page; "input" may be a glob: the latest file wins
        pats = sorted(M.mdir.glob(it["input"]))
        if not pats:
            raise RuntimeError(f"no CR matches {it['input']}")
        cmd = [sys.executable, CR, "--input", pats[-1], "--mission", M.name, "--html", out]
        if it.get("lang"):
            cmd += ["--lang", it["lang"]]
        run(cmd)
    elif src == "pdf":
        html = M.mdir / "dossier" / "index.html"
        page = Path(tmp) / "print.html"
        css = ("<style>@page{size:1100px 618.75px;margin:0}@media print{html,body{background:none!important;"
               "padding:0!important;margin:0!important}.slide{width:1100px!important;margin:0!important;"
               "box-shadow:none!important;break-after:page;outline:none!important}"
               "*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}</style></head>")
        page.write_text(html.read_text(encoding="utf-8").replace("</head>", css, 1), encoding="utf-8")
        chrome = next((c for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                   shutil.which("google-chrome") or "", shutil.which("chromium") or "") if c and Path(c).exists()), None)
        if not chrome:
            raise RuntimeError("Chrome not found: the pdf cannot be printed")
        run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=5000",
             f"--print-to-pdf={out}", page.as_uri()])
    else:
        return False
    return True


def cmd_build(M):
    run([sys.executable, DOSSIER / "dossier.py", M.name, "--build", "--force"])  # dossier.pptx + index.html first
    files, notes = {}, []
    with tempfile.TemporaryDirectory() as tmp:
        for it, p in M.items():
            try:
                done = build_one(M, it, p, tmp)
            except Exception as e:  # keep going, say what failed
                notes.append(f"FAILED  {it['file']}: {str(e).strip().splitlines()[-1] if str(e).strip() else e}")
                continue
            files[it["file"]] = sha(p)
            print(("ok      " if done else "kept    ") + it["file"])
    M.save_lock({"at": dt.datetime.now().isoformat(timespec="seconds"), "files": files})
    for n in notes:
        print(n)
    return 1 if notes else 0


# ── pull ─────────────────────────────────────────────────────────────────────────────────────────
def _ffill_groups(sl):
    """Slides show a group label once; the source keeps it on every row."""
    t = sl.get("table") or {}
    if not t.get("group"):
        return
    prev = None
    for row in t.get("rows", []):
        c = row[0]
        txt = c.get("t", "") if isinstance(c, dict) else str(c)
        if txt:
            prev = c
        elif prev is not None:
            row[0] = json.loads(json.dumps(prev))


def pull_pptx(M, it, p, report):
    import pptx_sync as Y
    import pptx_render as R
    Dm = _load("pmf_dossier", DOSSIER / "dossier.py")
    D = Dm.Dossier(M.name)
    if it.get("deck"):
        D.json = D.dir / it["deck"]
    raw = json.loads(D.json.read_text(encoding="utf-8"))
    derived = D.deck()
    new, rep = Y.sync(derived, p, partial=bool(it.get("only")))
    ids = R.slide_ids(raw)
    by_new = dict(zip(R.slide_ids(new), new["slides"]))
    by_old = dict(zip(R.slide_ids(derived), derived["slides"]))
    changed = 0
    for k, (sid, sl) in enumerate(zip(ids, raw["slides"])):
        if sid not in by_new or by_new[sid] == by_old.get(sid):
            continue
        if sl.get("from_gate") or sl.get("from_planning"):
            src = "gate.yml" if sl.get("from_gate") else "planning.json"
            report.append(f"{it['file']} · slide « {sl.get('title', sid)} » edited: report it into {src} (drawn from it)")
            continue
        ns = json.loads(json.dumps(by_new[sid]))
        _ffill_groups(ns)
        raw["slides"][k] = ns
        changed += 1
    if not it.get("only"):  # whole deck: deleted / reordered slides follow
        keep = R.slide_ids(new)
        if keep != ids:
            by_raw = dict(zip(ids, raw["slides"]))
            raw["slides"] = [by_raw[sid] for sid in keep if sid in by_raw]
            changed += 1
    for r in rep:
        report.append(f"{it['file']} · {r}")
    if changed:
        D.save_deck(raw)
        report.append(f"{it['file']} · {changed} slide(s) taken back into dossier.json")
    return True


def cells(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    return {ws.title: {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value not in (None, "")} for ws in wb}


def pull_xlsx_diff(M, it, p, report):
    py = py_with("openpyxl")
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / Path(it["file"]).name
        build_one(M, it, fresh, tmp)
        code = ("import json,sys;sys.path.insert(0,%r);import livrables as L;"
                "print(json.dumps([L.cells(sys.argv[1]),L.cells(sys.argv[2])],default=str))") % str(Path(__file__).parent)
        a, b = json.loads(run([py, "-c", code, fresh, p]))
    n = 0
    for sheet in sorted(set(a) | set(b)):
        if sheet.lower().startswith(("about", "à propos", "a propos")):
            continue
        sa, sb = a.get(sheet, {}), b.get(sheet, {})
        for k in sorted(set(sa) | set(sb), key=lambda x: (int("".join(ch for ch in x if ch.isdigit()) or 0), x)):
            if str(sa.get(k, "")) != str(sb.get(k, "")):
                report.append(f"{it['file']} · {sheet}!{k}: {sa.get(k, '')!r} -> {sb.get(k, '')!r}")
                n += 1
    if n:
        report.append(f"{it['file']} · {n} cell(s) differ from the source: report them into office-templates.json (Claude)")
    return False  # not taken back automatically


CONTACT_FIELDS = ("equipe", "nom", "role", "societe", "email", "telephone")


def pull_contacts(M, it, p, report):
    """The Contacts sheet is a plain list: read it back into office-templates.json (row 7 on, one person per line)."""
    code = ("import json,sys;from openpyxl import load_workbook;ws=load_workbook(sys.argv[1],data_only=True).worksheets[0];"
            "print(json.dumps([[('' if c.value is None else str(c.value)).strip() for c in r[:6]] for r in ws.iter_rows(min_row=7)]))")
    rows = [r for r in json.loads(run([py_with("openpyxl"), "-c", code, p])) if r[1]]
    src = M.mdir / "office-templates.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    new = [dict(zip(CONTACT_FIELDS, r)) for r in rows]
    if new != data.get("contacts"):
        data["contacts"] = new
        src.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        report.append(f"{it['file']} · {len(new)} contacts taken back into office-templates.json")


def pull_list(M, it, p, report, key_name, fields, key=0):
    """A plain one-row-per-item sheet (from row 7) read back into office-templates.json[key_name]."""
    n = len(fields)
    code = ("import json,sys;from openpyxl import load_workbook;ws=load_workbook(sys.argv[1],data_only=True).worksheets[0];"
            f"print(json.dumps([[('' if c.value is None else str(c.value)).strip() for c in r[:{n}]] for r in ws.iter_rows(min_row=7)]))")
    rows = [r for r in json.loads(run([py_with("openpyxl"), "-c", code, p])) if r[key]]
    src = M.mdir / "office-templates.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    new = [dict(zip(fields, r)) for r in rows]
    if new != data.get(key_name):
        data[key_name] = new
        src.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        report.append(f"{it['file']} · {len(new)} rows taken back into office-templates.json ({key_name})")


def cmd_pull(M):
    report, blocked = [], []
    for it, p in M.edited():
        src = it["from"]
        if src == "dossier":
            pull_pptx(M, it, p, report)
        elif src == "planning":
            out = run([py_with("openpyxl"), PLANNING, M.name, "--from-xlsx", p])
            report.append(f"{it['file']} · planning.json updated: {out.strip().splitlines()[-1] if out.strip() else 'ok'}")
        elif src == "deliverables":
            out = run([py_with("openpyxl"), Path(__file__).parent / "deliverables_xlsx.py", M.name,
                       "--kind", it.get("kind", "deliverables"), "--pull", p])
            report.append(f"{it['file']} · {out.strip().splitlines()[-1] if out.strip() else 'ok'}")
        elif src == "office" and it.get("only") == "Contacts":
            pull_contacts(M, it, p, report)
        elif src == "office" and it.get("only") == "Datasets":
            pull_list(M, it, p, report, "datasets", ("id", "jeu", "etat", "maison", "env", "besoin", "volume", "usage", "porteur"), key=1)
        elif src == "office":
            pull_xlsx_diff(M, it, p, report)
            blocked.append(it["file"])
        else:
            report.append(f"{it['file']} · edited by hand ({src}): nothing to take back, it will be overwritten by --build")
            blocked.append(it["file"])
    if not report:
        print("no deliverable edited by hand since the last build")
    for r in report:
        print(r)
    return blocked


def cmd_status(M):
    lock = M.lock()
    print(f"Deliverables of {M.name} · root {M.root}" + (f" · last build {lock['at']}" if lock.get("at") else " · never built"))
    edited = {it["file"] for it, _ in M.edited()}
    for it, p in M.items():
        st = "MISSING" if not p.exists() else ("EDITED " if it["file"] in edited else "ok     ")
        src = it["from"] + (f" ({','.join(it['only']) if isinstance(it.get('only'), list) else it.get('only')})" if it.get("only") else "")
        print(f"  {st} {it['file']:<58} <- {src}")
    return 0


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__); return 2
    M = Mission(argv[0])
    if "--build" in argv:
        return cmd_build(M)
    if "--pull" in argv:
        cmd_pull(M); return 0
    if "--sync" in argv:
        blocked = cmd_pull(M)
        if blocked and "--force" not in argv:
            print(f"\nNOT rebuilt: {len(blocked)} edited file(s) could not be taken back automatically "
                  "(report the changes above into the sources, then --build; or --sync --force to overwrite them).")
            return 1
        return cmd_build(M)
    return cmd_status(M)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
