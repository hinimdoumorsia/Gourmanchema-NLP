# 9. Glossaire

## Termes linguistiques

| Terme | Description |
|---|---|
| **Gourmantchéma** | Langue de ce projet, aussi orthographiée Gourmanchéma, Gulmancema, Gulimancema, ou Gourma. Environ 1,1 à 1,5 million de locuteurs au Burkina Faso, Togo, Niger et Bénin. |
| **Langue Gur** | Famille linguistique (branche du Niger-Congo) à laquelle appartient le Gourmantchéma. |
| **Lemme** | Le mot-vedette d'une entrée de dictionnaire, sous sa forme canonique. |
| **Sens (`sense_id`)** | Une acception particulière d'un lemme, lorsqu'un même mot a plusieurs significations. |
| **Homonyme numéroté** | Convention du dictionnaire source : deux mots qui s'écrivent pareil mais ont des sens totalement différents sont numérotés (`kap1`, `kap2`…), directement dans le texte du PDF. |
| **Entrée lexicale** | L'article complet consacré à un lemme dans le dictionnaire (définitions, notes grammaticales, synonymes, exemples). |

## Vocabulaire grammatical du dictionnaire source

Ce dictionnaire utilise son propre système d'abréviations, différent des conventions lexicographiques standards. Ces marqueurs, rencontrés tels quels dans le texte source, sont ceux que le pipeline (et le LLM de structuration) doit reconnaître :

| Marqueur | Signification |
|---|---|
| `yèli.` | Marqueur de nom (catégorie grammaticale) |
| `mámáado.` | Marqueur de verbe (catégorie grammaticale) |
| `genre:` | Classe nominale du mot (ex. `gu/di`, `u/i`) |
| `Pluriel:` | Forme plurielle du mot |
| `synonyme:` | Synonyme(s) du mot |
| `Catégorie :` | Catégorie sémantique (ex. Animaux, Oiseau, Nourriture, Bâtiment…) |
| `composantes:` | Décomposition morphologique du mot |
| `formes aspectuelles:` | Formes verbales selon l'aspect (ex. `kù/kpànà`) |
| `Emprunt:` | Indique que le mot est un emprunt à une autre langue (ex. au français) |
| `Kp :` | Introduit un proverbe ou une expression figée illustrant l'usage du mot |

## Termes techniques (pipeline / TAL)

| Terme | Signification |
|---|---|
| **NLP / TAL** | Natural Language Processing / Traitement Automatique des Langues |
| **LLM** | Large Language Model — modèle de langue utilisé ici pour structurer le texte brut en JSON |
| **PDF "born-digital"** | PDF dont le texte est natif (pas une image scannée), extractible directement sans OCR |
| **OCR** | Reconnaissance optique de caractères — extraction de texte à partir d'une image |
| **Segmentation / bloc** | Découpage du texte source en unités traitées une par une par le LLM |
| **Prompt système** | Instructions données au LLM avant chaque appel, définissant la tâche et les règles à respecter |
| **Rate limit** | Limite du nombre de requêtes ou de tokens autorisés par un fournisseur d'API sur une période donnée |
| **Token** | Unité de texte comptée par les API LLM (approximativement une fraction de mot) ; sert de base à la facturation et aux quotas |
| **JSONL** | JSON Lines — un objet JSON par ligne, souvent utilisé pour les corpus d'entraînement |
| **CSV / XLSX / Parquet** | Formats d'export du dataset final (voir [4. Format du Dataset Final](04-format-dataset.md)) |
| **Pydantic** | Bibliothèque Python utilisée pour valider strictement la structure des entrées extraites |
| **API** | Application Programming Interface — interface de programmation, ici celle des fournisseurs LLM |
