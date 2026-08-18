# 2. Sources des Données Brutes

## Une source unique : le dictionnaire papier numérisé

Contrairement à d'autres projets de constitution de corpus (qui combinent souvent plusieurs sources : Bible, radio, réseaux sociaux, manuels scolaires…), ce projet repose sur **une source unique et fiable** :

| Source | Fichier | Format | Pages | Statut |
|---|---|---|---|---|
| Dictionnaire Gourmantchéma ⇄ Français ⇄ Anglais | `dictionnaire_gulmance.pdf` | PDF, 2 colonnes | 1609 | ✅ Traité intégralement |

Ce choix a une conséquence importante sur toute la suite du pipeline : **il n'y a pas d'étape de collecte/scraping**, et la qualité du texte source est excellente (voir ci-dessous), ce qui a permis de concentrer tout l'effort d'ingénierie sur l'étape de **structuration**, pas sur le nettoyage de bruit.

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

## Ce qui a été volontairement écarté

Un ancien dossier d'expérimentation (`decoupagePDF/`, découpage du PDF en centaines de mini-fichiers de 2 pages) avait été exploré en amont du projet mais n'a jamais été branché au pipeline réel : il a été laissé de côté au profit d'une segmentation directement pilotée par `PyMuPDF` sur le PDF source complet (voir [3. Pipeline d'Extraction](03-pipeline.md)).
