"""Actions with their own status list (one line per topic, restructure of 12/12/2026).

An action of deliverables.yml may carry `steps: [...]` (the statuses offered for that line, in order) and a `status`
that is one of those labels ("Presented", "On Dev test (QA)"...). The generators were written for status codes
(done, in_progress, to_do, presented...): `normalize` keeps the label for display and gives each line the code the
generators expect, so late / due this week / finished keep working. Actions without `steps` are left untouched.

A « Design lot » line also yields two virtual steps, `<id>#mock` (detail design) and `<id>#comp` (components), so the
design slides keep one cell per step and per House."""

LABEL_FR = {
    "To do": "À faire", "In progress": "En cours", "Done": "Fait", "Draft": "Brouillon", "Shared": "Partagé",
    "In design": "En design", "Presented": "Présenté", "In correction": "En correction", "Validated": "Validé",
    "Components available": "Composants disponibles", "Not presented": "Pas encore présenté",
    "In writing": "En rédaction", "Functionally validated": "Validé fonctionnellement",
    "Technically validated": "Validé techniquement", "English final": "Anglais final",
    "Translations delivered": "Traductions livrées", "In review": "En relecture", "Validated by Legal": "Validé par le juridique",
    "In development": "En développement", "On Dev test": "Sur Dev test", "In QA": "En QA",
    "Validated by the lead": "Validé par le lead", "Validated by the PO": "Validé par le PO",
    "Handover held": "Passation faite", "Scope listed": "Périmètre listé", "Estimated": "Chiffré",
    "YSL ready in QA": "YSL prêt en QA", "Taken over": "Repris",
    "Training given": "Formation faite", "Set-up done": "Mise en place faite", "Localisation delivered": "Localisation livrée",
    "On Dev test (QA)": "Sur Dev test (QA)", "On staging (STG Test)": "Sur staging (STG Test)",
    "On STG Live (Content)": "Sur STG Live (contenu)", "In production": "En production",
    "Requested": "Demandé", "STG Test ready": "STG Test prêt", "STG Live ready": "STG Live prêt", "Production ready": "Production prête",
    "Study": "Étude", "Configured": "Configuré", "Confirmed": "Confirmé", "Configured in QA": "Configuré en QA",
    "Configured in production": "Configuré en production", "Tested": "Testé",
    "Plan shared": "Plan partagé", "Code removed 203-204": "Code retiré 203-204", "Code removed 205-206": "Code retiré 205-206",
    "Procedure written": "Procédure rédigée", "Cases listed": "Cas listés", "Accounts available": "Comptes disponibles",
    "Test book updated": "Cahier de test à jour", "Prepared by the Houses": "Préparé par les maisons", "Loaded": "Chargé",
    "Test book": "Cahier de test", "Report": "Rapport", "Scope sent": "Périmètre envoyé", "Plan": "Plan",
    "Version deployed": "Version déployée", "Cycle 1": "Cycle 1", "Cycle 2": "Cycle 2",
    "Assessment": "Évaluation", "KAP file": "Dossier KAP", "Gate 1": "Gate 1", "Pen test planned": "Pen test planifié",
    "Pen test done": "Pen test fait", "Fixes": "Corrections", "Tracking": "Tracking", "SEO": "SEO", "WebPerf": "WebPerf",
    "Houses": "Maisons", "Functional": "Fonctionnelle", "Technical": "Technique",
    "QA on STG Live": "QA sur STG Live", "UAT": "UAT", "Go / no-go": "Go / no-go", "Live": "En ligne",
    "Owner named": "Porteur nommé", "Hypercare": "Hypercare", "Invitations sent": "Invitations envoyées",
    "Demo 1": "Démo 1", "Demo 2 and batch 1": "Démo 2 et vague 1", "Demo 3 and batch 2": "Démo 3 et vague 2",
    "Named": "Nommé", "All validated": "Tout validé", "Legal validated": "Validé par le juridique", "Onboarded": "Intégré", "KPIs listed": "KPI listés", "Dashboard updated": "Tableau de bord à jour",
    "Windows planned": "Créneaux planifiés", "Contributed": "Contribué", "Decided": "Décidé", "Cancelled": "Annulé",
}
TODO = {"To do", "Not presented", "Draft"}
CODE = {"Presented": "presented", "In correction": "in_correction", "Cancelled": "cancelled"}
PILL = {"done": "ok", "to_do": "afaire", "cancelled": "afaire"}


def fr(label):
    return LABEL_FR.get(label, label)


def code(it):
    """The generators' code for a line with its own steps."""
    lab, steps = it.get("status_label", it.get("status")), it.get("steps") or []
    if steps and lab == steps[-1]:
        return "done"
    return "to_do" if lab in TODO else CODE.get(lab, "in_progress")


def reached(it, step):
    """True when the line is at `step` or beyond in its own list."""
    steps, lab = it.get("steps") or [], it.get("status_label", it.get("status"))
    return step in steps and lab in steps and steps.index(lab) >= steps.index(step)


def pill(it):
    return PILL.get(it.get("status"), "cours")


def _design(it):
    lab = it["status_label"]
    mock = {"In design": "to_present", "Presented": "presented", "In correction": "in_correction"}.get(lab, "validated")
    comp = "components_available" if lab == "Components available" else "to_do"
    base = {k: v for k, v in it.items() if k not in ("steps", "status_label", "status_fr")}
    return [dict(base, id=it["id"] + "#mock", sub2="Detail design", sub2_fr="Design détaillé", status=mock),
            dict(base, id=it["id"] + "#comp", sub2="Components", sub2_fr="Composants", status=comp)]


def normalize(items, virtual=False):
    """In place on the action dicts; with virtual=True the design steps are appended (for the design slides only)."""
    extra = []
    for it in items:
        if not it.get("steps") or "status_label" in it:
            continue
        it["status_label"] = it.get("status", "")
        it["status_fr"] = fr(it["status_label"])
        it["status"] = code(it)
        if virtual and it.get("kind") == "Design lot":
            extra += _design(it)
        if virtual and it.get("kind") == "House specifications":
            extra.append(dict(it, id=it["id"] + "#spec", status={"Not presented": "to_do", "Presented": "presented",
                                                                 "Validated": "validated"}.get(it["status_label"], "to_do")))
    return items + extra if virtual else items


def label(it, lang="en"):
    """(pill, text) for a status cell, or None when the line has no steps of its own."""
    if "status_label" not in it:
        return None
    return pill(it), (it["status_fr"] if str(lang).startswith("fr") else it["status_label"])
