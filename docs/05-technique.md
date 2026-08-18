# 5. Documentation Technique

## Arborescence du projet

```
GulMuLLM/
├── app.py                     # Interface web Flask (lancer un run, suivre la progression)
├── config.py                  # Configuration centralisée, lue depuis .env
├── data/
│   └── dictionnaire_gulmance.pdf
├── src/
│   ├── pdf_extractor.py       # Extraction texte (PyMuPDF) + segmentation en blocs
│   ├── llm_extractor.py       # Appels LLM multi-fournisseurs + parsing JSON
│   ├── models.py              # Schéma Pydantic (SenseEntry, ExampleEntry, DatasetRow)
│   ├── validator.py           # Contrôle qualité, déduplication
│   ├── dataset_builder.py     # Assemblage CSV / XLSX / Parquet
│   ├── cache.py                # Cache disque des réponses LLM
│   └── main.py                 # Orchestration CLI
├── scripts/
│   ├── benchmark_extraction.py         # Comparatif des moteurs d'extraction PDF
│   └── clean_dataset_separators.py     # Nettoyage post-traitement du dataset
├── templates/index.html        # Frontend de l'interface web
├── tests/                       # Suite de tests pytest
├── output/                      # Datasets générés (CSV / XLSX / Parquet, par run)
├── logs/                        # pipeline.log, invalid_entries.json
├── cache/                       # Cache disque des réponses LLM
└── requirements.txt
```

## Dépendances principales

| Bibliothèque | Rôle |
|---|---|
| `PyMuPDF` | Extraction du texte natif du PDF |
| `anthropic`, `openai`, `google-generativeai` | Clients des fournisseurs LLM (le client `openai` sert aussi pour Groq et OpenRouter, tous deux compatibles API OpenAI) |
| `pydantic` | Validation stricte du schéma des entrées lexicales |
| `pandas`, `openpyxl`, `pyarrow` | Construction et export du dataset (CSV / XLSX / Parquet) |
| `python-dotenv` | Chargement de la configuration depuis `.env` |
| `flask` | Interface web minimale |
| `pytest`, `pytest-mock` | Suite de tests |
| `pdfplumber`, `pytesseract`, `Pillow` | Utilisés uniquement par le script de comparatif de moteurs d'extraction |

## Configuration (`.env`)

Toute la configuration passe par un fichier `.env` (voir `.env.example` pour le modèle), lu une seule fois par `config.py`. Principales variables :

**Fournisseur LLM**

```env
DEFAULT_LLM_PROVIDER=anthropic   # anthropic | groq | gemini | openrouter | mistral

ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-4-6
ANTHROPIC_MAX_TOKENS=8000

GROQ_API_KEY=
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_MAX_TOKENS=8000

GEMINI_API_KEY=
GEMINI_MODEL=gemini-1.5-pro
GEMINI_MAX_TOKENS=8000

OPENROUTER_API_KEY=
OPENROUTER_MODEL=google/gemini-2.5-pro   # remplacer par un modèle ":free" pour rester en tier gratuit
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1

MISTRAL_API_KEY=
MISTRAL_MODEL=mistral-large-latest
MISTRAL_BASE_URL=https://api.mistral.ai/v1
```

**Segmentation**

```env
SEGMENTATION_STRATEGY=pages   # pages (recommandé) | regex (v1, dictionnaires homogènes uniquement)
SEGMENT_TARGET_CHARS=3500
SEGMENT_MAX_CHARS=6000
SEGMENT_OVERLAP_CHARS=300

# Numéro de page réellement imprimé dans le contenu de chaque page,
# détecté automatiquement (plus fiable que la position physique dans le
# PDF) -- voir 3. Pipeline d'Extraction et 6. Problèmes Rencontrés.
AUTO_DETECT_PRINTED_PAGE=true
```

**Pipeline / robustesse**

```env
MAX_RETRIES=4
RETRY_BACKOFF_SECONDS=2.0
REQUEST_DELAY_SECONDS=0.3
CACHE_ENABLED=true
MAX_WORKERS=6          # appels LLM en parallèle — à réduire fortement sur tier gratuit (voir §6)
```

**OCR (filet de sécurité, non utilisé sur ce PDF)**

```env
OCR_ENABLED=true
OCR_LANG=fra+eng
OCR_DPI=300
SECONDARY_ENGINE_ENABLED=true   # pdftotext comme second avis avant l'OCR
```

## Interface en ligne de commande

Voir le détail des commandes dans [8. Guide d'Utilisation](08-utilisation.md). Résumé des options de `python -m src.main` :

| Option | Rôle |
|---|---|
| `--input` | Chemin du PDF source |
| `--output` | Chemin du CSV de sortie (XLSX et Parquet dérivés automatiquement) |
| `--provider` | `anthropic` / `groq` / `gemini` / `openrouter` / `mistral` |
| `--start-page`, `--end-page` | Plage de pages à traiter (1-indexé) |
| `--workers` | Nombre d'appels LLM en parallèle |
| `--resume` | Reprend un run interrompu sans retraiter les blocs déjà réussis |
| `--dry-run` | Extraction + segmentation uniquement, sans appel LLM (gratuit) |
| `--segmentation` | `pages` (par défaut) ou `regex` |
| `--flush-every` | Nombre de blocs entre deux écritures incrémentales du dataset |
| `--page-offset` | Filet de secours : décalage manuel si la détection automatique du numéro de page imprimé échoue |
| `--disable-page-autodetect` | Désactive la détection automatique du numéro de page imprimé (repli sur la position physique + `--page-offset`) |

## Tests

```bash
python -m pytest tests/ -v
```

La suite couvre : le nettoyage de texte, la segmentation (`EntrySegmenter` et `PageBlockBuilder`), la validation, le cache, la construction du dataset et les modèles Pydantic.
