# 2. Sources des Données Brutes

## Sources utilisées

Le projet ne se limite pas à une seule source : l'objectif est d'élargir progressivement le corpus. Voici les sources traitées ou en cours de traitement à ce stade :

| Source | Fichier | Format | Statut |
|---|---|---|---|
| Dictionnaire Gourmantchéma ⇄ Français ⇄ Anglais | `dictionnaire_gulmance.pdf` | PDF, 2 colonnes, 1609 pages | ✅ Traité intégralement |
| Bible en Gourmantchéma | — | — | 🔄 Extraction en cours |

D'autres sources sont activement recherchées pour continuer à faire grossir le dataset ; cette page sera mise à jour au fur et à mesure qu'elles seront identifiées et traitées.

Pour le dictionnaire (première source traitée), le texte source était déjà numérique et de bonne qualité (voir ci-dessous), ce qui a permis de concentrer l'effort d'ingénierie sur l'étape de **structuration** plutôt que sur le nettoyage de bruit.

## Caractéristiques du PDF source

Un script de comparatif (`scripts/benchmark_extraction.py`) a été utilisé pour caractériser précisément ce PDF avant de choisir la stratégie d'extraction :

- **PDF "born-digital" (texte natif), pas scanné.** Vérifié systématiquement sur l'ensemble des 1609 pages : aucune page n'est pauvre en texte natif. Cela signifie qu'aucune étape d'OCR n'est nécessaire dans le cas normal — un point de conception important, détaillé dans [3. Pipeline d'Extraction](03-pipeline.md).
- **Mise en page à deux colonnes**, avec un ordre de lecture qu'il faut respecter lors de l'extraction (certains moteurs mélangent les colonnes, voir le comparatif).
- **Diacritiques toniques nombreuses** (ex. `è`, `à`, `ì`, `ñ`, `ŋ`…), essentielles au sens en Gourmantchéma, et donc un critère déterminant dans le choix du moteur d'extraction.
- **Vocabulaire grammatical propre à l'ouvrage** : chaque entrée peut comporter des champs comme `genre:`, `Pluriel:`, `synonyme:`, `Catégorie :`, `composantes:`, `formes aspectuelles:`, `Emprunt:`, ainsi que des marqueurs de catégorie grammaticale spécifiques (`yèli.` pour les noms, `mámáado.` pour les verbes, etc.).
- **Entrées homonymes numérotées** : quand un même mot correspond à plusieurs entrées distinctes (sens totalement différents), le dictionnaire les numérote directement dans le texte source (ex. `jiga5`, `jiga6`, `kap1`… `kap6`). Ce n'est pas un artefact du pipeline : c'est fidèlement repris du PDF.
- **Entrées à densité variable** : certaines entrées sont de simples définitions courtes, d'autres sont de véritables articles avec plusieurs sens, synonymes, exemples d'usage et parfois des proverbes (`Kp :`).

## Répartition du travail entre l'équipe

Le dictionnaire (1609 pages) a été **divisé en trois plages de pages à peu près égales**, une par membre de l'équipe, chacun exécutant la même chaîne d'extraction sur sa portion :

| Membre | Plage de pages (exemple) |
|---|---|
| Membre 1 | pages 1 – 537 |
| Membre 2 | pages 538 – 1073 |
| Membre 3 | pages 1074 – 1609 |

Les trois portions ont ensuite été **fusionnées** en un seul dataset final (`dataset_final.xlsx`), qui couvre l'intégralité du document (pages 1 à 1609).
