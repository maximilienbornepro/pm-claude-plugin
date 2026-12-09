#!/usr/bin/env python3
"""office-templates - the styled Office workbooks of a mission scaffold (RACI, Roadmap, Scope, Risks).

Builds presentable, ready-to-share workbooks in the mission's style: a dark header band with the
client's wordmark (or its logo PNG from identity.logos), serif titles, ivory banding, drop-down
lists, conditional colours, frozen headers, A4 print setup and an « À propos » sheet. Formula results
are stored in the file, so previews that do not recalculate (Quick Look, mail) show real values.

Style and content come from the mission:
  - profile.yml : name (client), team (owner = the TPM), key_dates.t0 (roadmap start), identity ;
  - identity.palette (JSON, optional) : colour overrides (NOIR, IVOIRE, SABLE...) ;
  - identity.logos : <client>-blanc.png / logo-blanc.png (or -noir) replaces the text wordmark ;
  - profiles/<mission>/office-templates.json (optional) : example rows, RACI roles and activities,
    roadmap items, scope lines. Missing keys fall back to generic examples.

    pm run office-templates <mission> --out <dir>            # plan (dry-run)
    pm run office-templates <mission> --out <dir> --apply    # writes the missing workbooks only

Needs openpyxl (+ Pillow for a logo). Builds NEW files only (create-if-absent) and refuses a
synchronised OneDrive/SharePoint folder: build locally, then copy into the synced folder.
"""
import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
import profile as prof  # noqa: E402

try:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule, CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:  # reported by main()
    Workbook = None

HERE = Path(__file__).resolve().parent


def _opaque(wb):
    """openpyxl writes 6-digit colours as ARGB with alpha 00. Excel on a desktop ignores the alpha, Excel for the web
    applies it: black bands and coloured cells come out white. Every colour is made opaque (FF) before saving."""
    from copy import copy
    from openpyxl.styles import Border, Color, PatternFill, Side

    def op(col):
        if col is not None and getattr(col, "type", None) == "rgb" and isinstance(col.rgb, str) \
                and len(col.rgb) == 8 and col.rgb.startswith("00"):
            return Color(rgb="FF" + col.rgb[2:])
        return col

    def f_fill(f):
        if f is None or not getattr(f, "fill_type", None):
            return copy(f) if f is not None else f
        return PatternFill(fill_type=f.fill_type, fgColor=op(f.fgColor), bgColor=op(f.bgColor))

    def f_font(f):
        if f is None:
            return f
        g = copy(f)  # a StyleProxy copies to the real Font
        if g.color is not None:
            g.color = op(g.color)
        return g

    def f_side(sd):
        return sd if sd is None or sd.color is None else Side(style=sd.style, color=op(sd.color))

    def f_border(b):
        return Border(left=f_side(b.left), right=f_side(b.right), top=f_side(b.top), bottom=f_side(b.bottom))
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.has_style:
                    c.fill, c.font, c.border = f_fill(c.fill), f_font(c.font), f_border(c.border)
        for rng in ws.conditional_formatting:
            for rule in rng.rules:
                if rule.dxf is not None:
                    if rule.dxf.fill is not None:
                        rule.dxf.fill = f_fill(rule.dxf.fill)
                    if rule.dxf.font is not None and rule.dxf.font.color is not None:
                        rule.dxf.font = f_font(rule.dxf.font)
        tc = ws.sheet_properties.tabColor
        if tc is not None:
            ws.sheet_properties.tabColor = op(tc)


if Workbook is not None and not getattr(Workbook.save, "_opaque", False):
    _save = Workbook.save

    def _save_opaque(self, filename):
        _opaque(self)
        return _save(self, filename)
    _save_opaque._opaque = True
    Workbook.save = _save_opaque

# Filled by configure() from the mission profile (+ optional profiles/<mission>/office-templates.json).
MISSION = CLIENT = OWNER = HEADER_RIGHT = MISSION_ID = ""
VERSION_DATE = T0 = date.today()
LOGO = None
C = {}
FILE_TAG = ""


def T(text):
    """Replace the <CLIENT> token of the generic texts by the mission's client name."""
    return text.replace("<CLIENT>", CLIENT).replace("<mission>", MISSION_ID) if isinstance(text, str) else text


def dt(value):
    """Date from 'YYYY-MM-DD', '+Nw' (N weeks after t0) or '+Nd' (N days after t0); empty stays None."""
    if not value:
        return None
    if isinstance(value, date):
        return value
    if value.startswith("+"):
        n = int(value[1:-1])
        return T0 + (timedelta(weeks=n) if value.endswith("w") else timedelta(days=n))
    return date.fromisoformat(value)


# ---------------------------------------------------------------- palette (default: black / ivory)
NOIR, ANTHRACITE, GRIS, GRIS_CLAIR = "000000", "2B2B2B", "7A7671", "B5AFA6"
IVOIRE, SABLE, FILET, BLANC = "F7F4EE", "E9E2D6", "D9D3C9", "FFFFFF"
NOIR_CF = "141414"  # conditional formats ignore pure black fills in Excel
# muted level colours (fill, text)
HAUT = ("EAD3CD", "7A2318")
MOYEN = ("EFE4CF", "6B4F18")
BAS = ("DDE4D7", "2E4A2A")

SERIF, SANS = "Georgia", "Arial"
PALETTE_KEYS = ("NOIR", "ANTHRACITE", "GRIS", "GRIS_CLAIR", "IVOIRE", "SABLE", "FILET")
BAR = "█" * 10  # wider than a week column: clipped by its neighbours, it reads as one continuous bar


# Cached results of formula cells, keyed by (sheet title, coordinate). openpyxl writes formulas
# without a value, so viewers that do not recalculate (Quick Look, previews) would show 0.
CACHE = {}


def fx(cell, formula, value):
    """Write a formula and remember the value it evaluates to with the initial data."""
    cell.value = formula
    CACHE[(cell.parent.title, cell.coordinate)] = value
    return cell


def inject_cache(path):
    """Store the cached results inside the saved workbook (sheets are sheetN.xml in creation order)."""
    import re
    import zipfile
    from openpyxl import load_workbook
    from xml.sax.saxutils import escape
    titles = load_workbook(path, read_only=True).sheetnames
    by_sheet = {}
    for (title, coord), v in CACHE.items():
        if title in titles:
            by_sheet.setdefault(f"xl/worksheets/sheet{titles.index(title) + 1}.xml", {})[coord] = v
    src = zipfile.ZipFile(path)
    items = [(i, src.read(i.filename)) for i in src.infolist()]
    src.close()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for info, data in items:
            vals = by_sheet.get(info.filename)
            if vals:
                xml = data.decode("utf-8")

                def sub(m):
                    coord = m.group(2)
                    if coord not in vals:
                        return m.group(0)
                    v = vals[coord]
                    if isinstance(v, str):
                        return f'<c{m.group(1)} t="str"{m.group(3)}><f>{m.group(4)}</f><v>{escape(v)}</v></c>'
                    return f'<c{m.group(1)}{m.group(3)}><f>{m.group(4)}</f><v>{v}</v></c>'
                xml = re.sub(r'<c( r="([A-Z]+[0-9]+)")([^>]*)><f>(.*?)</f><v\s*/></c>', sub, xml)
                data = xml.encode("utf-8")
            out.writestr(info, data)

# ---------------------------------------------------------------- language of the deliverables
# The builders write French; with profile.yml > lang: en, localize() translates every cell, formula,
# conditional format, drop-down list, sheet name and footer just before saving.
LANG = "fr"
EN = {
    "Jeux de données": "Test data sets", "Jeu de données": "Data set", "État du client": "Customer state",
    "Maison": "Maison", "Environnement": "Environment", "Volume proposé": "Proposed volume", "Nécessaire pour": "Needed by", "Sert à tester": "Used to test",
    "Jeux de données de test, un par ligne.": "Test data sets, one per line.", "avant chaque campagne de test": "before each test campaign",
    "Contacts": "Contacts", "Équipe": "Team", "Nom": "Name", "Rôle": "Role", "Société": "Company", "E-mail": "Email",
    "Téléphone": "Phone", "Contacts de la mission, une personne par ligne.": "Mission contacts, one person per line.",
    "à chaque arrivée ou départ": "at each arrival or departure",
    # sheets, titles, purposes, frequencies
    "Registre": "Register", "Matrice": "Matrix", "Périmètre": "Scope", "Synthèse": "Summary", "À propos": "About",
    "Registre des risques": "Risk register", "Matrice des risques": "Risk matrix", "Matrice RACI": "RACI matrix",
    "Synthèse du périmètre": "Scope summary", "Mode d'emploi du classeur": "How to use this workbook",
    "Risques de la mission, avec leur probabilité, leur impact, la parade et son porteur.":
        "Project risks, with their likelihood, impact, mitigation and owner.",
    "Nombre de risques ouverts par probabilité et impact (hors risques clos).":
        "Number of open risks by likelihood and impact (closed risks excluded).",
    "Qui fait quoi sur chaque activité de la mission.": "Who does what on each project activity.",
    "Extrait de la matrice RACI pour ce rôle.": "Extract of the RACI matrix for this role.",
    "Chantiers et jalons de la mission, à la semaine.": "Workstreams and milestones, week by week.",
    "Ce que la mission couvre, ce qu'elle exclut, et ce qui reste à arbitrer.":
        "What the project covers, what it excludes, and what is still to decide.",
    "Calculée à partir de l'onglet Périmètre.": "Computed from the Scope sheet.",
    "à chaque revue des sujets": "at each topics review", "automatique": "automatic",
    "à chaque changement d'organisation": "at each organisation change", "avec la matrice": "with the matrix",
    "chaque semaine": "weekly", "à chaque arbitrage": "at each decision",
    # column headers
    "Catégorie": "Category", "Risque": "Risk", "Probabilité": "Likelihood", "Criticité": "Criticality",
    "Détail et parade": "Detail and mitigation", "Porteur": "Owner", "Statut": "Status", "Échéance": "Due date",
    "Dernière revue": "Last review", "Activité": "Activity", "Contrôle": "Check", "Commentaire": "Comment",
    "Chantier / jalon": "Workstream / milestone", "Début": "Start", "Fin": "End", "Avancement": "Progress",
    "Domaine": "Area", "Exigence": "Requirement", "Priorité": "Priority", "Validé <CLIENT>": "Approved by <CLIENT>",
    "Validation <CLIENT>": "<CLIENT> approval", "Exigences": "Requirements", "Par statut": "By status",
    "Probabilité  ↓   /   Impact  →": "Likelihood  ↓   /   Impact  →",
    # drop-down values
    "Faible": "Low", "Moyen": "Medium", "Élevé": "High",
    "Organisation": "Organisation", "Sécurité": "Security", "Technique": "Technical", "Contractuel": "Contractual",
    "Qualité": "Quality", "Ouvert": "Open", "En traitement": "In progress", "Sous contrôle": "Under control",
    "Clos": "Closed", "Chantier": "Workstream", "Jalon": "Milestone", "À venir": "Planned", "En cours": "In progress",
    "En retard": "Late", "Fait": "Done", "Inclus": "In scope", "Exclu": "Out of scope", "À arbitrer": "To decide",
    "Ultérieure": "Later", "Indispensable": "Must have", "Important": "Should have", "Souhaitable": "Could have",
    "Hors V1": "Not in V1", "Oui": "Yes", "Non": "No", "En attente": "Pending",
    "A manquant": "A missing", "Plusieurs A": "Several A",
    # legends and notes
    "Criticité = probabilité × impact (Faible 1, Moyen 2, Élevé 3). Rouge : 6 et plus ; sable : 3 à 4 ; vert : 1 à 2.":
        "Criticality = likelihood × impact (Low 1, Medium 2, High 3). Red: 6 and above; sand: 3 to 4; green: 1 to 2.",
    "R = réalise  ·  A = décide et rend compte (un seul par activité)  ·  C = consulté  ·  I = informé  ·  A/R = décide et réalise":
        "R = Responsible  ·  A = Accountable (one per activity)  ·  C = Consulted  ·  I = Informed  ·  A/R = Accountable and responsible",
    "Barre noire = part réalisée (avancement) · gris = reste à faire · ◆ = jalon · colonne ivoire = semaine en cours":
        "Black bar = done (progress) · grey = remaining · ◆ = milestone · ivory column = current week",
    "Ce qu'il réalise (R)": "What they do (R)", "Ce dont il rend compte (A)": "What they are accountable for (A)",
    "Où il est consulté (C)": "Where they are consulted (C)", "Ce dont il est informé (I)": "What they are informed of (I)",
    # « À propos » sheets
    "À quoi sert ce classeur": "What this workbook is for", "Objet": "Purpose", "Où il vit": "Where it lives",
    "Mise à jour": "Updates", "Échelles": "Scales", "Règles": "Rules", "Un risque": "A risk",
    "Lecture par les outils": "Read by the tools", "Un seul A": "One A only", "Onglets par rôle": "Role sheets",
    "Rôles": "Roles", "Lien avec le planning": "Link with the planning", "Saisie": "Input", "Dates": "Dates",
    "Une exigence": "A requirement", "Validation": "Approval",
    "Recenser les risques de la mission <CLIENT>, les évaluer et suivre leur parade jusqu'à la clôture.":
        "List the <CLIENT> project risks, assess them and follow their mitigation until closure.",
    "SharePoint de la mission · 02 - Project Management / 06 - Risques. Partagé avec <CLIENT>.":
        "Project SharePoint · 02 - Project Management / 06 - Risques. Shared with <CLIENT>.",
    "À chaque revue des sujets (routine review-risks) et en comité.": "At each topics review (review-risks routine) and in steering committee.",
    "Faible : peu probable sur la mission · Moyen : plausible · Élevé : attendu sans action.":
        "Low: unlikely on this project · Medium: plausible · High: expected without action.",
    "Faible : gêne sans effet sur les jalons · Moyen : décale un jalon interne · Élevé : touche un jalon client, le budget ou la sécurité.":
        "Low: no effect on milestones · Medium: delays an internal milestone · High: hits a client milestone, the budget or security.",
    "Calculée : probabilité × impact, de 1 à 9. Ne pas saisir à la main.": "Computed: likelihood × impact, from 1 to 9. Do not type it.",
    "Ouvert → En traitement → Sous contrôle → Clos. Un risque clos reste dans le registre, barré.":
        "Open → In progress → Under control → Closed. A closed risk stays in the register, struck through.",
    "Un intitulé court qui dit ce qui peut arriver, une parade concrète et un porteur nommé.":
        "A short title saying what may happen, a concrete mitigation and a named owner.",
    "En-têtes en ligne 6, données à partir de la ligne 7 (profiles/<mission>/risks.yml). Ne pas insérer de lignes au-dessus.":
        "Headers on row 6, data from row 7 (profiles/<mission>/risks.yml). Do not insert rows above.",
    "Fixer qui réalise, décide, est consulté ou informé sur chaque activité de la mission.":
        "Set who does, decides, is consulted or informed on each project activity.",
    "SharePoint de la mission · 02 - Project Management / 02 - Gouvernance. Partagé et validé avec <CLIENT>.":
        "Project SharePoint · 02 - Project Management / 02 - Gouvernance. Shared and approved with <CLIENT>.",
    "À chaque changement d'organisation ; revue en comité de pilotage.": "At each organisation change; reviewed in steering committee.",
    "Chaque activité a exactement un A (ou A/R). La colonne Contrôle le vérifie.": "Each activity has exactly one A (or A/R). The Check column verifies it.",
    "Extraits de la matrice, régénérés avec elle : ne pas les modifier à la main.": "Extracts of the matrix, rebuilt with it: do not edit them by hand.",
    "Les rôles côté <CLIENT> sont à confirmer en cadrage.": "<CLIENT> roles are to be confirmed during scoping.",
    "Donner la vue d'ensemble des chantiers et jalons de la mission, partagée avec <CLIENT> et reprise dans les supports de comité.":
        "Give the overall view of workstreams and milestones, shared with <CLIENT> and used in committee decks.",
    "SharePoint de la mission · 02 - Project Management / 03 - Roadmap.": "Project SharePoint · 02 - Project Management / 03 - Roadmap.",
    "Le planning détaillé est le Gantt Excel du dossier 04 - Planning. Cette roadmap en est la vue client, au niveau chantier, rangée par sections.":
        "The detailed planning is the Excel Gantt in folder 04 - Planning. This roadmap is its client view, by workstream, grouped in sections.",
    "Chaque semaine, après le point hebdo.": "Every week, after the weekly meeting.",
    "Un chantier a un début et une fin ; un jalon n'a qu'une date de fin. Les barres et les ◆ se dessinent seuls.":
        "A workstream has a start and an end; a milestone only has an end date. Bars and ◆ draw themselves.",
    "Les dates au-delà du cadrage sont des hypothèses de départ, à remplacer.": "Dates beyond scoping are starting assumptions, to replace.",
    "Arrêter avec <CLIENT> le périmètre de la mission : inclus, exclu, à arbitrer, et la version visée.":
        "Agree the project scope with <CLIENT>: in scope, out of scope, to decide, and the target version.",
    "SharePoint de la mission · 02 - Project Management / 05 - Perimetre. Document de référence contractuel.":
        "Project SharePoint · 02 - Project Management / 05 - Perimetre. Contractual reference document.",
    "À chaque arbitrage ; validé par le sponsor avant la GATE 1.": "At each decision; approved by the sponsor before GATE 1.",
    "Une ligne = une exigence vérifiable, avec sa source (atelier, cahier des charges, mail…).":
        "One row = one verifiable requirement, with its source (workshop, specification, email…).",
    "La colonne « Validé <CLIENT> » ne passe à Oui que sur accord écrit du sponsor ou du Product Owner.":
        "The « Approved by <CLIENT> » column turns to Yes only on written approval from the sponsor or the Product Owner.",
}
EN_SHEETS = {k: EN[k] for k in ("Registre", "Matrice", "Périmètre", "Synthèse", "À propos", "Contacts", "Jeux de données")}
EN_PHRASES = [("  ·  Propriétaire : ", "  ·  Owner: "), ("  ·  Mise à jour : ", "  ·  Updated: "),
              ("  ·  Version du ", "  ·  Version of "), ("  ·  Confidentiel", "  ·  Confidential"),
              ("  ·  Les lignes fournies sont des exemples à remplacer", "  ·  Rows provided are examples to replace"),
              (" · Confidentiel", " · Confidential"), ("à confirmer", "to be confirmed")]
EN_MONTHS = dict(zip(["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
                     ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]))
FR_OF = {v: k for k, v in EN.items()}


def _en_text(v):
    import re
    if not isinstance(v, str) or not v:
        return v
    key = v.replace(CLIENT, "<CLIENT>") if CLIENT else v
    if key in EN:
        return T(EN[key])
    if v.startswith("="):  # formula: quoted literals and sheet references
        def lit(m):
            t = m.group(1)
            if t.endswith(" : ") and t[:-3] in EN:  # "Ouvert : "&COUNTIF(...)
                return '"' + EN[t[:-3]] + ': "'
            if t.startswith("<>") and t[2:] in EN:  # "<>Clos"
                return '"<>' + EN[t[2:]] + '"'
            return '"' + EN.get(t, t) + '"'
        v = re.sub(r'"([^"]*)"', lit, v)
        for fr, en in EN_SHEETS.items():
            v = v.replace(f"{fr}!", f"'{en}'!" if " " in en else f"{en}!")
        return v
    for fr, en in EN_PHRASES:
        v = v.replace(fr, en)
    m = re.fullmatch(r"(.+) : (\d+)", v)
    if m and m.group(1) in EN:
        return f"{EN[m.group(1)]}: {m.group(2)}"
    m = re.fullmatch(r"(\S+) (\d\d)", v)
    if m and m.group(1) in EN_MONTHS:
        return f"{EN_MONTHS[m.group(1)]} {m.group(2)}"
    for fr, en in EN.items():  # « Mise à jour : chaque semaine » style tails inside the meta line
        if len(fr) > 6 and f": {fr}" in v:
            v = v.replace(f": {fr}", f": {en}")
    return v


def localize(wb):
    """Translate the finished workbook to English when the mission's deliverables are in English."""
    if LANG != "en":
        return
    for ws in wb.worksheets:
        old = ws.title
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    c.value = _en_text(c.value)
        for rng in ws.conditional_formatting:
            for rule in rng.rules:
                rule.formula = [_en_text("=" + f)[1:] for f in (rule.formula or [])]
        for dv in ws.data_validations.dataValidation:
            if dv.formula1 and dv.formula1.startswith('"'):
                dv.formula1 = '"' + ",".join(EN.get(x, x) for x in dv.formula1.strip('"').split(",")) + '"'
        ws.oddFooter.left.text = _en_text(ws.oddFooter.left.text or "")
        ws.title = EN_SHEETS.get(old, ws.title)
        for key in [k for k in CACHE if k[0] == old]:
            v = CACHE.pop(key)
            CACHE[(ws.title, key[1])] = _en_text(v) if isinstance(v, str) else v


def to_french_values(content):
    """English content (lang: en) is mapped back to the builders' French vocabulary; localize() reverses it."""
    fields = ("probabilite", "impact", "statut", "categorie", "type", "perimetre", "version", "priorite", "valide")
    for key in ("risks", "roadmap", "scope"):
        for x in content.get(key, []):
            for f in fields:
                if isinstance(x.get(f), str) and x[f] in FR_OF:
                    x[f] = FR_OF[x[f]]
    return content


def fill(c):
    return PatternFill("solid", start_color=c, end_color=c)


def font(size=10, bold=False, color=ANTHRACITE, italic=False, name=None):
    name = name or SANS  # resolved at call time: the profile may set the client font
    return Font(name=name, size=size, bold=bold, color=color, italic=italic)


if Workbook is not None:
    HAIR = Side(style="hair", color=FILET)
    THIN = Side(style="thin", color=FILET)
    BLACK = Side(style="thin", color=NOIR)
    CELL_BORDER = Border(bottom=THIN)
    WRAP_TOP = Alignment(wrap_text=True, vertical="top")
    CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


# ---------------------------------------------------------------- shared building blocks
def band(ws, ncols, title, purpose, freq, examples=True):
    """Black header band with the wordmark, then title / purpose / meta lines (rows 1-5)."""
    last = L(ncols)
    for r, h in ((1, 40), (2, 34), (3, 20), (4, 18), (5, 8)):
        ws.row_dimensions[r].height = h
    for c in range(1, ncols + 1):
        ws.cell(1, c).fill = fill(NOIR)
        ws.cell(5, c).border = Border(bottom=BLACK)
    logo = LOGO
    if logo:
        from openpyxl.drawing.image import Image
        img = Image(str(logo))
        ratio = 30 / img.height
        img.height, img.width = 30, int(img.width * ratio)
        ws.add_image(img, "A1")
    else:
        ws["A1"] = " ".join(CLIENT.upper())
        ws["A1"].font = Font(name=SERIF, size=17, color=BLANC)
        ws["A1"].alignment = Alignment(vertical="center", indent=1)
    ws.cell(1, ncols).value = HEADER_RIGHT
    ws.cell(1, ncols).font = Font(name=SANS, size=9, color=SABLE)
    ws.cell(1, ncols).alignment = Alignment(horizontal="right", vertical="center")

    ws["A2"] = T(title)
    ws["A2"].font = Font(name=SERIF, size=20, color=NOIR)
    ws["A2"].alignment = Alignment(vertical="bottom", indent=1)
    ws["A3"] = T(purpose)
    ws["A3"].font = font(10, color=GRIS, italic=True)
    ws["A3"].alignment = Alignment(indent=1)
    meta = (f"Mission {MISSION}  ·  Propriétaire : {OWNER or 'à confirmer'}  ·  Mise à jour : {freq}  ·  "
            f"Version du {VERSION_DATE:%d/%m/%Y}  ·  Confidentiel")
    if examples:
        meta += "  ·  Les lignes fournies sont des exemples à remplacer"
    ws["A4"] = meta
    ws["A4"].font = font(8, color=GRIS)
    ws["A4"].alignment = Alignment(indent=1)
    for r in (2, 3, 4):
        ws.merge_cells(f"A{r}:{last}{r}")


def header_row(ws, row, labels, height=30):
    ws.row_dimensions[row].height = height
    for i, lab in enumerate(labels, 1):
        c = ws.cell(row, i, T(lab))
        c.fill = fill(NOIR)
        c.font = font(9, bold=True, color=BLANC)
        c.alignment = CENTER if i > 1 else Alignment(vertical="center", wrap_text=True, indent=1)


def body_cell(c, center=False):
    c.font = font(10)
    c.border = CELL_BORDER
    c.alignment = CENTER if center else Alignment(wrap_text=True, vertical="center", indent=1)


def zebra(ws, rng, first_row):
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f"MOD(ROW()-{first_row},2)=1"], fill=fill(IVOIRE)))


def level_colors(ws, rng, high, mid, low):
    for val, (bg, fg) in ((high, HAUT), (mid, MOYEN), (low, BAS)):
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{val}"'],
                                                      fill=fill(bg), font=Font(name=SANS, color=fg, bold=True)))


def dropdown(ws, rng, values):
    dv = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=True)
    dv.error, dv.errorTitle = "Choisir une valeur de la liste.", "Valeur non prévue"
    ws.add_data_validation(dv)
    dv.add(rng)


def finish(ws, ncols, freeze, landscape=True, print_rows=None):
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 100
    ws.freeze_panes = None  # no frozen rows or columns (user preference, 03/12/2026); `freeze` kept for compatibility
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.oddFooter.left.text = f"{MISSION} · Confidentiel"
    ws.oddFooter.left.size = 8
    ws.oddFooter.right.text = "Page &P / &N"
    ws.oddFooter.right.size = 8
    if print_rows:
        ws.print_title_rows = print_rows
    ws.sheet_properties.tabColor = NOIR


def about_sheet(wb, title, rows, freq):
    ws = wb.create_sheet("À propos")
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 96
    band(ws, 2, title, "Mode d'emploi du classeur", freq, examples=False)
    r = 7
    for k, v in rows:
        if k is None:  # section title
            ws.cell(r, 1, T(v)).font = Font(name=SERIF, size=13, color=NOIR)
            ws.row_dimensions[r].height = 26
            ws.cell(r, 1).alignment = Alignment(vertical="bottom", indent=1)
            ws.cell(r, 1).border = ws.cell(r, 2).border = Border(bottom=BLACK)
        else:
            a, b = ws.cell(r, 1, T(k)), ws.cell(r, 2, T(v))
            a.font, b.font = font(10, bold=True), font(10)
            a.alignment = Alignment(vertical="top", indent=1, wrap_text=True)
            b.alignment = WRAP_TOP
            a.border = b.border = CELL_BORDER
            ws.row_dimensions[r].height = max(18, 15 * (1 + len(str(v)) // 95))
        r += 1
    finish(ws, 2, "A6", landscape=False)
    ws.sheet_properties.tabColor = GRIS_CLAIR
    return ws


def props(wb, title, subject):
    wb.properties.title = f"{title} · {MISSION}"
    wb.properties.subject = subject
    wb.properties.creator = f"{MISSION} · {HEADER_RIGHT}"
    wb.properties.keywords = f"{MISSION}; pilotage; {title}"


# ---------------------------------------------------------------- 1. Risks
def build_risks(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Registre"
    cols = [("ID", 8), ("Catégorie", 14), ("Risque", 42), ("Probabilité", 15), ("Impact", 13),
            ("Criticité", 13), ("Détail et parade", 52), ("Porteur", 18), ("Statut", 16),
            ("Échéance", 14), ("Dernière revue", 16)]
    n = len(cols)
    band(ws, n, "Registre des risques", "Risques de la mission, avec leur probabilité, leur impact, la parade et son porteur.", "à chaque revue des sujets", examples="risks" not in C.get("donnees_reelles", []))
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = w
    header_row(ws, 6, [c for c, _ in cols])
    rows = [(x["id"], x["categorie"], x["risque"], x["probabilite"], x["impact"], x["detail"], x["porteur"],
             x["statut"], dt(x.get("echeance")), dt(x.get("revue")) or VERSION_DATE) for x in C["risks"]]
    first, last = 7, 56
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 42
        for c in range(1, n + 1):
            body_cell(ws.cell(r, c), center=c in (1, 4, 5, 6, 9, 10, 11))
        fx(ws.cell(r, 6), f'=IF(OR(D{r}="",E{r}=""),"",'
                          f'MATCH(D{r},{{"Faible","Moyen","Élevé"}},0)*MATCH(E{r},{{"Faible","Moyen","Élevé"}},0))', "")
        for c in (10, 11):
            ws.cell(r, c).number_format = "dd/mm/yyyy"
    lv = {"Faible": 1, "Moyen": 2, "Élevé": 3}
    for i, row in enumerate(rows):
        r = first + i
        for c, v in zip((1, 2, 3, 4, 5, 7, 8, 9, 10, 11), row):
            ws.cell(r, c).value = v
        CACHE[(ws.title, f"F{r}")] = lv[row[3]] * lv[row[4]]
    level_colors(ws, f"D{first}:E{last}", "Élevé", "Moyen", "Faible")
    for cond, (bg, fg) in ((f"F{first}>=6", HAUT), (f"F{first}>=3", MOYEN), (f"F{first}>=1", BAS)):
        ws.conditional_formatting.add(f"F{first}:F{last}", FormulaRule(
            formula=[f"AND(ISNUMBER(F{first}),{cond})"], fill=fill(bg), font=Font(name=SANS, bold=True, color=fg), stopIfTrue=True))
    ws.conditional_formatting.add(f"A{first}:{L(n)}{last}", FormulaRule(formula=[f'$I{first}="Clos"'], font=Font(name=SANS, color=GRIS_CLAIR, strike=True)))
    dropdown(ws, f"D{first}:E{last}", ["Faible", "Moyen", "Élevé"])
    dropdown(ws, f"B{first}:B{last}", ["Organisation", "Planning", "Périmètre", "Sécurité", "Technique", "Contractuel", "Qualité"])
    dropdown(ws, f"I{first}:I{last}", ["Ouvert", "En traitement", "Sous contrôle", "Clos"])
    zebra(ws, f"A{first}:{L(n)}{last}", first)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    finish(ws, n, "D7", print_rows="6:6")

    # heat map
    hm = wb.create_sheet("Matrice")
    band(hm, 6, "Matrice des risques", "Nombre de risques ouverts par probabilité et impact (hors risques clos).", "automatique", examples=False)
    for col, w in zip("ABCDEF", (22, 18, 18, 18, 4, 30)):
        hm.column_dimensions[col].width = w
    hm["A7"], hm["B6"] = "Probabilité  ↓   /   Impact  →", None
    hm["A7"].font = font(9, bold=True, color=GRIS)
    levels = ["Faible", "Moyen", "Élevé"]
    for j, imp in enumerate(levels):
        c = hm.cell(7, 2 + j, imp)
        c.fill, c.font, c.alignment = fill(NOIR), font(10, True, BLANC), CENTER
    hm.row_dimensions[7].height = 26
    for i, prob in enumerate(reversed(levels)):
        r = 8 + i
        hm.row_dimensions[r].height = 58
        c = hm.cell(r, 1, prob)
        c.fill, c.font, c.alignment = fill(NOIR), font(10, True, BLANC), CENTER
        for j, imp in enumerate(levels):
            score = (3 - i) * (j + 1)
            bg, fg = HAUT if score >= 6 else MOYEN if score >= 3 else BAS
            cell = fx(hm.cell(r, 2 + j), f'=COUNTIFS(Registre!$D$7:$D$56,"{prob}",Registre!$E$7:$E$56,"{imp}",Registre!$I$7:$I$56,"<>Clos")',
                      sum(1 for x in rows if x[3] == prob and x[4] == imp and x[7] != "Clos"))
            cell.fill, cell.font, cell.alignment = fill(bg), Font(name=SERIF, size=24, color=fg), CENTER
            cell.border = Border(left=Side(style="medium", color=BLANC), right=Side(style="medium", color=BLANC),
                                 top=Side(style="medium", color=BLANC), bottom=Side(style="medium", color=BLANC))
    hm["F7"] = "Par statut"
    hm["F7"].font = Font(name=SERIF, size=13, color=NOIR)
    for k, st in enumerate(["Ouvert", "En traitement", "Sous contrôle", "Clos"]):
        r = 8 + k
        fx(hm.cell(r, 6), f'="{st} : "&COUNTIF(Registre!$I$7:$I$56,"{st}")', f"{st} : {sum(1 for x in rows if x[7] == st)}")
        hm.cell(r, 6).font = font(11)
        hm.cell(r, 6).alignment = Alignment(vertical="center", indent=1)
        hm.cell(r, 6).border = CELL_BORDER
    hm["A12"] = "Criticité = probabilité × impact (Faible 1, Moyen 2, Élevé 3). Rouge : 6 et plus ; sable : 3 à 4 ; vert : 1 à 2."
    hm["A12"].font = font(9, color=GRIS, italic=True)
    hm.merge_cells("A12:F12")
    finish(hm, 6, "A6", landscape=True)

    about_sheet(wb, "Registre des risques", [
        (None, "À quoi sert ce classeur"),
        ("Objet", "Recenser les risques de la mission <CLIENT>, les évaluer et suivre leur parade jusqu'à la clôture."),
        ("Où il vit", "SharePoint de la mission · 02 - Project Management / 06 - Risques. Partagé avec <CLIENT>."),
        ("Mise à jour", "À chaque revue des sujets (routine review-risks) et en comité."),
        (None, "Échelles"),
        ("Probabilité", "Faible : peu probable sur la mission · Moyen : plausible · Élevé : attendu sans action."),
        ("Impact", "Faible : gêne sans effet sur les jalons · Moyen : décale un jalon interne · Élevé : touche un jalon client, le budget ou la sécurité."),
        ("Criticité", "Calculée : probabilité × impact, de 1 à 9. Ne pas saisir à la main."),
        ("Statut", "Ouvert → En traitement → Sous contrôle → Clos. Un risque clos reste dans le registre, barré."),
        (None, "Règles"),
        ("Un risque", "Un intitulé court qui dit ce qui peut arriver, une parade concrète et un porteur nommé."),
        ("Lecture par les outils", "En-têtes en ligne 6, données à partir de la ligne 7 (profiles/<mission>/risks.yml). Ne pas insérer de lignes au-dessus."),
    ], "à chaque revue des sujets")
    props(wb, "Registre des risques", "Risques de la mission")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- 2. RACI
def build_raci(path):
    ROLES = C["raci"]["roles"]
    ACTIVITIES = [(p["phase"], [(a["activite"], a["valeurs"]) for a in p["activites"]]) for p in C["raci"]["phases"]]
    wb = Workbook()
    ws = wb.active
    ws.title = "RACI"
    labels = ["Activité"] + ROLES + ["Contrôle", "Commentaire"]
    n = len(labels)
    band(ws, n, "Matrice RACI", "Qui fait quoi sur chaque activité de la mission.", "à chaque changement d'organisation", examples="raci" not in C.get("donnees_reelles", []))
    ws.column_dimensions["A"].width = 40
    for i in range(2, 2 + len(ROLES)):
        ws.column_dimensions[L(i)].width = 14
    ws.column_dimensions[L(n - 1)].width = 14
    ws.column_dimensions[L(n)].width = 34
    header_row(ws, 6, labels, height=44)
    r = 7
    role_cols = f"B{{r}}:{L(1 + len(ROLES))}{{r}}"
    for phase, acts in ACTIVITIES:
        ws.row_dimensions[r].height = 22
        for c in range(1, n + 1):
            ws.cell(r, c).fill = fill(SABLE)
            ws.cell(r, c).border = Border(bottom=THIN)
        ws.cell(r, 1, phase).font = Font(name=SERIF, size=11, color=NOIR)
        ws.cell(r, 1).alignment = Alignment(vertical="center", indent=1)
        r += 1
        for act, vals in acts:
            ws.row_dimensions[r].height = 26
            body_cell(ws.cell(r, 1, act))
            for j, v in enumerate(vals):
                body_cell(ws.cell(r, 2 + j, v), center=True)
            rc = role_cols.format(r=r)
            na = sum(v in ("A", "A/R") for v in vals)
            if len(ROLES) > 1:  # the single-A check means nothing for a one-role matrix
                fx(ws.cell(r, n - 1), f'=IF(OR($A{r}="",COUNTA({rc})=0),"",IF(COUNTIF({rc},"A")+COUNTIF({rc},"A/R")=1,"OK",'
                                      f'IF(COUNTIF({rc},"A")+COUNTIF({rc},"A/R")=0,"A manquant","Plusieurs A")))',
                   "" if not any(vals) else "OK" if na == 1 else "A manquant" if na == 0 else "Plusieurs A")
            body_cell(ws.cell(r, n - 1), center=True)
            ws.cell(r, n - 1).font = font(9, color=GRIS)
            body_cell(ws.cell(r, n))
            r += 1
    for _ in range(8):  # spare rows for new activities
        ws.row_dimensions[r].height = 26
        for c in range(1, n + 1):
            body_cell(ws.cell(r, c), center=1 < c < n)
        r += 1
    last = r - 1
    grid = f"B7:{L(1 + len(ROLES))}{last}"
    styles = {"A": (NOIR_CF, BLANC), "A/R": (NOIR_CF, BLANC), "R": (ANTHRACITE, BLANC), "C": (SABLE, ANTHRACITE), "I": (IVOIRE, GRIS)}
    for val, (bg, fg) in styles.items():
        ws.conditional_formatting.add(grid, CellIsRule(operator="equal", formula=[f'"{val}"'], fill=fill(bg),
                                                       font=Font(name=SANS, bold=val != "I", color=fg)))
    ws.conditional_formatting.add(f"{L(n-1)}7:{L(n-1)}{last}", CellIsRule(operator="notEqual", formula=['"OK"'],
                                  font=Font(name=SANS, bold=True, color=HAUT[1])))
    dropdown(ws, grid, ["R", "A", "C", "I", "A/R", "TBD", "—"])
    legend_row = last + 2
    ws.cell(legend_row, 1, "R = réalise  ·  A = décide et rend compte (un seul par activité)  ·  C = consulté  ·  I = informé  ·  A/R = décide et réalise").font = font(9, color=GRIS, italic=True)
    ws.merge_cells(start_row=legend_row, start_column=1, end_row=legend_row, end_column=n)
    finish(ws, n, "B7", print_rows="6:6")

    # one extract sheet per role (static, regenerated by this script)
    for k, role in enumerate(ROLES):
        name = role.split(" (")[0].replace("/", "-").replace("·", "-")[:28]
        rs = wb.create_sheet(name)
        band(rs, 2, role, "Extrait de la matrice RACI pour ce rôle.", "avec la matrice", examples="raci" not in C.get("donnees_reelles", []))
        rs.column_dimensions["A"].width = 30
        rs.column_dimensions["B"].width = 70
        r = 7
        for letter, title in (("R", "Ce qu'il réalise (R)"), ("A", "Ce dont il rend compte (A)"),
                              ("C", "Où il est consulté (C)"), ("I", "Ce dont il est informé (I)")):
            rs.cell(r, 1, title).font = Font(name=SERIF, size=12, color=NOIR)
            rs.cell(r, 1).border = rs.cell(r, 2).border = Border(bottom=BLACK)
            rs.row_dimensions[r].height = 26
            rs.cell(r, 1).alignment = Alignment(vertical="bottom", indent=1)
            r += 1
            items = [(ph, a) for ph, acts in ACTIVITIES for a, v in acts if letter in v[k].split("/")]
            for ph, a in items or [("", "—")]:
                body_cell(rs.cell(r, 1, ph))
                rs.cell(r, 1).font = font(9, color=GRIS)
                body_cell(rs.cell(r, 2, a))
                r += 1
            r += 1
        finish(rs, 2, "A6", landscape=False)
        rs.sheet_properties.tabColor = SABLE

    about_sheet(wb, "Matrice RACI", [
        (None, "À quoi sert ce classeur"),
        ("Objet", "Fixer qui réalise, décide, est consulté ou informé sur chaque activité de la mission."),
        ("Où il vit", "SharePoint de la mission · 02 - Project Management / 02 - Gouvernance. Partagé et validé avec <CLIENT>."),
        ("Mise à jour", "À chaque changement d'organisation ; revue en comité de pilotage."),
        (None, "Règles"),
        ("Un seul A", "Chaque activité a exactement un A (ou A/R). La colonne Contrôle le vérifie."),
        ("Onglets par rôle", "Extraits de la matrice, régénérés avec elle : ne pas les modifier à la main."),
        ("Rôles", C["raci"].get("note_roles", "Les rôles côté <CLIENT> sont à confirmer en cadrage.")),
    ], "à chaque changement d'organisation")
    props(wb, "Matrice RACI", "Rôles et responsabilités")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- 3. Roadmap
def build_roadmap(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Roadmap"
    fixed = [("Chantier / jalon", 34), ("Type", 9), ("Porteur", 15), ("Début", 11), ("Fin", 11), ("Statut", 13), ("Avancement", 11)]
    first_day = dt(C.get("roadmap_start")) or T0
    start = first_day - timedelta(days=first_day.weekday())  # Monday of the first week shown
    weeks = [start + timedelta(weeks=i) for i in range(int(C.get("roadmap_weeks", 30)))]
    nf = len(fixed)
    n = nf + len(weeks)
    band(ws, n, "Roadmap", "Chantiers et jalons de la mission, à la semaine.", "chaque semaine",
         examples="roadmap" not in C.get("donnees_reelles", []))
    for i, (_, w) in enumerate(fixed, 1):
        ws.column_dimensions[L(i)].width = w
    for j in range(len(weeks)):
        ws.column_dimensions[L(nf + 1 + j)].width = 4.2
    header_row(ws, 6, [c for c, _ in fixed] + [""] * len(weeks), height=34)
    # month band on row 5? keep row 5 as rule; months go in row 6 merged, week numbers in row 7
    months = {}
    for j, d in enumerate(weeks):
        months.setdefault((d.year, d.month), []).append(nf + 1 + j)
    mnames = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    for (y, m), cols_ in months.items():
        c = ws.cell(6, cols_[0], f"{mnames[m-1]} {str(y)[2:]}")
        if len(cols_) > 1:
            ws.merge_cells(start_row=6, start_column=cols_[0], end_row=6, end_column=cols_[-1])
        c.alignment = CENTER
        c.font = font(9, True, BLANC)
        for cc in cols_:
            ws.cell(6, cc).border = Border(left=Side(style="thin", color=ANTHRACITE) if cc == cols_[0] else None)
    ws.row_dimensions[7].height = 16
    for j, d in enumerate(weeks):
        c = ws.cell(7, nf + 1 + j, d)
        c.number_format = "dd"
        c.font = font(7, color=GRIS)
        c.alignment = CENTER
        c.border = Border(bottom=BLACK)
    for i in range(1, nf + 1):
        ws.cell(7, i).border = Border(bottom=BLACK)
        ws.merge_cells(start_row=6, start_column=i, end_row=7, end_column=i)
    # lines: a section header (str) each time the item's "section" changes, then the item itself
    lines, current = [], None
    for x in C["roadmap"]:
        sec = x.get("section")
        if sec and sec != current:
            lines.append(sec)
            current = sec
        lines.append((x["nom"], x["type"], x.get("porteur", ""), dt(x.get("debut")), dt(x.get("fin")),
                      x.get("statut", "À venir"), x.get("avancement", 0)))
    first = 8
    last = max(30, first + len(lines) + 5)
    wl, wr = L(nf + 1), L(n)
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 24
        for c in range(1, nf + 1):
            body_cell(ws.cell(r, c), center=c > 1)
        ws.cell(r, 4).number_format = ws.cell(r, 5).number_format = "dd/mm/yy"
        ws.cell(r, 7).number_format = "0%"
        for j in range(len(weeks)):
            col = L(nf + 1 + j)
            cell = ws.cell(r, nf + 1 + j)
            fx(cell, f'=IF($B{r}="Jalon",IF(AND($E{r}<>"",$E{r}>={col}$7,$E{r}<{col}$7+7),"◆",""),'
                     f'IF(AND($B{r}="Chantier",$D{r}<>"",{col}$7+6>=$D{r},{col}$7<=$E{r}),BAR,""))'.replace("BAR", f'"{BAR}"'), "")
            cell.font = Font(name=SANS, size=10, color=NOIR)
            cell.alignment = CENTER
            cell.border = Border(bottom=HAIR, left=HAIR if weeks[j].day <= 7 else None)
    for i, it in enumerate(lines):
        r = first + i
        if isinstance(it, str):  # section header row: sand band, no timeline formula
            ws.row_dimensions[r].height = 22
            for c in range(1, n + 1):
                cell = ws.cell(r, c)
                cell.value = None
                CACHE.pop((ws.title, cell.coordinate), None)
                cell.fill = fill(SABLE)
                cell.border = Border(bottom=THIN)
            ws.cell(r, 1, it).font = Font(name=SERIF, size=11, color=NOIR)
            ws.cell(r, 1).alignment = Alignment(vertical="center", indent=1)
            continue
        for c, v in enumerate(it, 1):
            ws.cell(r, c).value = v
        name, kind, _, d0, d1, _, prog = it
        for j, wk in enumerate(weeks):
            cell = ws.cell(r, nf + 1 + j)
            if not d1:
                continue
            if kind == "Jalon" and wk <= d1 < wk + timedelta(days=7):
                CACHE[(ws.title, cell.coordinate)] = "◆"
            elif kind == "Chantier" and d0 and wk + timedelta(days=6) >= d0 and wk <= d1:
                done = prog > 0 and wk < d0 + timedelta(days=((d1 - d0).days + 1) * prog)
                CACHE[(ws.title, cell.coordinate)] = BAR
                # static look for viewers without conditional formats; Excel's rules take over
                cell.font = Font(name=SANS, size=10, color=NOIR_CF if done else GRIS_CLAIR)
                cell.alignment = Alignment(horizontal="center", vertical="center")
    rng = f"{wl}{first}:{wr}{last}"
    # bars: done part black, rest anthracite-light; today column ivory
    ws.conditional_formatting.add(rng, FormulaRule(
        formula=[f'AND($B{first}="Chantier",$D{first}<>"",{wl}$7+6>=$D{first},{wl}$7<=$E{first},$G{first}>0,{wl}$7<$D{first}+($E{first}-$D{first}+1)*$G{first})'],
        fill=fill(NOIR_CF), font=Font(name=SANS, color=NOIR_CF), stopIfTrue=True))
    ws.conditional_formatting.add(rng, FormulaRule(
        formula=[f'AND($B{first}="Chantier",$D{first}<>"",{wl}$7+6>=$D{first},{wl}$7<=$E{first})'],
        fill=fill(GRIS_CLAIR), font=Font(name=SANS, color=GRIS_CLAIR), stopIfTrue=True))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'AND($B{first}<>"",TODAY()>={wl}$7,TODAY()<{wl}$7+7)'], fill=fill(IVOIRE)))
    ws.conditional_formatting.add(f"{wl}7:{wr}7", FormulaRule(formula=[f"AND(TODAY()>={wl}$7,TODAY()<{wl}$7+7)"],
                                  fill=fill(NOIR_CF), font=Font(name=SANS, size=7, bold=True, color=BLANC)))
    ws.conditional_formatting.add(f"A{first}:A{last}", FormulaRule(formula=[f'$B{first}="Jalon"'], font=Font(name=SANS, italic=True, color=ANTHRACITE)))
    ws.conditional_formatting.add(f"F{first}:F{last}", CellIsRule(operator="equal", formula=['"En retard"'], fill=fill(HAUT[0]), font=Font(name=SANS, bold=True, color=HAUT[1])))
    ws.conditional_formatting.add(f"F{first}:F{last}", CellIsRule(operator="equal", formula=['"Fait"'], font=Font(name=SANS, color=GRIS)))
    dropdown(ws, f"B{first}:B{last}", ["Chantier", "Jalon"])
    dropdown(ws, f"F{first}:F{last}", ["À venir", "En cours", "En retard", "Fait"])
    lg = last + 2
    ws.cell(lg, 1, "Barre noire = part réalisée (avancement) · gris = reste à faire · ◆ = jalon · colonne ivoire = semaine en cours").font = font(9, color=GRIS, italic=True)
    finish(ws, n, f"{L(nf+1)}8", print_rows="6:7")

    about_sheet(wb, "Roadmap", [
        (None, "À quoi sert ce classeur"),
        ("Objet", "Donner la vue d'ensemble des chantiers et jalons de la mission, partagée avec <CLIENT> et reprise dans les supports de comité."),
        ("Où il vit", "SharePoint de la mission · 02 - Project Management / 03 - Roadmap."),
        ("Lien avec le planning", "Le planning détaillé est le Gantt Excel du dossier 04 - Planning. Cette roadmap en est la vue client, au niveau chantier, rangée par sections."),
        ("Mise à jour", "Chaque semaine, après le point hebdo."),
        (None, "Règles"),
        ("Saisie", "Un chantier a un début et une fin ; un jalon n'a qu'une date de fin. Les barres et les ◆ se dessinent seuls."),
        ("Dates", "Les dates au-delà du cadrage sont des hypothèses de départ, à remplacer."),
    ], "chaque semaine")
    props(wb, "Roadmap", "Chantiers et jalons")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- 4. Scope
def build_scope(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Périmètre"
    cols = [("ID", 8), ("Domaine", 18), ("Exigence", 38), ("Description", 48), ("Périmètre", 15),
            ("Version", 12), ("Priorité", 15), ("Source", 16), ("Validé <CLIENT>", 16), ("Commentaire", 30)]
    n = len(cols)
    band(ws, n, "Périmètre", "Ce que la mission couvre, ce qu'elle exclut, et ce qui reste à arbitrer.", "à chaque arbitrage", examples="scope" not in C.get("donnees_reelles", []))
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = w
    header_row(ws, 6, [c for c, _ in cols])
    rows = [(x["id"], x["domaine"], x["exigence"], x.get("description", ""), x["perimetre"], x["version"],
             x["priorite"], x.get("source", ""), x.get("valide", "En attente"), x.get("commentaire", "")) for x in C["scope"]]
    first, last = 7, 106
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 34
        for c in range(1, n + 1):
            body_cell(ws.cell(r, c), center=c in (1, 5, 6, 7, 9))
    for i, row in enumerate(rows):
        for c, v in enumerate(row, 1):
            ws.cell(first + i, c).value = v
    for val, (bg, fg) in (("Inclus", BAS), ("À arbitrer", MOYEN), ("Exclu", (SABLE, GRIS))):
        ws.conditional_formatting.add(f"E{first}:E{last}", CellIsRule(operator="equal", formula=[f'"{val}"'], fill=fill(bg), font=Font(name=SANS, bold=True, color=fg)))
    ws.conditional_formatting.add(f"I{first}:I{last}", CellIsRule(operator="equal", formula=['"Oui"'], font=Font(name=SANS, bold=True, color=BAS[1])))
    ws.conditional_formatting.add(f"I{first}:I{last}", CellIsRule(operator="equal", formula=['"Non"'], font=Font(name=SANS, bold=True, color=HAUT[1])))
    ws.conditional_formatting.add(f"A{first}:{L(n)}{last}", FormulaRule(formula=[f'$E{first}="Exclu"'], font=Font(name=SANS, color=GRIS)))
    dropdown(ws, f"E{first}:E{last}", ["Inclus", "Exclu", "À arbitrer"])
    dropdown(ws, f"F{first}:F{last}", ["V1", "V2", "Ultérieure"])
    dropdown(ws, f"G{first}:G{last}", ["Indispensable", "Important", "Souhaitable", "Hors V1"])
    dropdown(ws, f"I{first}:I{last}", ["Oui", "Non", "En attente"])
    zebra(ws, f"A{first}:{L(n)}{last}", first)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    finish(ws, n, "D7", print_rows="6:6")

    sy = wb.create_sheet("Synthèse")
    band(sy, 5, "Synthèse du périmètre", "Calculée à partir de l'onglet Périmètre.", "automatique", examples=False)
    for col, w in zip("ABCDE", (22, 14, 14, 14, 14)):
        sy.column_dimensions[col].width = w
    header_row(sy, 7, ["Périmètre", "V1", "V2", "Ultérieure", "Total"], height=26)
    for i, p in enumerate(["Inclus", "À arbitrer", "Exclu"]):
        r = 8 + i
        sy.row_dimensions[r].height = 30
        body_cell(sy.cell(r, 1, p))
        for j, v in enumerate(["V1", "V2", "Ultérieure"]):
            c = fx(sy.cell(r, 2 + j), f'=COUNTIFS(Périmètre!$E$7:$E$106,"{p}",Périmètre!$F$7:$F$106,"{v}")',
                   sum(1 for x in rows if x[4] == p and x[5] == v))
            body_cell(c, center=True)
            c.font = Font(name=SERIF, size=14, color=NOIR)
        t = fx(sy.cell(r, 5), f"=SUM(B{r}:D{r})", sum(1 for x in rows if x[4] == p))
        body_cell(t, center=True)
        t.font = Font(name=SERIF, size=14, bold=True, color=NOIR)
    header_row(sy, 13, ["Validation <CLIENT>", "Oui", "Non", "En attente", "Total"], height=26)
    sy.row_dimensions[14].height = 30
    body_cell(sy.cell(14, 1, "Exigences"))
    for j, v in enumerate(["Oui", "Non", "En attente"]):
        c = fx(sy.cell(14, 2 + j), f'=COUNTIF(Périmètre!$I$7:$I$106,"{v}")', sum(1 for x in rows if x[8] == v))
        body_cell(c, center=True)
        c.font = Font(name=SERIF, size=14, color=NOIR)
    c = fx(sy.cell(14, 5), "=SUM(B14:D14)", len(rows))
    body_cell(c, center=True)
    c.font = Font(name=SERIF, size=14, bold=True, color=NOIR)
    finish(sy, 5, "A6", landscape=False)

    about_sheet(wb, "Périmètre", [
        (None, "À quoi sert ce classeur"),
        ("Objet", "Arrêter avec <CLIENT> le périmètre de la mission : inclus, exclu, à arbitrer, et la version visée."),
        ("Où il vit", "SharePoint de la mission · 02 - Project Management / 05 - Perimetre. Document de référence contractuel."),
        ("Mise à jour", "À chaque arbitrage ; validé par le sponsor avant la GATE 1."),
        (None, "Règles"),
        ("Une exigence", "Une ligne = une exigence vérifiable, avec sa source (atelier, cahier des charges, mail…)."),
        ("Validation", "La colonne « Validé <CLIENT> » ne passe à Oui que sur accord écrit du sponsor ou du Product Owner."),
    ], "à chaque arbitrage")
    props(wb, "Périmètre", "Périmètre de la mission")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- 5. Contacts
CONTACT_FIELDS = ("equipe", "nom", "role", "societe", "email", "telephone")


def build_contacts(path):
    """One person per line. Sheet read back by `livrables --pull` (columns in CONTACT_FIELDS order, from row 7)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Contacts"
    cols = [("Équipe", 22), ("Nom", 22), ("Rôle", 40), ("Société", 18), ("E-mail", 32), ("Téléphone", 18)]
    n = len(cols)
    band(ws, n, "Contacts", "Contacts de la mission, une personne par ligne.", "à chaque arrivée ou départ", examples=False)
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = w
    header_row(ws, 6, [c for c, _ in cols])
    rows = C.get("contacts", [])
    first, last = 7, max(7 + len(rows) + 20, 60)
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 24
        for c in range(1, n + 1):
            body_cell(ws.cell(r, c))
    for i, x in enumerate(rows):
        for c, f in enumerate(CONTACT_FIELDS, 1):
            ws.cell(first + i, c).value = x.get(f, "") or None
    zebra(ws, f"A{first}:{L(n)}{last}", first)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    finish(ws, n, "C7", print_rows="6:6")
    props(wb, "Contacts", "Contacts de la mission")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- 6. Test data sets
DATASET_FIELDS = ("id", "jeu", "etat", "maison", "env", "besoin", "volume", "usage", "porteur")


def build_datasets(path):
    """Test data sets, one per line (read back by `livrables --pull` like Contacts)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Jeux de données"
    cols = [("ID", 8), ("Jeu de données", 30), ("État du client", 42), ("Maison", 15), ("Environnement", 18), ("Nécessaire pour", 22),
            ("Volume proposé", 15), ("Sert à tester", 40), ("Porteur", 12)]
    n = len(cols)
    band(ws, n, "Jeux de données", "Jeux de données de test, un par ligne.", "avant chaque campagne de test", examples=False)
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = w
    header_row(ws, 6, [c for c, _ in cols])
    rows = C.get("datasets", [])
    first, last = 7, max(7 + len(rows) + 15, 40)
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 34
        for c in range(1, n + 1):
            body_cell(ws.cell(r, c), center=c in (1, 7))
    for i, x in enumerate(rows):
        for c, f in enumerate(DATASET_FIELDS, 1):
            ws.cell(first + i, c).value = x.get(f, "") or None
    zebra(ws, f"A{first}:{L(n)}{last}", first)
    ws.auto_filter.ref = f"A6:{L(n)}{last}"
    finish(ws, n, "C7", print_rows="6:6")
    props(wb, "Jeux de données", "Jeux de données de test")
    localize(wb)
    wb.save(path)
    inject_cache(path)


# ---------------------------------------------------------------- content, configuration, CLI
DEFAULT_CONTENT = {
    "header_right": "Project Management",
    "risks": [
        {"id": "R-01", "categorie": "Organisation", "risque": "Accès aux outils du client non obtenus à temps",
         "probabilite": "Élevé", "impact": "Moyen", "porteur": "TPM", "statut": "En traitement", "echeance": "+2w",
         "detail": "Les livrables restent hors de l'espace client. Parade : demander les accès dès la première semaine."},
        {"id": "R-02", "categorie": "Périmètre", "risque": "Attentes du sponsor non formalisées en début de mission",
         "probabilite": "Moyen", "impact": "Élevé", "porteur": "Sponsor", "statut": "Ouvert", "echeance": "+6w",
         "detail": "Risque de dérive du périmètre. Parade : faire valider le Scope avant la GATE 1."},
        {"id": "R-03", "categorie": "Sécurité", "risque": "Exigences de sécurité connues tardivement",
         "probabilite": "Faible", "impact": "Élevé", "porteur": "Sécurité", "statut": "Ouvert", "echeance": "+5w",
         "detail": "Peut imposer des reprises d'architecture. Parade : atelier sécurité dans le cadrage."},
    ],
    "raci": {
        "roles": ["Sponsor", "Product Owner", "Sécurité", "TPM", "Lead technique", "Équipe de réalisation"],
        "phases": [
            {"phase": "Cadrage", "activites": [
                {"activite": "Valider les objectifs et le périmètre", "valeurs": ["A", "R", "C", "R", "C", "I"]},
                {"activite": "Organiser la gouvernance et les instances", "valeurs": ["C", "C", "I", "A/R", "I", "I"]}]},
            {"phase": "Conception", "activites": [
                {"activite": "Rédiger les spécifications fonctionnelles", "valeurs": ["I", "A", "C", "R", "C", "I"]},
                {"activite": "Concevoir l'architecture technique", "valeurs": ["I", "C", "C", "A", "R", "C"]}]},
            {"phase": "Réalisation et mise en production", "activites": [
                {"activite": "Développer et tester", "valeurs": ["I", "I", "I", "A", "R", "R"]},
                {"activite": "Décider de la mise en production", "valeurs": ["A", "R", "C", "R", "C", "I"]}]},
        ],
    },
    "roadmap": [
        {"nom": "Lancement de la mission", "type": "Jalon", "porteur": "TPM", "fin": "+0d", "statut": "Fait", "avancement": 1},
        {"nom": "Cadrage", "type": "Chantier", "porteur": "TPM", "debut": "+0d", "fin": "+3w", "statut": "En cours", "avancement": 0.1},
        {"nom": "Conception", "type": "Chantier", "porteur": "Product Owner", "debut": "+4w", "fin": "+9w"},
        {"nom": "GATE 1", "type": "Jalon", "porteur": "Sponsor", "fin": "+10w"},
        {"nom": "Réalisation", "type": "Chantier", "porteur": "Lead technique", "debut": "+10w", "fin": "+22w"},
        {"nom": "Mise en production", "type": "Jalon", "porteur": "Sponsor", "fin": "+26w"},
    ],
    "scope": [
        {"id": "S-01", "domaine": "Gouvernance", "exigence": "Pilotage de la mission", "perimetre": "Inclus", "version": "V1",
         "priorite": "Indispensable", "source": "Cadrage", "description": "Instances, rituels, suivi des sujets et des risques."},
        {"id": "S-02", "domaine": "Accès", "exigence": "Authentification des utilisateurs", "perimetre": "Inclus", "version": "V1",
         "priorite": "Indispensable", "source": "Exemple", "description": "Connexion par le SSO du client, sans compte local."},
        {"id": "S-03", "domaine": "Reporting", "exigence": "Tableaux de bord avancés", "perimetre": "Exclu", "version": "Ultérieure",
         "priorite": "Souhaitable", "source": "Exemple", "valide": "Non", "commentaire": "Hors V1"},
    ],
}

TARGETS = [  # (drive folder under 02 - Project Management, file prefix, builder)
    ("02 - Gouvernance", "RACI", build_raci),
    ("03 - Roadmap", "Roadmap", build_roadmap),
    ("05 - Perimetre", "Scope", build_scope),
    ("06 - Risques", "Risks", build_risks),
    ("02 - Gouvernance", "Contacts", build_contacts),
    ("09 - Tests", "Datasets", build_datasets),
]


def configure(mission):
    """Load style and content from the mission profile into the module globals."""
    global LANG, MISSION_ID, MISSION, CLIENT, FILE_TAG, OWNER, HEADER_RIGHT, VERSION_DATE, T0, LOGO, C, HAIR, THIN, BLACK, CELL_BORDER
    p = prof.load(mission)["profile"] or {}
    base = prof.mission_dir(mission)
    MISSION_ID = mission
    MISSION = CLIENT = str(p.get("name") or mission)
    FILE_TAG = str(p.get("file_tag") or MISSION.replace(" ", "_"))  # e.g. Kering_KORE: <Type>_<tag>.xlsx
    team = p.get("team") or []
    tpm = next((m for m in team if isinstance(m, dict) and str(m.get("role", "")).upper().startswith("TPM")), None)
    OWNER = f'{tpm.get("name")} (TPM)' if tpm else ""
    t0 = (p.get("key_dates") or {}).get("t0")
    T0 = date.fromisoformat(str(t0)) if t0 else date.today()
    VERSION_DATE = date.today()
    C = json.loads(json.dumps(DEFAULT_CONTENT))
    extra = base / "office-templates.json"
    if extra.exists():
        C.update(json.loads(extra.read_text(encoding="utf-8")))
    LANG = str(p.get("lang") or "fr").lower()[:2]
    if LANG == "en":
        to_french_values(C)
    HEADER_RIGHT = C.get("header_right", "Project Management")
    ident = p.get("identity") or {}
    pal = ident.get("palette")
    pal_path = (ROOT / pal) if pal and not Path(pal).is_absolute() else Path(pal or "")
    if pal and not pal_path.exists():
        pal_path = base / Path(pal).name
    if pal and pal_path.is_file():
        try:
            colours = json.loads(pal_path.read_text(encoding="utf-8"))
            for k in PALETTE_KEYS:
                if k in colours:
                    globals()[k] = str(colours[k]).lstrip("#").upper()
        except Exception:
            pass
    fonts = ident.get("fonts") or {}  # e.g. { sans: Montserrat, serif: Montserrat } : the client's typography
    if fonts.get("sans"):
        globals()["SANS"] = str(fonts["sans"])
    if fonts.get("serif"):
        globals()["SERIF"] = str(fonts["serif"])
    if Workbook is not None:
        HAIR, THIN, BLACK = Side(style="hair", color=FILET), Side(style="thin", color=FILET), Side(style="thin", color=NOIR)
        CELL_BORDER = Border(bottom=THIN)
    logos = ident.get("logos")
    LOGO = None
    if logos:
        ld = Path(logos) if Path(logos).is_absolute() else (base / Path(logos).name if (base / Path(logos).name).is_dir() else ROOT / logos)
        slug = CLIENT.lower().replace(" ", "-")
        LOGO = next((f for f in (ld / f"{slug}-blanc.png", ld / "logo-blanc.png", ld / f"{slug}-noir.png", ld / "logo-noir.png")
                     if f.is_file()), None)


def main():
    ap = argparse.ArgumentParser(description="Styled Office workbooks of a mission scaffold.")
    ap.add_argument("mission", nargs="?", default=os.environ.get("PMF_MISSION", "demo"))
    ap.add_argument("--out", help="folder that receives the « 02 - Project Management » subfolders (local, not synced)")
    ap.add_argument("--only", help="comma-separated prefixes to build (RACI,Roadmap,Scope,Risks)")
    ap.add_argument("--apply", action="store_true", help="write the missing workbooks (default: dry-run)")
    ap.add_argument("--force", action="store_true", help="also rebuild workbooks that already exist (only in a local folder)")
    args = ap.parse_args()
    if Workbook is None and args.apply:
        print("[!] openpyxl manquant : pip install openpyxl (et Pillow pour un logo)."); return 2
    configure(args.mission)
    out = Path(args.out).expanduser() if args.out else Path.cwd() / "office-templates" / args.mission
    marker = os.environ.get("PMF_SYNC_MARKER", "OneDrive")
    if marker in str(out) or "CloudStorage" in str(out):
        print(f"[!] {out} est un dossier synchronisé : construire en local (--out), puis copier les classeurs "
              "dans le dossier synchronisé (create-si-absent, jamais d'écrasement)."); return 2
    only = {x.strip().lower() for x in args.only.split(",")} if args.only else None
    print(f"Classeurs stylés · mission {MISSION} · propriétaire {OWNER or 'à confirmer'} · t0 {T0:%d/%m/%Y}"
          f" · logo {'oui' if LOGO else 'texte'}  ->  {out}\n")
    for folder, prefix, fn in TARGETS:
        if only and prefix.lower() not in only:
            continue
        path = out / folder / f"{prefix}_{FILE_TAG}.xlsx"
        exists = path.exists()
        if exists and not args.force:
            print(f"  = {path.relative_to(out)}  (existe : laissé tel quel)")
            continue
        if not args.apply:
            print(f"  + {path.relative_to(out)}  (serait {'reconstruit' if exists else 'créé'})")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        CACHE.clear()
        fn(path)
        print(f"  ✓ {path.relative_to(out)}")
    if not args.apply:
        print("\n(dry-run : rien écrit. --apply pour créer.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
