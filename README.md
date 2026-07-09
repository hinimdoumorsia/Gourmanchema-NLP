# Pipeline d'extraction lexicale Gourmantchéma → Français → Anglais

Infrastructure complète pour transformer un dictionnaire PDF bilingue/trilingue
(Gourmantchéma → Français → Anglais) en un dataset CSV/XLSX propre, structuré
et traçable, exploitable pour l'entraînement de modèles de traduction
automatique (NMT) ou d'autres tâches NLP.

```
PDF / texte brut
   → extraction intelligente (PyMuPDF + OCR fallback)
   → structuration par LLM (Claude / Groq / Gemini)
   → validation automatique (Pydantic + règles métier)
   → dataset.csv / dataset.xlsx
```
## **Démonstration**
Vous trouverez en pièce jointe une courte démonstration de l'état actuel du projet. Elle présente les résultats obtenus avec la première version de notre pipeline d'extraction.
![Démonstration du pipeline](image/mon-demo.gif)
## Sommaire

- [Architecture](#architecture)
- [Installation](#installation)
- [Configuration](#configuration)
- [Utilisation](#utilisation)
- [Format du dataset final](#format-du-dataset-final)
- [Fonctionnement détaillé des modules](#fonctionnement-détaillé-des-modules)
- [Reprise après interruption](#reprise-après-interruption)
- [Tests](#tests)
- [Limites connues et pistes d'amélioration](#limites-connues-et-pistes-damélioration)

## Architecture
découpagePDF
```
project/
│
├── data/                     # PDF source à traiter
├── découpagePDF/             # Contennant donc les pdf decouper en deux pages deux page chacun
├── templates/                # Contennant donc le fichier index.hmtl pour notre frontend
├── output/                   # dataset.csv, dataset.xlsx, fichier de progression
├── logs/                     # pipeline.log, invalid_entries.json
├── cache/                    # cache disque des réponses LLM (clé = hash du bloc)
│
├── src/
│   ├── pdf_extractor.py      # PDF -> texte -> nettoyage -> blocs d'entrées
│   ├── llm_extractor.py      # blocs -> JSON structuré via LLM (multi-provider)
│   ├── cache.py               # cache disque des appels LLM
│   ├── validator.py          # validation Pydantic + doublons + caractères
│   ├── dataset_builder.py    # génération CSV / XLSX
│   ├── models.py             # schémas Pydantic (SenseEntry, DatasetRow...)
│   └── main.py                # orchestration CLI + reprise après interruption
│
├── tests/                     # tests unitaires (pytest)
├── config.py                  # configuration centralisée (.env)
├── requirements.txt
├── .env.example
└── README.md
```

Chaque module a une responsabilité unique et peut être testé/réutilisé
indépendamment (par exemple, `pdf_extractor` peut être utilisé seul pour
inspecter le découpage sans consommer de crédits API).

## Installation

```bash
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### OCR (optionnel mais recommandé pour un dictionnaire scanné)

Le module OCR s'appuie sur Tesseract. Installer le binaire système :

```bash
# Debian / Ubuntu
sudo apt-get install tesseract-ocr tesseract-ocr-fra

# macOS (Homebrew)
brew install tesseract tesseract-lang
```

Si Tesseract n'est pas installé, le pipeline continue de fonctionner sur le
texte natif du PDF (l'OCR est simplement désactivé automatiquement, avec un
avertissement dans les logs).

## Configuration

```bash
cp .env.example .env
```

Renseigner au moins une clé API dans `.env` :

```dotenv
DEFAULT_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```

Les fournisseurs supportés sont `anthropic` (Claude), `groq` et `gemini`.
Il suffit de configurer la clé du fournisseur choisi ; les autres peuvent
rester vides. Le fournisseur peut aussi être changé à la volée via
`--provider` en ligne de commande, sans toucher au `.env`.

## Utilisation

### Extraction complète

```bash
python -m src.main --input data/dictionnaire.pdf --output output/dataset.csv
```

### Choisir un fournisseur LLM différent

```bash
python -m src.main --input data/dictionnaire.pdf --provider groq
```

### Traiter une plage de pages (utile pour un dictionnaire de plusieurs milliers de pages, en parallélisant le travail par lots)

```bash
python -m src.main --input data/dictionnaire.pdf --start-page 100 --end-page 250
```

### Vérifier le découpage avant de dépenser des appels LLM

```bash
python -m src.main --input data/dictionnaire.pdf --dry-run
```

Affiche uniquement le nombre de blocs candidats détectés après extraction
PDF + nettoyage + segmentation, sans appeler l'API.

### Reprendre un traitement interrompu

```bash
python -m src.main --input data/dictionnaire.pdf --output output/dataset.csv --resume
```

Voir la section [Reprise après interruption](#reprise-après-interruption).

### Toutes les options

```bash
python -m src.main --help
```

| Option           | Description                                                        | Défaut                |
|------------------|----------------------------------------------------------------------|------------------------|
| `--input`        | Chemin du PDF source (obligatoire)                                  | —                       |
| `--output`       | Chemin du CSV de sortie (le `.xlsx` est dérivé automatiquement)     | `output/dataset.csv`   |
| `--provider`     | `anthropic` \| `groq` \| `gemini`                                    | `DEFAULT_LLM_PROVIDER` |
| `--start-page`   | Première page à traiter (1-indexée)                                  | `1`                     |
| `--end-page`     | Dernière page à traiter (incluse)                                    | dernière page du PDF   |
| `--resume`       | Ignore les blocs déjà traités avec succès                            | désactivé               |
| `--flush-every`  | Nombre de blocs entre deux écritures incrémentales du dataset         | `25`                    |
| `--dry-run`      | Extraction + segmentation seulement, sans appel LLM                  | désactivé               |
| `--log-level`    | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR`                             | `LOG_LEVEL` du `.env`  |

## Format du dataset final

Colonnes du CSV/XLSX généré :

| Colonne             | Description                                                             |
|---------------------|---------------------------------------------------------------------------|
| `id`                 | Identifiant unique et déterministe (hash court)                          |
| `lemma`              | Mot principal (forme canonique)                                           |
| `sense_id`           | Numéro du sens (1, 2, 3... pour les entrées polysémiques)                |
| `pos`                | Catégorie grammaticale (nom, verbe, adjectif...)                          |
| `type`               | `definition` (le sens lui-même) ou `example` (une phrase d'usage)        |
| `gourmantchema`      | Texte en Gourmantchéma (lemme ou phrase d'exemple)                        |
| `french`             | Traduction / définition française                                        |
| `english`            | Traduction anglaise                                                       |
| `grammar_notes`      | Genre, classe nominale, pluriel, remarques grammaticales                  |
| `synonyms`           | Synonymes séparés par `;`                                                |
| `source_page`        | Page du PDF source (traçabilité)                                          |
| `validation_humaine` | `oui` / `non` / `à vérifier` — à remplir lors de la relecture humaine     |

Un lemme polysémique avec 2 sens et 1 exemple par sens génère donc 4 lignes
(2 lignes `definition` + 2 lignes `example`), chacune reliée par `lemma` +
`sense_id`.

## Fonctionnement détaillé des modules

### `pdf_extractor.py`

1. **`PDFExtractor`** lit chaque page via PyMuPDF. Si le texte natif d'une
   page est trop court (`OCR_MIN_CHARS_THRESHOLD`), la page est rasterisée
   et passée à Tesseract (OCR fallback pour les pages scannées en image).
2. **`TextCleaner`** supprime les artefacts courants : césures de fin de
   ligne, numéros de page isolés, en-têtes répétitifs, espaces/retours à
   la ligne multiples, caractères de contrôle.
3. **`EntrySegmenter`** découpe le texte nettoyé en blocs candidats à être
   une entrée lexicale, via une heuristique regex (mot + abréviation
   grammaticale en début de ligne). Si aucune structure claire n'est
   détectée, un mode de secours regroupe les lignes par paquets fixes —
   le LLM reste responsable de la structuration fine dans tous les cas.

### `llm_extractor.py`

- Prompt système strict (voir `SYSTEM_PROMPT`) qui interdit explicitement
  l'invention de traductions, impose la conservation exacte des accents et
  caractères spéciaux du Gourmantchéma, et impose une sortie JSON pure.
- **`LLMClient`** est une interface commune implémentée par
  `AnthropicClient`, `GroqClient` (API compatible OpenAI) et
  `GeminiClient` — changer de fournisseur ne change aucune autre partie
  du pipeline.
- Parsing JSON tolérant : si le modèle ajoute malgré tout du texte ou des
  balises markdown autour du JSON, `_extract_json` isole le premier bloc
  `{...}` valide.
- Cache systématique (voir `cache.py`) et retries avec backoff exponentiel
  sur erreurs réseau, rate limit ou JSON invalide.

### `cache.py`

Cache disque à clé = `sha256(provider + model + version_prompt + texte_du_bloc)`.
Empêche de payer deux fois le même appel API en cas de relance, de
`--resume`, ou de retraitement partiel du même PDF.

### `validator.py`

- Revalidation défensive du schéma Pydantic (utile notamment en cas de
  relecture depuis le cache).
- Détection des traductions manquantes (déjà bloquée en amont par
  Pydantic, mais journalisée explicitement).
- Détection de doublons exacts (`lemma` + `sense_id` + `gourmantchema`).
- Détection de caractères suspects (caractère de remplacement Unicode
  `\ufffd`, séquences `??`, `||`, blocs de majuscules typiques d'un
  artefact OCR).
- Toute entrée invalide est isolée dans `logs/invalid_entries.json` avec
  la raison du rejet, **sans jamais interrompre le pipeline**.

### `dataset_builder.py`

Éclate chaque sens validé en une ligne `definition` + une ligne par
exemple d'usage, puis écrit `dataset.csv` (UTF-8 avec BOM pour une
compatibilité Excel correcte des caractères spéciaux) et `dataset.xlsx`
(en-têtes figées, largeur de colonnes ajustée). La méthode `append`
permet une écriture incrémentale déduplicable sur `id`, utilisée pour les
flushs périodiques pendant le traitement d'un gros PDF.

### `main.py`

Orchestration CLI complète : extraction → segmentation → (reprise
éventuelle) → extraction LLM bloc par bloc → validation → écriture
incrémentale du dataset tous les `--flush-every` blocs → écriture finale
et résumé.

## Reprise après interruption

Pour un dictionnaire de plusieurs milliers de pages, une interruption
(coupure réseau, quota API dépassé, crash) est probable. Deux mécanismes
complémentaires protègent le travail déjà effectué :

1. **Cache LLM** (`cache/`) : même sans `--resume`, relancer la commande
   ne repaie jamais un bloc déjà extrait avec succès — le cache est
   consulté avant tout appel réseau.
2. **Fichier de progression** (`output/<nom>.progress.json`) : liste les
   `block_id` déjà validés et écrits dans le dataset. Avec `--resume`,
   ces blocs sont ignorés dès la phase de planification, ce qui évite
   même le coût de relecture du cache pour un très gros volume de blocs.

En cas de crash en cours de lot, seules les entrées du lot en cours
(taille `--flush-every`) sont à retraiter ; toutes les précédentes sont
déjà persistées dans `dataset.csv` / `dataset.xlsx`.

## Tests

```bash
pytest tests/ -v
```

Les tests couvrent :
- les schémas Pydantic (`test_models.py`) — y compris les cas de rejet ;
- le nettoyage de texte et la segmentation heuristique (`test_pdf_extractor.py`) ;
- la validation qualité, doublons et caractères suspects (`test_validator.py`) ;
- la construction du dataset et la déduplication à l'ajout (`test_dataset_builder.py`) ;
- le cache disque (`test_cache.py`).

Les appels réseau réels vers les fournisseurs LLM ne sont volontairement
pas testés en CI (nécessiteraient des clés API valides) ; `llm_extractor.py`
est conçu pour être testé via un client simulé (voir le pattern utilisé
dans les tests ci-dessus, en substituant `LLMClient`).

## Limites connues et pistes d'amélioration

- La segmentation par regex (`EntrySegmenter`) est heuristique : sur un
  dictionnaire au format très différent de celui visé ici, il peut être
  nécessaire d'ajuster `_ENTRY_START_RE` ou le nombre de lignes du mode
  de secours (`fallback_lines_per_block`).
- Le traitement est actuellement séquentiel (un bloc à la fois) pour
  rester simple et respectueux des limites de rate-limit ; pour accélérer
  le traitement d'un très gros dictionnaire, on peut paralléliser les
  appels LLM par lots de pages avec un `ThreadPoolExecutor`, en gardant
  un `ProgressTracker` thread-safe.
- La détection de doublons est actuellement en mémoire pour la durée
  d'une exécution ; pour une reprise multi-session totalement stricte,
  on peut la faire persister également dans le fichier de progression.
