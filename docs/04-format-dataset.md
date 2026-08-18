# 4. Format du Dataset Final

## Formats disponibles

Le dataset final (`dataset_final.xlsx` et ses équivalents) est produit dans **trois formats** :

| Format | Usage |
|---|---|
| **CSV** (UTF-8 avec BOM) | Ouverture universelle, y compris directement dans Excel avec les accents corrects |
| **XLSX** | Consultation et relecture humaine (en-têtes figées, largeur de colonnes automatique) |
| **Parquet** | Chargement rapide et typé pour l'analyse de données (pandas, notebooks, entraînement de modèles) |

## Statistiques du dataset final

| Métrique | Valeur |
|---|---|
| Lignes totales | **25 689** |
| Lignes de type `definition` | 18 496 |
| Lignes de type `example` | 7 193 |
| Lemmes uniques | 18 311 |
| Pages sources couvertes | 1 à 1609 (intégralité du dictionnaire) |

## Structure : format "long"

Le dataset n'est **pas** organisé une ligne par mot-vedette. Chaque **sens** d'un mot donne une ligne de type `definition`, et chaque **exemple d'usage** rattaché à ce sens donne une ligne de type `example` supplémentaire. Un même lemme peut donc apparaître sur plusieurs lignes : une fois par sens, plus une fois par exemple illustrant ce sens.

## Schéma des colonnes

| Colonne | Type | Description |
|---|---|---|
| `id` | texte | Identifiant unique déterministe (hash de lemme + sens + type + contenu) |
| `lemma` | texte | Le mot-vedette (peut porter un suffixe numérique pour distinguer des homonymes, ex. `kap1`, `kap2`) |
| `sense_id` | entier | Numéro du sens pour ce lemme (1, 2, 3…) |
| `pos` | texte | Catégorie grammaticale (`nom`, `verbe`, `adjectif`, `adverbe`…) — peut être vide |
| `type` | texte | `definition` ou `example` |
| `gourmantchema` | texte | Le mot ou la phrase en Gourmantchéma |
| `french` | texte | Traduction française |
| `english` | texte | Traduction anglaise |
| `grammar_notes` | texte | Notes grammaticales brutes issues du dictionnaire (genre, pluriel, formes aspectuelles, catégorie…) |
| `synonyms` | texte | Synonymes séparés par `;` |
| `source_page` | entier | Page du PDF source (voir limite connue ci-dessous) |
| `validation_humaine` | texte | `oui` / `non` — indique si la ligne a été relue par un humain (voir [10. Conclusion](10-conclusion.md)) |
| `source_bloc` | numérique | Identifiant interne du bloc d'extraction ayant produit la ligne (traçabilité, présent sur une partie du dataset) |

## Exemple de lignes

```csv
id,lemma,sense_id,pos,type,gourmantchema,french,english,grammar_notes,synonyms,source_page,validation_humaine
3f7b0016b33a,dagbengu,1,,definition,dagbengu,"concession abandonnée, maison en ruines","abandoned compound, family house, ruined house","genre: gu/di; Pluriel: dagbendi; synonyme: diekuongu, diebuoli, dielukaagu, diegbengu",diekuongu;diebuoli;dielukaagu;diegbengu,259,non
c499be37c345,kpà7,1,verbe,definition,kpà7,assassiner,"murder, assassinate",formes aspectuelles: kù/kpànà. synonyme: kuni. mámáado,,656,non
```

## Limites connues du dataset

- **Attribution de page : corrigée depuis, mais pas encore régénérée sur ce dataset.** Dans les premières versions du pipeline, `source_page` était calé sur la **première** page d'un bloc multi-pages, avec une marge d'erreur possible de ±1 page pour une entrée provenant en réalité de la page suivante. Cette limite a depuis été corrigée dans le code (repérage du numéro de page réellement imprimé dans le contenu de chaque page, plus fiable que la position physique dans le fichier — voir [3. Pipeline d'Extraction](03-pipeline.md) et [6. Problèmes Rencontrés et Solutions](06-problemes.md)). `dataset_final.xlsx` ayant été produit **avant** cette correction, il peut encore présenter cette imprécision ; un nouveau run du pipeline sur le PDF source la corrigerait.
- **`validation_humaine` vaut `non` sur l'ensemble du dataset actuel.** Aucune relecture humaine systématique n'a encore été faite ; le dataset reflète directement la sortie du pipeline LLM + validation automatique. Voir [10. Conclusion](10-conclusion.md) pour les perspectives sur ce point.
- **Champs parfois vides**, reflet fidèle de la densité variable du dictionnaire source : `pos` n'est renseigné que lorsque le LLM a pu l'identifier clairement, `grammar_notes` et `synonyms` sont absents pour les entrées les plus simples, et une minorité d'entrées n'ont qu'une traduction (française **ou** anglaise, jamais aucune des deux — c'est la règle de validation minimale, voir [3. Pipeline d'Extraction](03-pipeline.md)).
