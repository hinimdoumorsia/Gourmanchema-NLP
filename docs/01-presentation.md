# 1. Présentation du Projet

## Contexte

Le **Gourmantchéma** (aussi orthographié Gourmanchéma, Gulmancema, Gulimancema ou Mooré : *Gourma*) est une langue de la famille **Gur** (Niger-Congo), parlée par environ **1,1 à 1,5 million de personnes**, principalement au **Burkina Faso** (~772 000 locuteurs, régions du Centre-Est, Centre-Nord, Est et Sahel), et dans une moindre mesure au **Togo** (~204 000), au **Niger** (~72 000) et au **Bénin** (~61 000).

Malgré ce nombre de locuteurs conséquent, le Gourmantchéma est **très peu représenté dans les ressources numériques et les outils de traitement automatique des langues (TAL)**. Il n'existe à notre connaissance aucun corpus lexical structuré, librement réutilisable, permettant d'entraîner ou d'évaluer des modèles de langue pour cette langue.

## Problématique

- La première source traitée est un **dictionnaire papier numérisé** (PDF), riche et détaillé, mais **non structuré** : c'est un document de mise en page à deux colonnes, pensé pour la lecture humaine, pas pour l'exploitation informatique. D'autres sources (voir [2. Sources des Données Brutes](02-donnees-brutes.md)) sont en cours d'ajout pour élargir le dataset.
- Le vocabulaire grammatical utilisé par ce dictionnaire (`yèli.`, `mámáado.`, `genre:`, `Pluriel:`, `synonyme:`, `Catégorie :`, etc.) est **spécifique à cet ouvrage** et ne suit aucune convention standard de balisage lexicographique.
- Convertir ce PDF en un jeu de données exploitable demande donc un pipeline capable de **repérer, découper et structurer** des milliers d'entrées lexicales, avec leurs traductions française et anglaise, leurs exemples d'usage, et leurs annotations grammaticales.

## Objectif du projet

Construire, à partir de ce dictionnaire PDF, un **dataset structuré Gourmantchéma ⇄ Français ⇄ Anglais**, exploitable pour :

1. La préservation numérique de la langue.
2. La recherche en linguistique et en TAL.
3. L'entraînement ou l'évaluation de modèles de langue (traduction, dictionnaire numérique, etc.).

## Approche retenue

Le pipeline construit dans ce projet :

1. **Extrait** le texte brut du PDF (moteur PyMuPDF, choisi après un comparatif de plusieurs moteurs — voir [3. Pipeline d'Extraction](03-pipeline.md)).
2. **Segmente** ce texte en blocs cohérents (regroupement de pages).
3. **Structure** chaque bloc en JSON via un LLM (Claude, Groq/Llama ou Gemini), qui repère les entrées lexicales, leurs sens, leurs traductions et leurs exemples.
4. **Valide** la sortie (schéma Pydantic, détection de doublons, contrôles de qualité).
5. **Assemble** le résultat final en CSV / XLSX / Parquet.

Le dictionnaire source comptant **1609 pages**, le travail d'extraction a été **réparti entre 3 personnes**, chacune traitant environ un tiers du document avec la même chaîne d'outils, avant fusion en un dataset unique.

## Résultat obtenu

Le dataset final (voir [4. Format du Dataset Final](04-format-dataset.md)) couvre l'intégralité des 1609 pages du dictionnaire :

- **25 689 lignes** au total
- **18 311 lemmes uniques**
- **18 496 lignes de définition** + **7 193 lignes d'exemple d'usage**

## Public cible

- Chercheurs et chercheuses en linguistique et en langues Gur.
- Développeurs et développeuses en TAL / NLP souhaitant travailler sur une langue peu dotée.
- Locuteurs et communauté Gourmantchéma intéressés par la préservation numérique de leur langue.
- Traducteurs et lexicographes.

## Licence et disponibilité

Le pipeline (code) est disponible sur le dépôt GitHub du projet. Les conditions de réutilisation du dataset dépendent des droits associés à l'ouvrage source ; voir la section [11. Contact](11-contact.md) pour toute question à ce sujet.
