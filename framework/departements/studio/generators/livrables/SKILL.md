---
name: livrables
description: Relie chaque livrable d'une mission (PPT unitaires, PPT complet, PDF, Excel) à sa source et les synchronise dans les deux sens. À utiliser quand l'utilisateur dit « synchronise », « j'ai modifié le PPT / l'Excel », « régénère tous les livrables », ou après toute modification d'une source (dossier.json, gate.yml, planning.json, office-templates.json).
meta:
  produces: livrables
  consumes: [dossier, office-templates, planning]
  mcp_deps: []
  cost: light
  writes: local-file
  status: draft
---

# Générateur `livrables`

Chaque livrable est déclaré dans `profiles/<mission>/livrables.json` avec sa source :

| `from` | Livrable | Source |
|---|---|---|
| `dossier` + `only` | PPT unitaire (slides choisies par id) | `dossier/dossier.json` (+ `gate.yml`, `planning.json` pour les slides tirées de ces fichiers) |
| `dossier` sans `only` | PPT complet (Project file) | idem |
| `pdf` | impression de `dossier/index.html`, une slide par page 16:9 | idem |
| `html` | la page interactive `dossier/index.html` copiée telle quelle (autonome) ; `deck` pour une autre langue, régénérée à chaque build (ex. `"deck": "dossier.fr.json"`) | idem |
| `office` + `only` | Excel RACI / Roadmap / Scope / Risks | `office-templates.json` |
| `planning` | Gantt Excel | `planning.json` |
| `manual` | listé seulement (ex. page d'architecture) | - |

Empreintes du dernier build : `profiles/<mission>/state/livrables.lock.json`.

## Usage

```bash
pm run livrables <mission>            # statut : quels livrables ont été retouchés à la main
pm run livrables <mission> --pull     # reprend les retouches dans les sources, ne régénère rien
pm run livrables <mission> --build    # régénère TOUS les livrables depuis les sources
pm run livrables <mission> --sync     # --pull puis --build (refuse le build si une retouche n'a pas pu être reprise)
```

## Synchro demandée par l'utilisateur (« synchronise »)

1. `livrables <mission>` : lister les fichiers `EDITED`.
2. `--pull` :
   - **PPT** (unitaire ou complet) : retouches reprises dans `dossier.json` automatiquement (slides retrouvées par
     leur titre `dx:slide:<id>`). Slide tirée de `gate.yml` ou `planning.json` : la retouche est signalée, **Claude la
     reporte dans ce fichier**.
   - **Excel planning** : `planning.json` mis à jour depuis le Gantt.
   - **Excel office-templates** : les cellules qui diffèrent d'un build neuf sont listées (`Feuille!A10 : avant -> après`) ;
     **Claude les reporte dans `office-templates.json`**.
3. Montrer à l'utilisateur ce qui a été repris, puis `--build` : tous les livrables (unitaires, complet, PDF, Excel)
   sont régénérés depuis les sources, donc une retouche faite dans un fichier se retrouve dans tous les autres.
4. Deux fichiers retouchés sur la même slide ou la même cellule : demander lequel fait foi avant le build.

Règle : après toute modification d'une source, lancer `--build`, jamais un export isolé, pour que chaque
livrable reste aligné (Excel et PPT de la même donnée, PPT unitaire et PPT complet).

## Source `cr`

`{"file": "10 - CR/Weekly_CR_<tag>.html", "from": "cr", "input": "cr/*_weekly.en.json", "lang": "en"}` : rend le CR
le plus récent qui correspond au motif (format partner-report) en page HTML autonome, via
`cr_partenaire.py --html`. Une entrée par langue (anglais et français).

## Trackers éditables sur SharePoint (source `deliverables`)

**Ce qui entre dans le fichier d'actions (onglets Actions, Decisions, Information, Risks).** Rien n'y est ajouté de façon
automatique. En particulier, un message Teams ne crée jamais seul une action, une décision ou une information : Teams
peut servir à mettre à jour une ligne existante (statut, date révisée) quand l'utilisateur le demande, pas à en créer.
Une nouvelle ligne vient d'une demande de l'utilisateur ou d'un compte rendu de réunion qu'il a validé, et on la
propose d'abord en séance. Les onglets Decisions, Information et Risks restent courts : seulement les vraies décisions
(arbitrages) et les faits importants pour la suite ; une information datée déjà portée par une action ou par le
planning n'y est pas recopiée, et les points voisins sont regroupés en une seule ligne.

**Baseline due figée.** Une fois posée, la date « Baseline due » d'une action ne change jamais : un glissement, une nouvelle date ou une date de fin vont dans « Revised / done date ». `--pull` l'applique (une Baseline modifiée dans l'Excel est écartée et reportée en Revised si elle est vide) ; à la main, dans `deliverables.yml` ou sur SharePoint, on ne touche que `revised`. Seule une Baseline encore « To define » peut recevoir sa première date.

`{"file": "Steering/01 - Livrables/Deliverables_<tag>.xlsx", "from": "deliverables"}` et
`{"file": "Steering/03 - Suivi technique/Technical_follow-up_<tag>.xlsx", "from": "deliverables", "kind": "technical"}` :
classeurs stylés (statut en liste déroulante colorée comme les slides), construits depuis `deliverables.yml` /
`technical.yml` par `deliverables_xlsx.py`, et relus par `--pull` (lignes appariées par ID, le texte français `*_fr`
reste dans le YAML). Le planning suit le même circuit avec `Planning_<tag>.xlsx` (`--from-xlsx`). Chaque dossier
SharePoint (Steering > 01 - Livrables / 02 - Planning / 03 - Suivi technique) porte l'Excel et le PPTX des slides
correspondantes ; les slides Livrables ne montrent que les livrables bloqués, à risque ou en retard
(`from_deliverables: {"only": "issues"}`), ou la vue du weekly :

- `{"only": "upcoming", "horizon": 14}` : en retard puis dus dans l'horizon ;
- `{"only": "to_date"}` : échéance manquante alors qu'il en faudrait une, échéance affichée « Date manquante »
  et la raison sous le titre (`"all": true` pour inclure ceux à dater plus tard).

Les pages vides sont retirées du deck. La règle est dans `upcoming.py` (aussi en ligne de commande :
`python3 upcoming.py <mission> [--horizon 14] [--lang en]`). Dans l'Excel des livrables, la cellule Échéance de
chaque date manquante est surlignée en orange avec la raison en commentaire (la couleur disparaît dès qu'une
date jj/mm est saisie), et un onglet « Upcoming » reprend la vue du weekly.

Risques : `{"file": "Steering/04 - Risques/Risks_<tag>.xlsx", "from": "deliverables", "kind": "risks"}` - registre au
style du « Risk register » (Register, Closed, Matrix, About), colonnes Mitigation (courte) et Detail séparées,
relu par `--pull` dans `office-templates.json` (risks). Planning : `"kind": "planning"` - une ligne par élément du Gantt
et une grille par jour (barres, jalons, week-ends) qui suit les dates, relu dans `planning.json`. Tous les classeurs
reprennent la mise en page du registre des risques (lignes alternées, cellules centrées, onglet About).

Mises en page faites sur SharePoint : à chaque mise à jour, récupérer d'abord la version SharePoint des classeurs
(elle remplace la copie locale), relire leur contenu (`--pull`), puis régénérer : `deliverables_xlsx.py` réapplique
les largeurs de colonnes ajustées à la main dans le fichier remplacé (`keep_widths`). Ne jamais écraser un classeur
SharePoint sans être reparti de sa dernière version.

## Mise à jour chirurgicale du fichier d'actions (`xlsx_surgery/`)

Le classeur SharePoint n'est jamais régénéré par-dessus : on le modifie au niveau XML, cellule par cellule.
Circuit, à suivre dans l'ordre :

1. **Télécharger la version SharePoint** (REST `GetFileByServerRelativePath(...)/$value` depuis une page SharePoint du
   navigateur intégré, envoyée vers `receive_dir.py <dossier>` sur le port 8766) et relever `TimeLastModified`.
2. **Comparer** avec la dernière version publiée : `diff_xlsx.py publiée.xlsx sharepoint.xlsx`. Toute modification faite
   par quelqu'un d'autre (ou par l'utilisateur dans Excel) est conservée : on repart TOUJOURS du fichier SharePoint.
3. **Appliquer** les changements avec un petit script qui utilise `xlsxlib.Book` (`set_cells`, `decision_link`,
   `free_rows` pour une nouvelle ligne dans une ligne vide pré-formatée), puis répercuter les mêmes changements dans
   `deliverables.yml`, `rida.yml`, `office-templates.json` (sources des slides).
4. **Chaîne de finition** : `reorder.py in out deliverables.yml` (ordre du YAML) → `grey_rows.py in out A-018,...`
   (lignes terminées en gris) → `fit_rows.py in out` (largeurs et hauteurs) → `highlight.py in out spec.json`
   (jaune pâle sur les lignes changées de CETTE mise à jour, l'ancien surlignage est retiré). `Book.save` retire le
   calcChain (sinon Excel « répare » le classeur).
5. **Publier avec garde** : upload REST (`Files/add(overwrite=true)`) seulement si le fichier n'est pas verrouillé ET
   si `TimeLastModified` est toujours celui relevé à l'étape 1 ; sinon on reprend à l'étape 1 (rebase). Le fichier à
   envoyer est servi par `serve_dir.py <dossier>` (port 8765, CORS ; origine autorisée dans `PMF_SP_ORIGIN`, ex. `https://<tenant>.sharepoint.com`).
6. **Vérifier** : retélécharger et comparer octet par octet avec le fichier envoyé. Puis régénérer et republier les
   slides d'actions (decks Delivery sync EN/FR, Deliverables PPT), avec la même garde.

Un script de surveillance peut tourner dans la page SharePoint (setInterval 30 s) : il publie dès que le verrou tombe,
seulement si `TimeLastModified` n'a pas bougé ; sinon il s'arrête et signale « CHANGED » (rebase à faire).

Fichier verrouillé (SharePoint renvoie 423, `LockedByUser` renseigné) : ne jamais forcer ni attendre en silence.
- Session Office ouverte dans le navigateur intégré : demander de fermer l'onglet, puis réessayer (le verrou peut
  survivre quelques minutes).
- Verrou tenu par quelqu'un qui édite (co-édition Excel Online) : **Office Script via Claude in Chrome**, dans la session
  de l'utilisateur. Validé le 09/12 : le script s'exécute dans la session de co-édition, même fichier ouvert par d'autres.
  1. Préparer la version cible comme d'habitude (étapes 1 à 3, SANS `reorder.py` : les nouvelles lignes vont dans les
     lignes libres, le réordonnancement attend la prochaine publication complète ; sinon le script réécrit des centaines
     de cellules).
  2. `officescript.py sharepoint.xlsx cible.xlsx > script.ts` : une seule ligne de TypeScript (valeurs et formules des
     cellules qui diffèrent).
  3. Dans Chrome : ouvrir le classeur (`Doc.aspx?sourcedoc={UniqueId}&action=edit`), onglet **Automatiser** >
     **Nouveau script** > **Créer dans l'Éditeur de code**, clic dans l'éditeur, cmd+a, Suppr, taper la ligne
     (une seule ligne : l'indentation et la fermeture automatique des parenthèses ne la cassent pas), **Exécuter**,
     lire « cells written: n » dans la sortie. Le volet est dans un iframe d'un autre domaine : pas de JavaScript, on tape.
  4. Fermer l'onglet (il tient aussi le verrou), retélécharger et comparer avec `diff_xlsx.py`.
  Limites : texte riche écrit en simple (titre en gras à réappliquer à la publication complète), pas de format
  conditionnel (surlignage jaune et gris à la publication complète).
  Testé le 09/12 : copier un onglet entier d'un autre classeur et le coller dans Excel Online (deux onglets Chrome) ne marche pas, le presse-papiers n'est pas partagé. Fermer ses propres onglets Excel Online ensuite : ils tiennent aussi le verrou.

## Passage systématique par ChatGPT

Tout texte écrit ou modifié dans un livrable passe par ChatGPT avant d'être publié : textes des slides (PowerPoint et
decks du dossier), lignes du fichier d'actions (onglets Actions, Decisions, Information) et RIDA. Outil :
`python3 framework/lib/gpt_rewrite.py <slides|actions> textes.json sortie.json --report rapport.md`
(clé dans la variable d'environnement `OPENAI_API_KEY`, jamais écrite dans un fichier ; si elle manque, la demander).
Le script refuse toute reformulation qui change une date, un chiffre, un nom ou le sens (« still », « not »,
« to confirm »...) et garde alors le texte d'origine. Relire ensuite le rapport, écarter ce qui sonne faux (sigle ou
chiffre en tête de phrase, jargon comme « post-migration »), puis montrer l'avant / après à l'utilisateur pour tout
changement du fichier d'actions avant de le publier.
