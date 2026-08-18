# 8. Guide d'Utilisation

## Installation

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r requirements.txt
```

Copiez `.env.example` en `.env` et renseignez au moins une clé API (voir [7. Ressources Nécessaires](07-ressources.md)) :

```bash
copy .env.example .env      # Windows
# cp .env.example .env      # macOS / Linux
```

## Vérifier l'installation (aucune clé API requise)

```bash
python -m pytest tests/ -v
```

## Dry-run : compter les blocs sans appeler le LLM (gratuit)

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf --dry-run
```

Utile pour vérifier que l'extraction et la segmentation fonctionnent, et estimer le nombre de blocs (donc le volume d'appels API) avant de lancer un run réel.

## Lancer une extraction sur une plage de pages

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --provider groq \
    --start-page 538 --end-page 1073 \
    --output output/dataset_pages538-1073.csv \
    --workers 1 \
    --resume
```

- `--provider` : `anthropic`, `groq`, `gemini` ou `openrouter`.
- `--workers 1` est recommandé sur les tiers gratuits (voir [6. Problèmes Rencontrés et Solutions](06-problemes.md)) ; les comptes payants peuvent monter ce chiffre.
- `--resume` permet de relancer la commande à l'identique après une interruption (quota épuisé, coupure réseau…) sans retraiter les blocs déjà réussis.

## Changer de clé API / de fournisseur en cours de route

Le pipeline lit la configuration une seule fois au démarrage : pour changer de clé ou de fournisseur, modifiez `.env` puis **relancez** la même commande avec `--resume`. Les blocs déjà traités (quel que soit la clé qui les a produits) ne seront pas repayés, grâce au cache disque.

## Traiter le dictionnaire complet

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --output output/dataset_complet.csv \
    --workers 5
```

Sur un compte payant avec un quota confortable. Sur tiers gratuits, préférez découper le travail en plages de pages plus petites, réparties entre plusieurs clés/jours (voir [6. Problèmes Rencontrés et Solutions](06-problemes.md)).

## Charger le dataset avec pandas

```python
import pandas as pd

df = pd.read_excel("output/dataset_final.xlsx")
# ou : df = pd.read_csv("output/dataset_final.csv", encoding="utf-8-sig")
# ou : df = pd.read_parquet("output/dataset_final.parquet")

print(df.shape)
print(df[df["type"] == "definition"].head())
```

## Interface web

```bash
python app.py
```

Ouvre une interface Flask locale permettant de lancer un run sur une plage de pages, suivre sa progression et télécharger le dataset produit (CSV / XLSX / Parquet).

## Comparer les moteurs d'extraction PDF (optionnel)

Utile si vous traitez un jour un autre PDF, potentiellement scanné :

```bash
python scripts/benchmark_extraction.py --pdf data/dictionnaire_gulmance.pdf
```

## Nettoyer un dataset existant

Si vous rencontrez les problèmes de contamination français/anglais décrits en [6. Problèmes Rencontrés et Solutions](06-problemes.md) :

```bash
python scripts/clean_dataset_separators.py output/votre_dataset.csv
```

## Dépannage rapide

| Symptôme | Cause probable | Solution |
|---|---|---|
| Erreurs 429 dans les logs | Rate limit API dépassé | Baisser `--workers` à 1, changer de clé/fournisseur, ou attendre la reconstitution du quota |
| `Invalid API Key` | Clé mal copiée (caractères homoglyphes) ou révoquée | Comparer caractère par caractère avec la console du fournisseur |
| Beaucoup d'entrées dans `logs/invalid_entries.json` | Prompt mal adapté au fournisseur choisi (surtout Groq/Gemini) | Relire les cas rejetés, ajuster `SYSTEM_PROMPT` dans `src/llm_extractor.py` si un motif récurrent apparaît |
| JSON tronqué / illisible | `*_MAX_TOKENS` trop bas pour la densité du bloc | Augmenter la variable correspondante dans `.env` |
| Process interrompu, run à reprendre | Normal sur un traitement long | Relancer avec `--resume`, mêmes `--output` et plage de pages |
