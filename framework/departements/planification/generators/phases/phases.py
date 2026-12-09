#!/usr/bin/env python3
"""phases - avancement des phases de build, depuis le backlog Jira (lecture seule).

Une mission déclare ses phases dans `profiles/<mission>/phases.yml` (dates de début et de livraison,
règles de rattachement des tickets Jira : epic parent, tag du titre, étiquette). Ce générateur :

  1. relève un instantané du backlog (fichiers JSON de recherche Jira, format du connecteur Atlassian
     ou de l'API REST) : pour chaque phase et chaque domaine fonctionnel, le nombre de tickets
     à démarrer / en développement / en revue / terminés ;
  2. l'ajoute à l'historique `profiles/<mission>/state/phases_history.json` (un relevé par jour,
     le dernier du jour remplace le précédent) : c'est lui qui donne le burn-down, sans dépendre des
     dates de résolution Jira ;
  3. fournit au dossier projet les données de trois slides (`from_phases`) : avancement par phase face
     à l'avancement attendu à date, détail par phase, grille par fonctionnalité, burn-down du build.

    python3 phases.py <mission> --snapshot page1.json [page2.json ...]   # relevé du jour
    python3 phases.py <mission> --report                                  # état en texte

Lecture seule vis-à-vis de Jira : il ne lit que des fichiers déjà exportés. N'écrit que l'historique.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
import yamlmin  # noqa: E402
import profile as prof  # noqa: E402

STATES = ("todo", "dev", "review", "done")


def config(mdir):
    return yamlmin.load((Path(mdir) / "phases.yml").read_text(encoding="utf-8"))


def history_path(mdir):
    return Path(mdir) / "state" / "phases_history.json"


def _issues(paths):
    """Issues from Jira search exports: the Atlassian connector ({issues: {nodes}}) or REST ({issues: [...]})."""
    out = {}
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        iss = d.get("issues", d)
        nodes = iss.get("nodes") if isinstance(iss, dict) else iss
        for n in nodes or []:
            f = n.get("fields", {})
            out[n["key"]] = {"key": n["key"], "summary": f.get("summary", ""),
                             "status": (f.get("status") or {}).get("name", ""),
                             "type": (f.get("issuetype") or {}).get("name", ""),
                             "parent": (f.get("parent") or {}).get("key", ""),
                             "epic": ((f.get("parent") or {}).get("fields") or {}).get("summary", ""),
                             "prio": (f.get("priority") or {}).get("name", ""),
                             "labels": f.get("labels") or []}
    return list(out.values())


def _tag(summary):
    tags = re.findall(r"\[([^\]]+)\]", summary)
    return tags[-1] if tags else ""


def _kw(summary, words):
    low = summary.lower()
    return any(re.search(r"(?<![a-z])" + re.escape(w.lower()) + r"(?![a-z])", low) for w in words or [])


def classify(issue, cfg):
    """Keywords of the title first (an [SFCC] / [HEADLESS] integration story names its feature), most specific
    phase first (match_order); then the tag of the title, the parent epic, the labels."""
    by_id = {ph["id"]: ph for ph in cfg["phases"]}
    order = [by_id[i] for i in cfg.get("match_order", []) if i in by_id] or cfg["phases"]
    title = re.sub(r"\[[^\]]+\]", " ", issue["summary"])  # the words, without the [tags]
    tag = _tag(issue["summary"])
    for ph in cfg["phases"]:  # a phase marked tags_first keeps its tagged tickets (ex. [Build 0] « ... checkout »)
        if ph.get("tags_first") and tag in (ph.get("tags") or []):
            return ph["id"]
    for ph in order:
        if _kw(title, ph.get("keywords")):
            return ph["id"]
    tag = _tag(issue["summary"])
    for ph in cfg["phases"]:
        if tag in (ph.get("tags") or []):
            return ph["id"]
    for ph in cfg["phases"]:
        if issue["parent"] in (ph.get("parents") or []):
            return ph["id"]
    for ph in cfg["phases"]:
        if set(ph.get("labels") or []) & set(issue["labels"]):
            return ph["id"]
    return "none"


def area_of(issue, cfg):
    title = re.sub(r"\[[^\]]+\]", " ", issue["summary"])
    tag = _tag(issue["summary"])
    for a in cfg.get("areas", []):  # first_tags win over the keywords of the title
        if tag in (a.get("first_tags") or []):
            return a["name"]
    for a in cfg.get("areas", []):
        if _kw(title, a.get("keywords")):
            return a["name"]
    tag = _tag(issue["summary"])
    for a in cfg.get("areas", []):
        if tag in (a.get("tags") or []):
            return a["name"]
    return "Other"


def state_of(status, cfg):
    for s, names in cfg["states"].items():
        if status in (names or []):
            return s
    return "todo"


def snapshot(mission, paths, today=None):
    mdir = prof.mission_dir(mission)
    cfg = config(mdir)
    issues = [i for i in _issues(paths) if i["type"] not in ("Epic",)]
    today = today or dt.date.today().isoformat()
    phases = {ph["id"]: dict.fromkeys(STATES, 0) for ph in cfg["phases"]}
    phases["none"] = dict.fromkeys(STATES, 0)
    areas = {}
    tickets = []
    for i in issues:
        st = state_of(i["status"], cfg)
        if st == "rejected":
            continue
        ph = classify(i, cfg)
        ar = area_of(i, cfg)
        phases[ph][st] += 1
        areas.setdefault(ar, dict.fromkeys(STATES, 0))[st] += 1
        tickets.append({"k": i["key"], "s": i["summary"], "st": i["status"], "state": st, "phase": ph, "area": ar,
                        "type": i["type"], "prio": i["prio"], "epic": re.sub(r"^(\[[^\]]*\]\s*)+", "", i["epic"]).replace("–", "-").strip()})
    hp = history_path(mdir)
    hp.parent.mkdir(parents=True, exist_ok=True)
    hist = json.loads(hp.read_text(encoding="utf-8")) if hp.exists() else {"snapshots": []}
    hist["snapshots"] = [s for s in hist["snapshots"] if s["date"] != today]
    hist["snapshots"].append({"date": today, "phases": phases, "areas": areas, "tickets": tickets})
    hist["snapshots"].sort(key=lambda s: s["date"])
    # one burndown point per snapshot (build phases only): scope and done, next to the points rebuilt from Jira
    build = [ph["id"] for ph in cfg["phases"] if ph["id"] != "OPS"]
    pt = {"date": today, "scope": sum(sum(phases[i].values()) for i in build), "done": sum(phases[i]["done"] for i in build)}
    hist["burndown"] = sorted([x for x in hist.get("burndown", []) if x["date"] != today] + [pt], key=lambda x: x["date"])
    hp.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    none = [t["k"] for t in tickets if t["phase"] == "none"]
    print(f"{today}: {len(tickets)} tickets -> " + ", ".join(f"{k} {sum(v.values())}" for k, v in phases.items() if sum(v.values())))
    if none:
        print("⚠ tickets hors phase (règle à compléter dans phases.yml) : " + ", ".join(none))
    return hist["snapshots"][-1]


# ---------------------------------------------------------------- reading, for the slides
def _last(mdir):
    hp = history_path(mdir)
    if not hp.exists():
        return None, []
    snaps = json.loads(hp.read_text(encoding="utf-8"))["snapshots"]
    return (snaps[-1] if snaps else None), snaps


def _d(s):
    return dt.date.fromisoformat(str(s))


def phase_rows(mdir, lang="fr"):
    """One dict per phase: counts, % done, % of time elapsed at the snapshot date, status (ok / late / done)."""
    cfg = config(mdir)
    snap, _ = _last(mdir)
    if not snap:
        return [], None
    day = _d(snap["date"])
    out = []
    for ph in cfg["phases"]:
        c = snap["phases"].get(ph["id"], {})
        tot = sum(c.values())
        if not tot:
            continue
        done = c.get("done", 0)
        a, b = _d(ph["start"]), _d(ph["due"])
        elapsed = 0 if day <= a else 100 if day >= b else round(100 * (day - a).days / max(1, (b - a).days))
        pdone = round(100 * done / tot)
        if done == tot:
            status = "done"
        elif day > b:
            status = "late"
        elif pdone + 15 < elapsed:  # more than 15 points behind the time elapsed
            status = "behind"
        else:
            status = "on_track"
        out.append(dict(ph, total=tot, counts=c, pdone=pdone, elapsed=elapsed, status=status,
                        label=ph.get("name_fr") if lang == "fr" else ph.get("name")))
    return out, snap["date"]


STATUS_T = {"done": ("ok", "Done", "Terminé"), "on_track": ("ok", "On track", "Dans les temps"),
            "behind": ("risque", "Behind", "En retard"), "late": ("risque", "Late", "Échéance dépassée")}
STATE_T = {"todo": ("To start", "À démarrer"), "dev": ("In dev", "En dev"), "review": ("In review", "En revue"),
           "done": ("Done", "Terminés")}


def progress_slide(mdir, lang="fr", build_only=False):
    """Data of a `progress` slide: one bar per phase (% done), with the expected % at the snapshot date.
    build_only: leave out the cross-cutting technical ops line."""
    rows, day = phase_rows(mdir, lang)
    if build_only:
        rows = [r for r in rows if r["id"] != "OPS"]
    fr = lang == "fr"
    if not rows:
        return {"kpi": "-", "lead": "Aucun relevé Jira." if fr else "No Jira snapshot.", "bars": [], "expected": 0}
    build = [r for r in rows if r["id"] != "OPS"]
    tot, done = sum(r["total"] for r in build), sum(r["counts"].get("done", 0) for r in build)
    late = [r for r in build if r["status"] in ("behind", "late")]
    colour = {"done": "sauge", "on_track": "ardoise", "behind": "bordeaux", "late": "bordeaux"}
    short = {"OPS": "Transverse" if fr else "Cross-cutting"}
    bars = [{"l": short.get(r["id"], f'Phase {r["id"][1:]}') + f' - {_d(r["due"]).strftime("%d/%m")}', "p": r["pdone"], "v": f'{r["counts"].get("done", 0)} / {r["total"]}',
             "c": colour[r["status"]], "exp": r["elapsed"]} for r in rows]
    dd = _d(day).strftime("%d/%m")
    if fr:
        lead = (f"Tickets terminés (DEV DONE ou plus) par phase, relevé Jira du {dd}. Le trait marque l'avancement "
                f"attendu à date, au prorata du temps écoulé entre le début du build de la phase et sa livraison. "
                + (f"En retard : {', '.join(r['id'] for r in late)}." if late else "Aucune phase en retard."))
    else:
        lead = (f"Tickets done (DEV DONE or later) per phase, Jira snapshot of {dd}. The mark shows the progress "
                f"expected to date, pro rata of the time elapsed between the start of the phase build and its delivery. "
                + (f"Behind: {', '.join(r['id'] for r in late)}." if late else "No phase behind."))
    return {"kpi": f"{round(100 * done / max(1, tot))}", "unit": "%", "lead": lead, "bars": bars,
            "expected": rows[0]["elapsed"]}


def jira_summary(mdir, lang="fr"):
    """The blocks of the Jira project summary page, on the snapshot scope: tickets per status (workflow order),
    per priority, and done / total per epic (epic names only, never ticket keys)."""
    snap, _ = _last(mdir)
    if not snap or not snap.get("tickets") or "prio" not in snap["tickets"][0]:
        return None
    fr = lang == "fr"
    T = snap["tickets"]
    groups = [("new", "Nouveaux" if fr else "New"), ("ready", "Prêts à dév." if fr else "Ready to dev"),
              ("dev", "En dev" if fr else "In dev"), ("review", "En revue" if fr else "In review"),
              ("done", "Terminés" if fr else "Done")]
    def grp(t):
        if t["state"] == "todo":
            return "ready" if t["st"].upper() == "READY TO DEV" else "new"
        return t["state"]
    status = [{"l": lab, "n": sum(1 for t in T if grp(t) == g), "g": g} for g, lab in groups]
    prios = {}
    for t in T:
        if t.get("prio"):
            prios[t["prio"]] = prios.get(t["prio"], 0) + 1
    order = ["Must", "Should", "Could", "Won't", "Highest", "High", "Medium", "Low", "Lowest"]
    prio = [{"l": k, "n": v} for k, v in sorted(prios.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)]
    ep = {}
    for t in T:
        e = ep.setdefault(t.get("epic") or ("Sans épique" if fr else "No epic"), [0, 0])
        e[1] += 1
        e[0] += t["state"] == "done"
    epics = [{"l": k, "d": d, "t": n} for k, (d, n) in sorted(ep.items(), key=lambda kv: -kv[1][1])]
    heads = ([f"Tickets Jira par statut ({len(T)})", "Priorité", "Terminés / total par épique"] if fr else
             [f"Jira tickets per status ({len(T)})", "Priority", "Done / total per epic"])
    return {"total": len(T), "status": status, "prio": prio, "epics": epics, "heads": heads,
            "date": _d(snap["date"]).strftime("%d/%m")}


def table_slide(mdir, lang="fr"):
    rows, day = phase_rows(mdir, lang)
    fr = lang == "fr"
    h = (["Phase", "Livraison", "Terminés", "En revue", "En dev", "À démarrer", "Temps écoulé", "Statut"] if fr else
         ["Phase", "Delivery", "Done", "In review", "In dev", "To start", "Time elapsed", "Status"])
    w = [.32, .09, .09, .09, .08, .1, .11, .12]
    out = []
    for r in rows:
        c = r["counts"]
        p, en, frt = STATUS_T[r["status"]]
        out.append([f'**{r["label"]}**', _d(r["due"]).strftime("%d/%m"),
                    f'{c.get("done", 0)} / {r["total"]} ({r["pdone"]} %)', str(c.get("review", 0)), str(c.get("dev", 0)),
                    str(c.get("todo", 0)), f'{r["elapsed"]} %', {"pill": p, "t": frt if fr else en}])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "compact": True}


def _bar(done, tot, n=10):
    k = round(n * done / tot) if tot else 0
    return "█" * k + "░" * (n - k)


def areas_slide(mdir, lang="fr"):
    cfg = config(mdir)
    snap, _ = _last(mdir)
    fr = lang == "fr"
    h = (["Fonctionnalité", "Avancement", "Terminés", "En revue", "En dev", "À démarrer"] if fr else
         ["Feature", "Progress", "Done", "In review", "In dev", "To start"])
    w = [.3, .22, .12, .12, .1, .14]
    out = []
    if snap:
        for a in cfg.get("areas", []):
            c = snap["areas"].get(a["name"])
            if not c:
                continue
            tot = sum(c.values())
            out.append([f'**{a.get("name_fr") if fr else a["name"]}**', f'{_bar(c["done"], tot)}  {round(100 * c["done"] / tot)} %',
                        f'{c["done"]} / {tot}', str(c["review"]), str(c["dev"]), str(c["todo"])])
    return {"cols": [{"h": a, "w": b} for a, b in zip(h, w)], "rows": out, "compact": True}


def burndown_slide(mdir, lang="fr"):
    """`burndown` chart: tickets left (not done) on the build phases, one point per snapshot, ideal line to the
    end of build, today marker, phase deliveries as vertical lines."""
    cfg = config(mdir)
    _, snaps = _last(mdir)
    fr = lang == "fr"
    ids = [p["id"] for p in cfg["phases"] if p["id"] != "OPS"]
    start = min(_d(p["start"]) for p in cfg["phases"])
    end = _d(cfg.get("build_end") or max(p["due"] for p in cfg["phases"]))
    days = (end - start).days
    span = days + 7  # the axis runs one week past the end of build: the end-of-build line and the last phase stay visible

    def left(s):
        return sum(v for i in ids for k, v in s["phases"].get(i, {}).items() if k != "done")

    def scope(s):
        return sum(sum(s["phases"].get(i, {}).values()) for i in ids)
    hp = history_path(mdir)
    pts = json.loads(hp.read_text(encoding="utf-8")).get("burndown", []) if hp.exists() else []
    if pts:  # points rebuilt from Jira (status WAS ... ON date) and one per snapshot: the curve has a history
        real = [((_d(x["date"]) - start).days, x["scope"] - x["done"]) for x in pts]
        top = max(x["scope"] for x in pts)
        first_scope = pts[0]["scope"]
        left_now = real[-1][1]
    else:
        real = [((_d(s["date"]) - start).days, left(s)) for s in snaps]
        top = max([scope(s) for s in snaps] or [1])
        first_scope = scope(snaps[0]) if snaps else top
        left_now = left(snaps[-1]) if snaps else 0
    ymax = int((top // 10 + 1) * 10)
    last = snaps[-1] if snaps else None
    t = real[-1][0] if real else 0
    months = []
    d = start
    while d <= start + dt.timedelta(days=span):
        if d.weekday() == 0:
            months.append(((d - start).days, d.strftime("%d/%m")))
        d += dt.timedelta(days=1)
    vlines = [{"x": days, "c": "bordeaux", "label": ("Fin du build " if fr else "End of build ") + end.strftime("%d/%m")}]
    sprints = []  # sprint boundaries from planning.json, names written along the bottom of the chart
    pj = Path(mdir) / "planning.json"
    if pj.exists():
        for ln in json.loads(pj.read_text(encoding="utf-8")).get("lanes", []):
            if ln.get("role") == "sprints":
                for it in (ln.get("rows") or [[]])[0]:
                    a0, b0 = (_d(it["start"]) - start).days, (_d(it["end"]) - start).days + 1
                    if b0 > 0 and a0 < span:
                        sprints.append({"a": max(0, a0), "b": min(span, b0), "label": it["label"]})
    vlines.sort(key=lambda v: v["x"])
    chart = {"x": [0, span], "y": [0, ymax], "elapsed": t, "sprints": sprints,
             "elapsed_label": ("Écoulé" if fr else "Elapsed"), "remain_label": ("Restant" if fr else "Remaining"),
             "yticks": list(range(0, ymax + 1, max(10, ymax // 5 // 10 * 10))), "xticks": months[::2],
             "ideal": [[real[0][0] if pts else 0, first_scope], [days, 0]], "real": real, "vlines": vlines}
    if real:
        chart["today"] = {"y": left_now, "label": (f"{left_now} tickets restants" if fr else f"{left_now} tickets left")}
    # trend: the pace between the first and the last snapshot, projected; a single snapshot gives no trend yet
    if len(real) >= 2 and real[-1][0] > real[0][0]:
        (a0, v0), (a1, v1) = real[0], real[-1]
        slope = (v1 - v0) / (a1 - a0)
        chart["trend"] = [[a1, v1], [days, max(0, v1 + slope * (days - a1))]]
        if slope < 0:
            zero = a1 + v1 / -slope
            if zero > days:
                chart["end_label"] = (f"Au rythme actuel : fin vers le {(start + dt.timedelta(days=round(zero))).strftime('%d/%m')}"
                                      if fr else f"At the current pace: end around {(start + dt.timedelta(days=round(zero))).strftime('%d/%m')}")
    else:
        chart["trend"] = real[-1:] * 2 if real else [[0, 0], [0, 0]]
    return chart


def report(mission):
    mdir = prof.mission_dir(mission)
    rows, day = phase_rows(mdir, "fr")
    if not rows:
        print("aucun relevé")
        return
    print(f"Relevé du {day}")
    for r in rows:
        c = r["counts"]
        print(f"  {r['id']:4} {r['pdone']:3} % terminés ({c.get('done', 0)}/{r['total']}), attendu {r['elapsed']:3} % "
              f"-> {STATUS_T[r['status']][2]}  [revue {c.get('review', 0)}, dev {c.get('dev', 0)}, à démarrer {c.get('todo', 0)}]")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mission")
    ap.add_argument("--snapshot", nargs="+", metavar="JIRA_JSON")
    ap.add_argument("--date", help="date of the snapshot (AAAA-MM-JJ, default today)")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.snapshot:
        snapshot(a.mission, a.snapshot, a.date)
    report(a.mission)


if __name__ == "__main__":
    main()
