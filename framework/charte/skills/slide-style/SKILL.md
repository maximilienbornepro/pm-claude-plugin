---
name: slide-style
description: Charte de TOUS les livrables du pm-framework rendus en slides 16:9 (HTML du dossier projet et export PPTX) - section en petit au-dessus et titre court en dessous, pas de phrase de remplissage, une valeur par cellule, rien d'inventé (To define), unités en jours, style noir / ivoire à aplats, logo du client. À appliquer avant de générer ou de modifier n'importe quelle slide ou page de livrable (avancement, sprints, planning, risques, suivi technique, RACI, gates, weekly, CR, agenda, architecture), et quand on demande « fais la slide », « refais le deck », « mets ça au format du dossier projet ».
user-invocable: true
---

# Charte des slides (dossier projet HTML et PPTX)

Export PowerPoint : générateur `dossier` (`pm run dossier <mission> --pptx out.pptx`), depuis
`profiles/<mission>/dossier.json`.

Tout livrable est **potentiellement une slide PPT** : chaque bloc HTML est un cadre 16:9 fixe, et l'export
PPTX en reprend la mise en page à l'identique. Maquette de référence :
`docs/maquette/index.html` (publiée avec le guide).

## 0. Une slide = le reflet d'un format qui existe déjà (règle dure)

Aucune slide n'invente sa mise en forme ni son contenu. Chaque slide est **la représentation fidèle** d'un
livrable, d'un générateur ou d'un agent du plugin, avec **la même structure, le même ordre, le même ton et
le même niveau de détail** (verbeux si la source l'est). Les deux restent liés : la source change, la
slide change.

| Slide | Reflet de | Ce qui est repris tel quel |
|---|---|---|
| Weekly report | générateur `weekly-report` + bloc publié dans la page Notion de suivi | « Semaine du JJ/MM - CR du JJ/MM », les 3 sections (Activités réalisées / Difficultés - Points d'attention / Plan d'action - sujets à cadrer), puces imbriquées par thème, voix du porteur |
| Compte rendu partenaire | générateur `partner-report` (mail) | objet, intro, un sujet par paragraphe (titre, situation, une seule prochaine étape avec jalon en gras), conclusion, signature |
| Situation technique, État des lieux | suivi des sujets (Notion) via `review-topics` / `technical-planning` | Sujet, Statut, Situation (= Contexte), Levier (= Action attendue), Échéance |
| Risques, Registre | registre des risques (`risks`, `review-risks`) | champs et niveaux du registre |
| Avancement, burn-down, états, sprints, projection | `plan` / `projection` (Jira) | chiffres du JSON de `plan` |
| Chantiers | slide « Build workstreams » du Project dashboard (**source à créer** : `chantiers.yml` ou base Notion des chantiers) | une ligne par chantier transverse (développement, interfaces partenaires, qualité, recette, contrat…) : n°, chantier, porteur, échéance, **barre d'avancement en %**, **pastille de statut en 4 couleurs** (vert dans les temps, jaune à clarifier, orange risque de retard ou de non-conformité, rouge en retard ou bloqué), commentaire « où en est-on », étoile = priorité de la semaine |
| Planning, jalons | `planning.json` (`technical-planning`) | couloirs, jalons, traits verticaux |
| RACI | `raci` (`raci.yml`) | activités × rôles |
| Gate | `gate` / `deck-gate` (`gate.yml`) | critères, statut, preuve ou action |
| Ordre du jour | `meeting-agenda` | points, porteur, durée |
| Architecture | `archi` (`model.json`), rendu de référence `golden` | **la vue macro seulement** (la page d'accueil du schéma), convertie en formes natives avec ses logos, zones et flux ; les sous-vues ne sont jamais sur la slide : un lien « Vue interactive et sous-vues » ouvre le HTML (gabarit dossier, `dossier_skin.py`) |
| Responsabilités inter-équipes | schéma de dépendances de la GATE 1 (**source à créer** : `teams.yml` ou `.drawio`) | **schéma** de blocs (une équipe par bloc, rôle en sous-titre) reliés par des flèches : pleine = doit un livrable ou une décision, avec l'activité ; pointillée = collaboration avec un partenaire extérieur ; **deux slides, toujours les deux** : (1) vue en réseau, pilotage au centre, client en haut, extérieurs en bas ; (2) **variante hiérarchique**, profils rangés par niveau selon leur nombre d'activités R ou A au RACI (pastille), flèches descendantes à angle droit par barres horizontales, échanges de même niveau à l'horizontale, aucun croisement. Jamais un tableau |
| Staffing | plan de staffing (**source à créer** : `Staffing_plan_<MISSION>.xlsx`) | **une ligne par ressource** (nom, rôle), une colonne par trimestre (T1, T2, T3… avec l'année), **trimestre en cours toujours présent et marqué**, valeurs en ETP, besoin sans nom = « À staffer », total ETP et capacité en jours. Pas de phases en en-tête |

Si aucune source n'existe, on ne fabrique pas la slide de tête : on crée d'abord la source (fichier du
profil ou générateur), puis la slide qui la reflète.

## 0 bis. Lien vers la source (toujours)

Chaque slide porte, en pied de page, un lien **« Source · <fichier ou page> ↗ »** vers le document de
référence : lien cliquable en HTML, lien hypertexte dans le PPTX. Le fichier reste la référence complète ;
la slide n'en montre qu'une vue.

| Slide | Fichier rattaché |
|---|---|
| RACI | `RACI_<MISSION>.xlsx` - **toujours**, il porte l'onglet par rôle |
| Risques, Registre | `Risks_<MISSION>.xlsx` |
| Staffing | `Staffing_plan_<MISSION>.xlsx` |
| Planning, Jalons | deck `Planning_<MISSION>.pptx`, Gantt Excel |
| Situation technique, Suivi technique, État des lieux | page Notion du suivi des sujets (pas d'Excel) |
| Weekly report | page Notion de suivi (section Weekly report) et `weekly-reports/<AAAA-Www>.md` |
| CR partenaire, Ordre du jour, Gate | page Notion correspondante |
| Avancement, sprints, projection | page « Avancement et sprints » (Jira) |
| Chantiers | deck `Project_dashboard_<MISSION>.pptx` et `chantiers.yml` |
| Architecture | page HTML interactive et vues `.drawio` |
| Responsabilités inter-équipes | `.drawio` du schéma de dépendances |

Les chemins et URL viennent du profil de la mission (`drive.root`, pages Notion déclarées) ; jamais de
chemin propre à un poste.

## 1. Titres : courts, jamais descriptifs

Le titre d'une slide est un **libellé court** qui dit **de quoi** parle la slide, pas ce qu'elle montre.

| Oui | Non |
|---|---|
| Planning | « Le front et la recette se chevauchent sur les deux dernières semaines » |
| Roadmap - Critical path | « Critical path to the first go-live » |
| Governance - RACI | « What each planning line means » |
| Key terms | « Key terms: Maisons and delivery » |

- 1 à 4 mots, sans verbe, sans chiffre, sans conclusion.
- **La section en petit au-dessus, le titre court en dessous** (décision du 30/11/2026, remplace « Section -
  Titre ») : `eyebrow` = nom de la section (« Risks »), `title` = le titre court (« Register »). Le titre ne
  répète jamais la section. Si le titre est le nom de la section, pas de sur-titre (« Planning » seul).
  Pas de sur-titre de sommaire (`agenda_eyebrow: ""`).
- Les slides noires de section portent le nom de la section et son numéro, **jamais de sous-titre** (pas de `sub`,
  décision du 30/11/2026) ; pas de surtitre de mission (`kicker: ""`).
- **Casse normale partout** (décision du 26/11/2026) : aucun texte en capitales, ni sur-titre, ni en-tête de
  tableau, ni légende, ni pied de page ; espacement des lettres très léger. Réglage unique : `CAPS` dans
  `framework/lib/slides.py` (PPTX) et la feuille de style de `html_render.py` (HTML).

## 2. Pas de phrase de remplissage

**Pas de légende sous le titre par défaut.** Une phrase qui décrit la slide (« The table lists… », « The four
tiles frame the release… ») n'apporte rien : on la supprime. On garde une ligne sous le titre **seulement**
si elle porte une information absente de la slide (une réserve, une hypothèse : « Exact calls to confirm
with the architects »).

Quand une colonne explique quelque chose (contenu d'une gate, ce qui a été fait, situation d'un sujet), on
écrit **une vraie phrase**, claire, qui dit l'enjeu : jamais une suite de mots séparés par des virgules.

## 2 bis. Contenu : uniquement ce qui est donné, jamais inventé

- Une slide ne contient que ce que l'utilisateur a donné, ce que disent les documents et calls de la mission,
  ou ce que le plugin définit (gabarits, routines, générateurs). On n'ajoute ni cérémonie, ni rôle, ni
  risque, ni parade « de bon sens ».
- Valeur inconnue ou non confirmée : **« To define »** (ou « À définir »), jamais une supposition. Ex. RACI :
  seules les cases confirmées portent R / A / C / I.
- Les risques reprennent ceux du document de référence de la mission (ex. weekly du client) et ceux dits en
  call ; chaque ligne cite sa source et la prochaine étape telle qu'elle est écrite.
- Pas de noms de personnes dans les leviers ou actions : l'action seule.

## 3. Unités : toujours des jours

- On parle **en jours**, jamais en points. Convention actuelle : **1 point = 1 jour** (à réévaluer plus
  tard ; la conversion se fait à la lecture des données, pas dans le texte).
- Charge, reste, capacité, vélocité, burn-down : en jours (« 31 j restants », « capacité 50 j »).
- Le temps se repère par des **dates** (« 26/11 », « 19 déc. »), jamais en J+n depuis le démarrage. Les courbes
  ont un axe gradué en dates, la zone des jours écoulés grisée et un repère « aujourd'hui ».

## 4. Style

- **Slide noire** pour chaque titre de section : texte blanc, filet doré, logo du client en blanc.
- **Slides de contenu** sur fond ivoire `#F7F4EF`, encre `#1A1A1A`.
- **Typo sans empattement, très légère** (Helvetica Neue Light/UltraLight ; repli Segoe UI Light en PPTX).
  Jamais de serif.
- **Aplats de couleur**, sans dégradé ni ombre : sable `#E9DFD1`, taupe `#B7A99A`, sauge `#A9B5A0`,
  ardoise `#5E6670`, noir `#0B0B0B` ; **bordeaux `#7A1F23` réservé au critique / bloqué** ; or `#B8975A`
  pour les filets et jalons.
- Mêmes couleurs partout pour un même sens : niveau de risque, statut de sujet, état de ticket.
- Tableaux sans grille, un filet fin entre les lignes, 6 à 10 lignes au plus ; au-delà, pagination.
- **Catégories regroupées sur les slides, répétées dans l'Excel** : quand un tableau a une colonne de
  catégorie (domaine, area, couloir, phase), la slide l'affiche **une seule fois par groupe** (lignes triées
  par catégorie, `"group": true` sur la table du dossier) ; le classeur Excel garde la valeur **sur chaque
  ligne** pour pouvoir filtrer. Une pagination coupe entre deux groupes, jamais au milieu d'un groupe.
- Dans une cellule, **une seule valeur** : une personne par ligne (jamais « Sunil · Madhuri »), un rôle =
  son nom seul (« Product owner »), jamais une énumération à virgules de chantiers ou d'actions distincts.
  Une liste de participants (colonne Who) se sépare par des virgules.
- Beaucoup de lignes : option `"compact": true` sur la table (lignes resserrées) ; au-delà, deux moitiés
  côte à côte plutôt que deux slides, un tableau = une slide.
- **Planning** : une seule slide d'ensemble (toutes les phases de `planning.json`, colonne des phases à
  gauche, `from_planning.headers: true`), qui remplit la hauteur de la slide ; pas de slides par phase ni de
  « key dates » ou « delivery phases » qui répètent le Gantt. Vacances en bande, échelle au jour.
- **Typographie du client partout** : la police du deck de référence du client (ex. Montserrat) s'applique
  au dossier (`fonts` dans `dossier.json`), aux classeurs Excel (`identity.fonts` du profil), au Gantt Excel
  (`theme.xlsx_font`) et aux artefacts HTML.

## 4 bis. Livrables : toujours Excel et PowerPoint

Chaque livrable tabulaire (RACI, roadmap, planning, périmètre, risques…) existe en **deux fichiers côte à
côte** : le classeur Excel (la donnée, une ligne par élément) et le PowerPoint de restitution (les slides
du dossier, exportées avec `dossier.py <mission> --pptx <fichier> --only <ids>`). Après toute modification,
régénérer les deux. Noms : `<Type>_<file_tag>.<ext>`, `file_tag` venant du profil (ex. `Kering_KORE`).

## 5. Logo du client

Déclaré dans le profil (`profiles/<mission>/logos/`) en quatre variantes transparentes :
`client-noir.png`, `client-blanc.png`, `client-noir-texte.png`, `client-blanc-texte.png`.

- Couverture : logo complet blanc, grand, centré.
- Slides noires : logo complet blanc, en haut à gauche.
- Slides de contenu : logo texte noir, petit, en haut à droite.
- Mêmes emplacements dans l'export PPTX.

## 6. Pied de page

`<Projet> · <section>` à gauche, numéro de slide à droite, en gris, casse normale.

## Passage systématique par ChatGPT

Tout texte écrit ou modifié dans un livrable passe par ChatGPT avant d'être publié : textes des slides (PowerPoint et
decks du dossier), lignes du fichier d'actions (onglets Actions, Decisions, Information) et RIDA. Outil :
`python3 framework/lib/gpt_rewrite.py <slides|actions> textes.json sortie.json --report rapport.md`
(clé dans la variable d'environnement `OPENAI_API_KEY`, jamais écrite dans un fichier ; si elle manque, la demander).
Le script refuse toute reformulation qui change une date, un chiffre, un nom ou le sens (« still », « not »,
« to confirm »...) et garde alors le texte d'origine. Relire ensuite le rapport, écarter ce qui sonne faux (sigle ou
chiffre en tête de phrase, jargon comme « post-migration »), puis montrer l'avant / après à l'utilisateur pour tout
changement du fichier d'actions avant de le publier.

Version française d'un deck : générer le deck anglais, puis `python3 framework/lib/pptx_translate.py en.pptx fr.pptx`
(ChatGPT traduit chaque bloc de texte en gardant sa mise en forme, les dates, chiffres, noms et termes produit) ;
relire le rendu et raccourcir ce qui déborde avant de publier.
