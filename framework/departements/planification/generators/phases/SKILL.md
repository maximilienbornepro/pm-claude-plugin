---
name: phases
summary: Avancement des phases de build depuis le backlog Jira (lecture seule) - relevé quotidien par phase et par fonctionnalité, historique pour le burn-down, slides « Avancement des phases », « Détail par phase », « Avancement par fonctionnalité » et « Burn-down du build » du dossier projet.
meta:
  produces: phases-progress
  consumes: [jira, phases.yml]
  mcp_deps: [jira]
  cost: light
  status: beta
---

# Générateur `phases`

Pour une mission dont le Jira n'a ni estimations fiables ni champ « phase » (cas KORE), on compte des **tickets**
et on construit le burn-down à partir de **relevés quotidiens** plutôt que des dates de résolution.

## Configuration : `profiles/<mission>/phases.yml`

- `jira.jql` : la requête des tickets de build (epics parents).
- `states` : statuts Jira regroupés en `todo`, `dev`, `review`, `done` (+ `rejected`, exclu).
- `phases` : `id`, `name` / `name_fr`, `start` (début du build dans le planning), `due` (livraison), règles de
  rattachement : `keywords` (mots du titre, sans les [tags]), `tags` (dernier [tag] du titre), `parents` (epic),
  `labels`, `tags_first: true` (le tag l'emporte sur les mots-clés).
- `match_order` : ordre d'évaluation des mots-clés, le plus spécifique d'abord.
- `areas` : domaines fonctionnels de la grille (`keywords`, `tags`, `first_tags`).
- `build_end` : fin du build (cible de la droite idéale du burn-down).

## Relevé (lecture seule Jira)

1. Exporter la recherche Jira (`jira.jql`) en JSON : connecteur Atlassian (`searchJiraIssuesUsingJql`, champs
   summary, status, issuetype, parent, labels), toutes les pages, dans `profiles/<mission>/state/jira/AAAA-MM-JJ_pN.json`.
2. `python3 phases.py <mission> --snapshot state/jira/<date>_p*.json [--date AAAA-MM-JJ]` : ajoute le relevé à
   `state/phases_history.json` (un par jour) et affiche l'état ; signale les tickets hors phase (règle à compléter).
3. `pm.py run dossier <mission> --build` puis `livrables --build` : les slides `from_phases` se mettent à jour.

## Slides (`from_phases: {"view": ...}`)

| view | slide | contenu |
|---|---|---|
| `progress` | progress | % de tickets terminés par phase, trait bordeaux = avancement attendu à date (prorata du temps entre début et livraison) |
| `table` | table | terminés / en revue / en dev / à démarrer, temps écoulé, statut (Dans les temps, En retard : plus de 15 points sous le temps écoulé, Échéance dépassée, Terminé) |
| `areas` | table | même chose par fonctionnalité, avec une barre texte |
| `burndown` | burndown | tickets restants sur les phases de build, un point par relevé, idéal jusqu'à `build_end`, tendance dès deux relevés |

Garde-fous : lecture seule Jira ; n'écrit que l'historique local. Ne jamais déduire un retard d'un seul relevé
sans le dire : l'indicateur compare des tickets, pas de la charge.
