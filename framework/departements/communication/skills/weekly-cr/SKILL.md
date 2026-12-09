---
name: weekly-cr
description: CR d'équipe de la semaine (« point de la semaine ») - tous les sujets abordés depuis lundi, rendus au template CR (générateur partner-report) avec les choix actés en tête et chaque autre sujet en « À valider ». Différent du weekly-report (rapport d'activité perso) et du CR d'un seul call. À utiliser pour « fais le CR de la semaine », « CR weekly », « fais le point de tous les sujets depuis lundi », « récap de la semaine pour l'équipe ». Rendu texte uniquement : rien n'est envoyé.
argument-hint: "<mission> [jour de début, défaut lundi]"
user-invocable: true
---

# CR weekly (point de la semaine)

Un mail d'équipe qui fait l'état de **tous les sujets abordés depuis lundi**, au format du CR partenaire.
Le fond vient des sources de la semaine ; la mise en forme vient **toujours** du générateur
`partner-report` (`framework/departements/communication/generators/partner-report/cr_partenaire.py`).
On applique aussi `framework/REDACTION.md` et le skill de voix du porteur (ex. `voice-maximilien`).

## 1. Collecter (lecture seule)

Période : du lundi de la semaine (ou du jour donné) jusqu'au jour du CR inclus. Sources, dans cet ordre :

1. **Le CR weekly précédent** de la mission (`profiles/<mission>/cr/*_weekly.json`, le plus récent) :
   c'est la base. Chaque sujet ouvert y figure ; on met à jour son état, on ne le perd pas.
2. **Les CR de call de la semaine** déjà produits (deep dives, calls dédiés) : leurs décisions sont reprises
   telles qu'elles ont été validées par l'utilisateur.
3. **Les comptes rendus de réunion** de la période (Notion « Mes réunions », Omi), **transcription
   comprise** : le résumé automatique se trompe sur qui fait quoi et présente souvent une piste comme une
   décision. Chaque réunion de la période est lue, y compris les points récurrents (weekly tracking,
   synchro design, refinement...) : un point récurrent oublié est un sujet manquant.
4. **Le weekly de pilotage** (skill de lecture du steering de la mission) et le planning (`planning.json`).
5. **Le suivi des sujets** (Notion) et les signaux en attente de la mission (`state/teams-watch.json`,
   `pending`).

## 2. Classer chaque sujet

- **Acté** : une décision a été prise et validée (call dédié, mail de référence, décision du porteur).
  On dit la décision, le pourquoi en puces, l'impact, puis une prochaine étape. Une décision dont le
  porteur n'a pas confirmé qu'elle est actée reste en « À valider ».
- **À valider** : tout le reste. Ce qui a été **évoqué** s'écrit comme une piste (« Piste évoquée, à
  confirmer », futur, « X attend les informations qui lui permettront de... ») ; quand rien n'est
  décidé, on l'écrit (« Aucune décision n'a été prise »).

Ordre : les sujets actés d'abord, dans l'ordre demandé par le porteur (par défaut : du plus métier au
plus transverse, le planning en dernier des actés), puis les « À valider » par criticité. Titre préfixé
« **Acté :** » ou « **À valider :** ».

## 3. Rédiger

- **Intro** : la période (« depuis lundi JJ/MM ») et la liste à puces des réunions couvertes ; puis une
  phrase qui annonce les sujets actés et le reste en « À valider ».
- **Un point par sujet**, situation **aérée** :
  - phrases courtes, un bloc par idée, une ligne vide entre les blocs ;
  - dès trois éléments : liste à puces, un seul niveau d'indentation ;
  - **état des lieux par entité** (maison, équipe, partenaire) : un **tableau** avec une ligne par entité
    et une colonne par étape (ex. Flow présenté / Retours reçus / Retours appliqués / Composants lot 1 / Lot 2),
    chaque cellule en « ✓ date », « ✗ date prévue » ou « En cours ». Sous le tableau, une liste « Précisions : »
    avec ce qui ne tient pas dans une cellule (détails restants, validations internes, raison d'un retard).
    Cohérence : les colonnes d'étape datée portent toujours une date ou « date à confirmer » ; les colonnes
    d'avancement (ex. Composants lot 1, Composants lot 2) portent un statut seul (✓ Terminés, En cours,
    ✗ Pas démarrés). Intitulés complets, jamais abrégés. Une légende d'une ligne sous le tableau.
    Pour Teams, fournir aussi le tableau en HTML (`profiles/<mission>/cr/AAAA-MM-JJ_<sujet>_teams.html`) :
    il se copie depuis le navigateur et se colle dans Teams en gardant ses cases.
    Une date inconnue s'écrit « à confirmer », jamais devinée ;
  - un terme maison s'explique la première fois (ex. « lot 1 : drawers de connexion et création de compte »).
- **Une seule prochaine étape** par sujet, porteur nommé, jalon en gras. Action de développement :
  « à prendre en compte par l'équipe de développement », jamais un prénom de développeur, jamais de
  ticket ni de PR (les lead devs peuvent être nommés).
- **Conclusion** : état de la situation daté (ce qui est tranché en puces, ce qui conditionne la suite),
  puis « **Prochaine étape de mon côté :** » avec un jalon en gras.
- Règles de la mission : nom du projet tel que défini (ex. KORE, jamais Core), `[brand].com`, pas de
  tiret cadratin ni de point médian, rien d'inventé.

## 4. Rendre et archiver

1. Écrire le JSON (format `partner-report` : `{partner, meeting, date, intro, points, closing}` ; un
   point acté sans suite possible prend `decision: true`) dans
   `profiles/<mission>/cr/AAAA-MM-JJ_weekly.json`, **et toujours sa version anglaise** dans
   `profiles/<mission>/cr/AAAA-MM-JJ_weekly.en.json` (même contenu, `"lang": "en"`, titres « Decided: » /
   « To validate: »). Toute correction de l'utilisateur est reportée dans les deux.
   **Livrables à venir** : quand la mission a un `deliverables.yml`, ajouter `"deliverables": {"horizon": 14}` aux
   deux JSON. Le rendu ajoute après les sujets un point « Livrables attendus d'ici le JJ/MM » calculé depuis la date
   du CR (`livrables/upcoming.py`) : en retard, dus dans l'horizon, puis « Sans échéance, à dater en priorité »
   (en cours ou bloqué sans date, date floue, étape suivante d'une étape déjà datée). Le reste n'apparaît qu'en
   compteur ; la liste complète reste dans l'Excel. Ne jamais recopier cette liste à la main dans `points`.
2. Rendre : `python3 <pm-framework>/framework/departements/communication/generators/partner-report/cr_partenaire.py
   --input <json> --mission <mission> [--lang en] [--html <page.html>]` (Python 3.10 ou plus).
   `--html` écrit aussi une page autonome à la charte (tableaux compris).
3. Livrables : le CR weekly fait partie des livrables de la mission, en anglais et en français. Le
   `livrables.json` de la mission porte deux entrées `{"from": "cr", "input": "cr/*_weekly.en.json", "lang": "en"}`
   et `{"from": "cr", "input": "cr/*_weekly.json", "lang": "fr"}` (le plus récent gagne) ; les ajouter si
   elles manquent, puis `pm.py run livrables <mission> --build`.
4. Donner le CR dans la conversation **comme un message normal**, jamais dans un bloc de code.
   Signaler hors du mail : les dates déduites, les noms incertains, les sujets écartés et pourquoi.
5. Quand l'utilisateur corrige ou colle sa version, **sa version devient la base** : reporter ses
   changements dans le JSON archivé avant toute nouvelle génération.

## Garde-fous

- Rien n'est envoyé (ni mail, ni brouillon, ni Teams) sans demande explicite.
- Rien n'est écrit dans Notion, Office ou Jira par ce skill ; reporter les sujets dans les livrables
  (suivi des sujets, slides de situation technique) est une étape séparée, proposée à la fin.
