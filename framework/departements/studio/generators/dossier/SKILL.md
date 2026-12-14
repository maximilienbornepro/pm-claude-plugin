---
name: dossier
description: Dossier projet en slides 16:9 à la charte du plugin (skill slide-style, ton voice-slides) depuis UNE source, profiles/<mission>/dossier.json - export PowerPoint natif (tableaux éditables, formes, logo du client, lien vers le fichier source sur chaque slide). Lecture seule vis-à-vis des systèmes ; n'écrit que le .pptx demandé, en local.
meta:
  produces: dossier-pptx
  consumes: [plan, projection, risks, raci, notion-topics, weekly-report, partner-report, meeting-agenda, archi]
  mcp_deps: []
  cost: light
  writes: local-file
  status: draft
---

# Générateur `dossier`

Le dossier projet du comité, en slides 16:9 : section noire par partie, slides de contenu ivoire, titre
court, légende qui explique comment lire la slide, unités en jours, logo du client, lien vers la source.
Charte et règles : skill `framework/charte/skills/slide-style/SKILL.md` ; maquette HTML de référence :
`docs/maquette/index.html` (mêmes slides, même mise en page).

## Le dossier de la mission : `profiles/<mission>/dossier/`

| Fichier | Rôle |
|---|---|
| `dossier.json` | **la source unique** (slides, données, légendes, liens vers les fichiers sources) |
| `dossier.pptx` | le PowerPoint, **éditable à la main** |
| `index.html` | la version HTML, même contenu et même charte (rendu `html_render.py`) |
| `architecture.html` | le schéma d'architecture au gabarit dossier, ouvert depuis la slide Architecture |
| `.state.json`, `.backup/` | empreintes du dernier build ou de la dernière synchro ; copies avant réécriture |

## Usage

```bash
python3 framework/pm.py run dossier <mission>              # slides, sources, état du PPTX (retouché ou non)
python3 framework/pm.py run dossier <mission> --build      # dossier.json -> dossier.pptx + index.html
python3 framework/pm.py run dossier <mission> --sync       # dossier.pptx retouché -> dossier.json -> index.html
python3 framework/departements/studio/generators/dossier/dossier.py <mission> --pptx <Type>_<file_tag>.pptx --only <ids>
                                                            # version PowerPoint d'un livrable, à côté de son Excel
python3 framework/pm.py run dossier <mission> --sync --dry-run   # ce qui serait repris, sans rien écrire
```

**Aller-retour PowerPoint → HTML.** On génère, on retouche le PPTX à la main, puis `--sync` reporte les
retouches dans `dossier.json` et régénère le HTML : rien n'est perdu. **Garde-fou** : `--build` refuse
d'écraser un PPTX retouché tant qu'il n'a pas été synchronisé (`--force` pour passer outre, avec copie de
sauvegarde).

## Le PowerPoint, éditable et relisible

- **Structure** : chaque slide a un vrai **titre** (espace réservé de titre : plan, sommaire, accessibilité),
  la légende est l'espace réservé de texte ; une slide **Sommaire** suit la couverture (sections et slides,
  avec liens) ; les polices du thème sont celles de la charte.
- **Ce qui remonte au `--sync`** : titres, sur-titres, légendes, sources ; texte des tableaux natifs, statuts
  (couleur de cellule), niveaux, RACI, ETP, pourcentages ; **barres d'avancement que l'on étire** ; données du
  **graphique natif** du burn-down ; barres du **Gantt** déplacées ou étirées, trait « aujourd'hui », jalons ;
  frise des jalons ; météo ; **pastilles déplacées dans la matrice des risques** ; weekly (puces à niveaux) ;
  compte rendu ; textes des schémas ; ordre des slides et slides supprimées.
- **Ce qui ne remonte pas** : une slide ajoutée à la main (signalée), la géométrie des schémas, la vue
  d'architecture (elle vient de `architecture/model.json`).
- Chaque forme porte un nom stable `dx:<rôle>` (volet Sélection de PowerPoint) : ne pas renommer.

## Source : `profiles/<mission>/dossier/dossier.json`

```json
{ "project": "Atlas", "kicker": "Atlas · Comité de pilotage",
  "logos": {"dark": "logos/client-blanc.png", "light": "logos/client-noir-texte.png"},
  "slides": [ {"kind": "cover", "title": "...", "sub": "..."},
              {"kind": "section", "title": "Avancement\n& sprints", "sub": "...", "num": "01"},
              {"kind": "table", "id": "registre-des-risques", "section": "Risques", "eyebrow": "...",
               "title": "Registre des risques", "cap": "<légende>", "src": "Risks_ATLAS.xlsx", "table": {...}} ] }
```

Types de slide (`kind`) : `cover`, `section`, `table`, `tiles_table`, `progress`, `burndown`, `sprint`,
`gantt` (statique, ou `"from_planning": {"lanes": [...]}` : dessiné depuis planning.json, voir le
générateur `planning` ; `shades` pour les vacances, `day_ticks` pour l'échelle au jour), `gate` (ou `"from_gate": "<id>"` : critères, état et porteurs tirés de `gate.yml` ; `"from_gate": "all"`
sur une slide `table` = vue d'ensemble des portes GTF placées sur le planning via `kore` / `date`), `onepager`
(slide unique dans le gabarit du client, si une mission le demande), `milestones`, `meteo`, `matrix`,
`diagram` (blocs et flèches sur un canevas 1000 × h : schémas inter-équipes, architecture, diagramme de
séquence), `gate`, `weekly`, `mail`. Options de tableau : `"compact": true` (lignes resserrées). Options de slide : `src_url` (lien du pied de
page, ex. page Notion), `gate_owner` / `gate_dates` / `gate_state` (false : pas de porteur, pas de colonne de date, pas de % ni « blocker ») sur les
slides `from_gate`. Options du deck : `agenda_eyebrow`, `kicker` (vides : rien au-dessus des titres),
`fonts` (police du client, fichiers embarqués). Gantt `from_planning.headers: true` : vue d'ensemble avec la
colonne des phases à gauche. Tableau regroupé : `"group": true` sur la table affiche la première colonne une seule fois par groupe
(lignes déjà triées) ; l'Excel source garde la valeur sur chaque ligne. Cellules de tableau : texte (`**gras**`),
`pill` (statut), `dot` (niveau de risque), `raci`, `heat` (ETP), `st` (pastille de chantier), `bar`
(avancement %), `stack` (répartition des états). Exemple complet : `profiles/demo/dossier.json`.

Carte des environnements au clic (HTML seulement) : `planning.json > environments` décrit chaque environnement (`{clé: {en: {...}, fr: {...}}}` avec `title`, `kering`, `salesforce`, `place`, `summary` [lignes], `houses` [[maison, partie SFCC (realm, instance), front, URL]], `systems` [[système, sert à, version branchée, ok|warn|tbc]]) ; une lane ou un élément porte `"env": "<clé>"`, et un élément peut porter `info` (`{en: [lignes], fr: [lignes]}`, « Qui : ... » mis en gras). Au clic sur une barre, un jalon ou un nom de ligne du Gantt `from_planning`, une carte affiche l'activité, l'environnement, la table par maison, les systèmes branchés ; Échap ou clic ailleurs la ferme. Rien d'inventé : « à confirmer » / `tbc`.

Chaque slide est le **reflet d'un livrable existant** (règle 0 du skill `slide-style`) : le contenu de
`dossier.json` vient du générateur ou du document source correspondant, jamais de tête.

## Polices

Helvetica Neue Light / Thin (Mac). Sous Windows, PowerPoint les remplace : déclarer Segoe UI Light
comme police de substitution, ou installer Inter Light. Jamais de serif.

## Garde-fous

- N'écrit que le fichier `.pptx` demandé, en local. Le dépôt dans un espace partagé suit le déroulé
  Office (`framework/garde-fous/_deroule-office.md`), après accord ; aucune notification.
- Dépendance : `python-pptx` (`pip install python-pptx`) et Pillow (dimensions du logo).

Fiche au clic du planning HTML : panneau latéral (activité, dates, environnement, par maison, systèmes branchés avec statut et risques mis en évidence). Titre traduit par `label_fr` sur l'élément de `planning.json` ; lignes « Libellé : valeur » de `info` rendues en tableau.

Situation technique : `from_technical: {"page": n}` lit `technical.yml` (domaine, sujet, statut, situation, levier,
échéance) et découpe les pages par poids (une situation à puces compte plus) ; déclarer plus de pages que
nécessaire, les pages vides sont retirées du deck.

## Charte couture (`couture.py`) : deck de point projet

Rendu PPTX direct (python-pptx), charte L1 « couture » : slides blanches, sans-serif fin, filets noirs, petites
capitales espacées, aplats gris, rouge seulement pour ce qui est en retard ou bloquant. Source :
`profiles/<mission>/dossier/<deck>.json`, puis :

```bash
python3 framework/departements/studio/generators/dossier/couture.py <mission> --deck <deck>.json --pptx <sortie>.pptx --today AAAA-MM-JJ
```

Version française : `framework/lib/pptx_translate.py EN.pptx FR.pptx` (OPENAI_API_KEY en variable d'environnement,
jamais dans un fichier), puis relecture du rendu. Tout texte nouveau passe d'abord par `framework/lib/gpt_rewrite.py`.

Types de slide (`kind`), avec leurs clés principales :

| kind | Usage | Clés |
|---|---|---|
| `cover` | Couverture ; `brand: true` = charte client (photo, logo, Montserrat) | `title`, `sub`, `owner`, `brand` |
| `contents` | Agenda, calculé depuis les slides jusqu'au `divider` ; `toc: false` exclut une slide | - |
| `divider` | Intercalaire « Appendix » (charte client si `brand`) | `brand` |
| `staffing` | Organisation en tuiles, avatars, `grid` pour une colonne pleine hauteur | `rows[{area, owner, teams, tag}]`, `grid` |
| `upcoming` | Fait la semaine passée et à venir, une ligne par jalon avec porteur | `items[{d, t, ctx, who, done}]` |
| `houses` | Options d'ordre de go-live : numéro, pilule de statut, ordre en clair, perspectives, encart risque, points ouverts | `options[{houses, state, tag, h, seq, t}]`, `reasons`, `risk_h`, `risk`, `open` |
| `design_lots` | Design par Maison : 2 lots (design détaillé, composants), specs, pilule de date sous le logo (rouge si en retard), bandeau « To unblock » en gros | `override`, `targets{house: [texte, late]}`, `unblock: [gros, détail]` |
| `build_phases` | Avancement par phase en 4 cartes : barre globale (dev + QA), Développement et QA à gauche, Dev test et STG Live à droite, encart « To watch » avec une ou deux lignes de dépendances par Maison | `phases{P1: {name, sprint, scope, on_devtest, soon, stg, dev_done, qa_pct, qa_label}}`, `okta{label, text, sub, houses[{h, rows[[nom, st, texte]]}]}` |
| `progress_rows` | Chantiers principaux : barre, état, colonne risque (On track / To watch / At risk, picto) | `rows[{group} ou {name, pct, state, note, risk}]` |
| `envplan` | Gantt au jour (`days: true`), une ligne par sujet, puis encarts par environnement avec pastilles : en place, attendu, « ! » manquant, rouge ouvert ; légende à côté du titre avec `legend_top` | `lanes`, `cards[{h, sub, rows[{s, t, d}]}]`, `lane_h`, `card_row`, `card_top` |
| `house_agenda` | Démos et formations : un encart « All Houses » puis un par paire de Maisons (logos), l'intitulé d'abord puis la date en gras | `groups[{title, logos, sub, rows[{k, t, d, h, sub, st}]}]`, `band` |
| `focus` | Tuiles colorées (une rouge pâle par alerte) : grand chiffre, phrase, puces « gras + détail » ; sert aussi pour la slide « Main risks » | `cols[{h, alert, big, sub, items[[lead, texte]]}]`, `watch` |
| `critical` | Chemin critique vers le go-live | voir le JSON du deck kering |
| `decisions_big`, `slips` | Décisions de la semaine ; actions qui ont glissé (date barrée, nouvelle date) | `items` |

Règles de rendu : toute date `jj/mm` d'un jalon est en gras (`_dated`) ; une ligne par sujet dans un Gantt (deux
choses à montrer = deux lignes) ; pas de nouvelle ligne de Gantt quand une phrase dans l'encart suffit.
