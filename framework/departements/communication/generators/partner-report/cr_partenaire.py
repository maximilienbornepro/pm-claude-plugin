#!/usr/bin/env python3
"""Generateur cr-partenaire - RENDU TEXTE, JAMAIS D'ENVOI.

Rend le mail de suivi apres un call partenaire, au format valide : objet, intro
courte, un point par sujet (titre en gras + situation + une seule prochaine etape,
jalon en gras), conclusion, signature. Langue par partenaire (config de mission) :
KSAT en anglais, Airbus en francais, systematiquement.

Le fond vient d'un JSON (produit par Claude depuis la transcription + les sujets) ;
ce generateur ne fait que la MISE EN FORME. Il n'envoie rien, ne cree aucun brouillon.

    python3 cr_partenaire.py --input call.json [--mission <mission>]
    cat call.json | python3 cr_partenaire.py --input -

JSON attendu :
  {"partner":"ksat"|"airbus", "meeting":"Weekly technical meeting", "date":"2026-10-13",
   "intro": "...optionnel...", "closing": "...optionnel...",
   "points":[
     {"title":"Authentication", "situation":"...", "next_step":"Pierre sends the diagram",
      "deadline":"this week"},
     {"title":"Technical questions", "situation":"...", "closed": true}
   ]}
"""
import os
import argparse, json, sys
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[5]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
import profile as prof   # noqa: E402

L = {
    "en": {"subject": "{p} - {m}, follow-up {d}", "hello": "Hello everyone,",
           "next": "**Next step:** {t}", "closed": "**Next step:** none, this topic is closed.",
           "regards": "Best regards,"},
    "fr": {"subject": "{p} - {m}, suivi du {d}", "hello": "Bonjour à tous,",
           "next": "**Prochaine étape :** {t}", "closed": "**Prochaine étape :** aucune, ce point est clos.",
           "regards": "Bien cordialement,"},
}


def ddmm(iso):
    try:
        y, m, d = iso[:10].split("-"); return f"{d}/{m}"
    except Exception:
        return iso


def render(data, cfg, lang=None):
    part = (data.get("partner") or "").lower()
    pconf = (cfg.get("partners") or {}).get(part)
    if not pconf:
        sys.exit(f"partenaire inconnu : {part!r} (attendus : {list((cfg.get('partners') or {}))})")
    lang = lang or data.get("lang") or pconf.get("lang", "fr")
    label = pconf.get("label", part.upper())
    t = L[lang]
    intro = data.get("intro") or (cfg.get("intro") or {}).get(lang, "")
    closing = data.get("closing") or (cfg.get("closing") or {}).get(lang, "")
    sign = cfg.get("signature", "")

    out = []
    out.append("Subject: " if lang == "en" else "Objet : ")
    us = (cfg.get("us") or "").strip()   # nom court de notre societe (profil), ex. « ACME » -> « ACME x Partenaire »
    out[-1] += t["subject"].format(p=f"{us} x {label}" if us else label, m=data.get("meeting", ""), d=ddmm(data.get("date", "")))
    out.append("")
    out.append(t["hello"])
    out.append("")
    if intro:
        out.append(intro); out.append("")
    for pt in data.get("points", []):
        out.append(f"**{pt.get('title','').strip()}**")
        if pt.get("situation"):
            out.append(pt["situation"].strip())
        if pt.get("closed"):
            out.append(t["closed"])
        elif pt.get("decision"):
            pass   # etat de la decision seul : ni contexte ni prochaine etape
        else:
            line = t["next"].format(t=pt.get("next_step", "").strip().rstrip("."))
            dl = (pt.get("deadline") or "").strip()
            line += f" **{dl}**." if dl else "."
            out.append(line)
        out.append("")
    if closing:
        out.append(closing); out.append("")
    out.append(t["regards"])
    out.append(sign)
    return "\n".join(out).rstrip() + "\n"


def _inline(t):
    import html, re
    t = html.escape(t, quote=False)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)


def to_html(text, title, lang):
    """Page autonome a la charte (ivoire / noir), lisible et copiable dans un mail ou Teams."""
    import html
    lines = text.rstrip("\n").split("\n")
    body, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1; continue
        if ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                h = "".join(f"<th>{_inline(c)}</th>" for c in rows[0])
                b = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
                body.append(f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>")
            continue
        if ln.lstrip().startswith("- "):
            items = []
            while i < len(lines) and lines[i].lstrip().startswith("- "):
                items.append(f"<li>{_inline(lines[i].lstrip()[2:])}</li>"); i += 1
            body.append("<ul>" + "".join(items) + "</ul>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not lines[i].lstrip().startswith(("- ", "|")):
            para.append(_inline(lines[i])); i += 1
        cls = ' class="subject"' if para and (para[0].startswith("Objet :") or para[0].startswith("Subject:")) else ""
        body.append(f"<p{cls}>" + "<br>".join(para) + "</p>")
    css = ("body{margin:0;background:#F5F2EC;color:#1A1A1A;font:15px/1.55 -apple-system,'Helvetica Neue',Arial,sans-serif}"
           "main{max-width:860px;margin:40px auto;padding:48px 56px;background:#FBF9F5;box-shadow:0 1px 3px rgba(0,0,0,.08)}"
           "p{margin:0 0 12px}p.subject{font-size:13px;color:#6B6B6B;letter-spacing:.02em;border-bottom:1px solid #D9D4CA;padding-bottom:12px;margin-bottom:20px}"
           "ul{margin:0 0 12px;padding-left:20px}li{margin:2px 0}strong{font-weight:600}"
           "table{border-collapse:collapse;margin:8px 0 14px;font-size:13px;width:100%}"
           "th,td{border:1px solid #D9D4CA;padding:6px 8px;text-align:left;vertical-align:top}th{background:#1A1A1A;color:#fff;font-weight:600}")
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
            f"<style>{css}</style></head><body><main>{''.join(body)}</main></body></html>\n")


def add_deliverables(data, mission, lang):
    """« deliverables »: true or {"horizon": 14, "next_step": ..., "deadline": ...} -> a point « Deliverables due by
    dd/mm » added after the topics: late, due within the horizon, missing due dates (livrables/upcoming.py)."""
    import datetime as dt
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "upcoming", ROOT / "framework" / "departements" / "studio" / "generators" / "livrables" / "upcoming.py")
    U = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(U)
    opt = data["deliverables"] if isinstance(data["deliverables"], dict) else {}
    today = dt.date.fromisoformat(data["date"][:10]) if data.get("date") else None
    c = U.classify(U.load(prof.mission_dir(mission)), today, int(opt.get("horizon", 14)), lang)
    pt = {"title": U.title(c, lang), "situation": U.cr_text(c, lang)}
    if opt.get("next_step"):
        pt.update(next_step=opt["next_step"], deadline=opt.get("deadline", ""))
    else:
        pt["decision"] = True  # a status list: no next step of its own
    data.setdefault("points", []).append(pt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="JSON du call ; '-' = stdin")
    ap.add_argument("--mission", default=os.environ.get("PMF_MISSION", "demo"))
    ap.add_argument("--lang", choices=["fr", "en"], help="force la langue (sinon : champ lang du JSON, puis config du partenaire)")
    ap.add_argument("--html", metavar="OUT", help="ecrit aussi une page HTML autonome (livrable), sans rien envoyer")
    a = ap.parse_args()
    cfg = prof._load_yaml(prof.mission_dir(a.mission) / "partner-report.yml")
    if a.input != "-" and not Path(a.input).is_file():
        raise SystemExit(f"fichier d'entree introuvable : {a.input}")
    raw = sys.stdin.read() if a.input == "-" else Path(a.input).read_text(encoding="utf-8")
    data = json.loads(raw)
    if data.get("deliverables"):
        add_deliverables(data, a.mission, a.lang or data.get("lang") or
                         ((cfg.get("partners") or {}).get((data.get("partner") or "").lower()) or {}).get("lang", "fr"))
    text = render(data, cfg, a.lang)
    if a.html:
        lang = a.lang or data.get("lang") or "fr"
        Path(a.html).parent.mkdir(parents=True, exist_ok=True)
        Path(a.html).write_text(to_html(text, f"{data.get('meeting', '')} - {ddmm(data.get('date', ''))}", lang), encoding="utf-8")
    sys.stdout.write(text)
    sys.stderr.write("\n[cr-partenaire] rendu texte uniquement - RIEN n'est envoye. "
                     "Copie/colle dans ton client mail.\n")


if __name__ == "__main__":
    main()
