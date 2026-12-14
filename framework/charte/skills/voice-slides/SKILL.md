---
name: voice-slides
description: Ton des slides du dossier projet (HTML 16:9 et PPTX) - titres courts sans verbe, légende explicative en prose posée dans le ton du CR partenaire, unités en jours. À appliquer à tout texte écrit sur une slide ou un bloc du dossier projet, avec la charte du skill slide-style.
user-invocable: true
---

# Ton des slides

Ton propre aux slides : il complète la charte visuelle du skill `slide-style`. Le contenu d'une slide qui
reflète un livrable (weekly, CR partenaire, situation des sujets) garde **le ton de sa source** ; ce ton
ne règle que ce que la slide ajoute : titre, sur-titre, légende, libellés.

## Titre
- 1 à 4 mots, sans verbe, sans chiffre, sans conclusion : « Planning », « Tableau des états »,
  « Responsabilités inter-équipes ».

## Sur-titre
- En casse normale, gris, `Section · précision` : une période, une date, un périmètre
  (« Sprint 3 · du 17 au 28 novembre »). Jamais un constat.

## Légende (sous le titre)
- Deux à quatre phrases complètes, posées, dans le registre du **CR partenaire** : courtoises, précises,
  sans jargon non expliqué, sans abréviation interne.
- Elle dit **ce que la slide représente et comment la lire** : axes, colonnes, couleurs, repères, source
  des données, date d'arrêt.
- Elle **ne recopie aucun chiffre** visible dans la slide et ne conclut pas.
- Formules types : « Ce tableau présente, pour chaque… », « La courbe suit, jour après jour… »,
  « La case en aplat désigne… », « La dernière colonne indique… ».

## Libellés et unités
- En **jours** (1 point = 1 jour) ; le temps en **dates** (« 26/11 »), jamais en J+n.
- Statuts et niveaux avec les mots du registre ou du suivi des sujets, accordés (« Élevé », « Critique »,
  « À risque », « Bloqué »).
- **Casse normale partout** (décision du 26/11/2026) : sur-titres, en-têtes de tableau, légendes, titres de
  section, pied de page. Jamais de texte en capitales, ni tapé ni par style. Français, accents corrects.

## Passage systématique par ChatGPT

Tout texte écrit ou modifié dans un livrable passe par ChatGPT avant d'être publié : textes des slides (PowerPoint et
decks du dossier), lignes du fichier d'actions (onglets Actions, Decisions, Information) et RIDA. Outil :
`python3 framework/lib/gpt_rewrite.py <slides|actions> textes.json sortie.json --report rapport.md`
(clé dans la variable d'environnement `OPENAI_API_KEY`, jamais écrite dans un fichier ; si elle manque, la demander).
Le script refuse toute reformulation qui change une date, un chiffre, un nom ou le sens (« still », « not »,
« to confirm »...) et garde alors le texte d'origine. Relire ensuite le rapport, écarter ce qui sonne faux (sigle ou
chiffre en tête de phrase, jargon comme « post-migration »), puis montrer l'avant / après à l'utilisateur pour tout
changement du fichier d'actions avant de le publier.
