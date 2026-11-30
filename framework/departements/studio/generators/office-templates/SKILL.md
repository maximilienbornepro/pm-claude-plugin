---
name: office-templates
description: Génère les classeurs Office du scaffold d'une mission (RACI, Roadmap, Scope, Risques) prêts à présenter, aux couleurs de la mission - bandeau avec le nom ou le logo du client, listes déroulantes, couleurs de niveau, frise de roadmap, onglet « À propos », impression A4. Construit en local (create-si-absent), puis on copie dans le dossier synchronisé. À utiliser au scaffold d'une mission ou quand on demande « fais-moi de beaux templates Excel ».
meta:
  produces: office-file
  consumes: [profile]
  mcp_deps: []
  cost: light
  status: stable
  writes: local
---

# Générateur office-templates (classeurs stylés du scaffold)

Le scaffold attend un fichier Office dans certains dossiers (`office:` de
`templates/project-management-tree.yml`). Ce générateur les produit **présentables d'emblée** :

| Classeur | Dossier | Ce qu'il contient |
|---|---|---|
| `RACI_<Mission>.xlsx` | 02 - Gouvernance | matrice par phase, colonne Contrôle (un seul A), un onglet d'extrait par rôle |
| `Roadmap_<Mission>.xlsx` | 03 - Roadmap | chantiers et jalons à la semaine depuis `key_dates.t0` ; barre noire = réalisé, gris = reste, ◆ = jalon |
| `Scope_<Mission>.xlsx` | 05 - Perimetre | inclus / exclu / à arbitrer par version et priorité, validation client, onglet Synthèse |
| `Risks_<Mission>.xlsx` | 06 - Risques | registre (en-têtes ligne 6, données ligne 7, lisible par `risks`), matrice probabilité × impact |

Chaque classeur a un onglet « À propos » (objet, où il vit, mise à jour, règles). Les résultats des
formules sont **stockés dans le fichier** : un aperçu qui ne recalcule pas (Quick Look, pièce jointe)
affiche les vraies valeurs et les barres, pas des 0.

## Ce qui vient de la mission

- `profile.yml` : `name` (le client, repris dans le bandeau et les textes), `team` (le TPM devient le
  propriétaire), `key_dates.t0` (début de la frise), `identity.palette` (JSON de couleurs, optionnel :
  `NOIR`, `IVOIRE`, `SABLE`, `GRIS`…), `identity.logos` (`<client>-blanc.png` ou `logo-blanc.png`
  remplace le nom en texte).
- `profiles/<mission>/office-templates.json` (optionnel) : le contenu - `risks`, `raci` (`roles`,
  `phases`, `note_roles`), `roadmap` (clé `section` par ligne pour grouper, + `roadmap_start`, `roadmap_weeks` pour la fenêtre de la frise), `donnees_reelles` (classeurs sans la mention « exemples »),
  `scope`, `header_right`. Une clé absente reprend les exemples
  génériques. Dates en `AAAA-MM-JJ` ou relatives à t0 (`+3w`, `+10d`).

## Langue des livrables

`profile.yml > lang: en` produit les classeurs en anglais : cellules, formules, couleurs conditionnelles,
listes déroulantes, noms d'onglets et pied de page sont traduits juste avant l'enregistrement. Le contenu
de `office-templates.json` peut alors être écrit en anglais (valeurs `High`, `Open`, `Milestone`...).
Le Gantt du générateur `planning` suit `"lang": "en"` dans `planning.json` (en-têtes de colonnes).

## Usage

```
pm run office-templates <mission> --out <dossier local>             # plan (dry-run)
pm run office-templates <mission> --out <dossier local> --apply     # crée les classeurs absents
pm run office-templates <mission> --out <dossier local> --apply --force --only Roadmap   # reconstruit
```

`--out` reçoit les sous-dossiers de `02 - Project Management`. Besoin d'`openpyxl` (et `Pillow` pour un
logo).

## Garde-fous

- **Jamais dans un dossier synchronisé** : le générateur refuse un chemin OneDrive / CloudStorage
  (openpyxl y est interdit par `garde_office`). On construit en local, puis on **copie** les classeurs
  dans le dossier synchronisé, en create-si-absent. Une fois le fichier en place et partagé, toute
  modification passe par le générateur `office` (chirurgical, sauvegarde d'abord).
- **Create-si-absent** : un classeur existant n'est pas touché sans `--force`, et `--force` ne sert
  qu'en local, avant la première copie.
- Les lignes fournies sont signalées comme exemples à remplacer dans l'en-tête de chaque feuille.

## Fichier ou page Notion ?

Un contenu devient un **fichier** quand le client doit le lire, le valider ou le signer, ou qu'un outil
le lit (RACI, Scope, Roadmap, Risques, GATE, et le Planning : Gantt Excel du générateur `planning`). Il
reste une **page Notion** quand c'est l'outil de travail de l'équipe (Suivi des sujets, Contacts) : pas
de dossier Drive ni d'Excel pour eux.
