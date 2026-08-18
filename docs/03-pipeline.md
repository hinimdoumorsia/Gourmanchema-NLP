# 3. Pipeline d'Extraction

## Vue d'ensemble

```
PDF source → extraction texte → segmentation en blocs → structuration LLM
    → validation qualité → dataset CSV / XLSX / Parquet
```

Le pipeline est orchestré par `src/main.py` et organisé en modules indépendants, chacun responsable d'une étape :

| Module | Rôle |
|---|---|
| `src/pdf_extractor.py` | Lit le PDF, extrait le texte (PyMuPDF), nettoie, découpe en blocs |
| `src/llm_extractor.py` | Envoie chaque bloc au LLM (Anthropic / Groq / Gemini / OpenRouter / Mistral), parse la réponse JSON |
| `src/models.py` | Schéma Pydantic des entrées lexicales (validation de structure) |
| `src/validator.py` | Contrôle qualité (traductions manquantes, doublons, diacritiques suspectes) |
| `src/dataset_builder.py` | Agrège les entrées validées en CSV / XLSX / Parquet |
| `src/cache.py` | Cache disque des réponses LLM (évite de repayer un bloc déjà traité) |
| `src/main.py` | Orchestration CLI de bout en bout, parallélisation, reprise sur interruption |
| `config.py` | Toute la configuration, lue depuis `.env` |
| `scripts/benchmark_extraction.py` | Comparatif des moteurs d'extraction PDF |
| `scripts/clean_dataset_separators.py` | Nettoyage post-traitement du dataset (voir [6. Problèmes Rencontrés](06-problemes.md)) |

## Étape 1 — Extraction du texte (`pdf_extractor.py`)

Le moteur retenu est **PyMuPDF**, choisi après un comparatif mesuré sur 8 pages réelles du dictionnaire :

| Méthode | Temps (8 pages) | Diacritiques préservés | Ordre de lecture (2 colonnes) |
|---|---|---|---|
| **PyMuPDF** (retenu) | 0,07 s | 866/866 (100 %) | ✅ correct |
| pdftotext (poppler) | 0,19 s | 866/866 (100 %) | ✅ correct |
| pdfplumber | 3,14 s | 866/866 (100 %) | ❌ mélange les colonnes |
| Tesseract OCR | 38,30 s | 239/866 (28 %) | ✅ correct |

Le PDF étant entièrement "born-digital" (voir [2. Sources des Données Brutes](02-donnees-brutes.md)), l'OCR n'est jamais déclenché en pratique : il reste disponible comme filet de sécurité (`OCR_ENABLED`), mais dégraderait fortement la qualité (perte de 72 % des diacritiques toniques) s'il devait s'activer.

## Étape 2 — Segmentation en blocs

**Bug corrigé en cours de projet :** la première approche (`EntrySegmenter`, une regex cherchant des abréviations grammaticales génériques comme `n.`, `v.`, `adj.`) ne matchait presque jamais, car ce dictionnaire utilise son propre vocabulaire (`yèli.`, `mámáado.`, `genre:`…). Le pipeline retombait alors sur un découpage arbitraire par paquets de 8 lignes, qui coupait des entrées lexicales en deux.

**Solution retenue : `PageBlockBuilder`.** Le texte est regroupé **par page** (une ou plusieurs pages consécutives, jusqu'à une taille cible d'environ 3500 caractères, 6000 maximum), avec un court chevauchement contextuel entre blocs consécutifs (300 caractères). La détection fine des frontières d'entrées est déléguée au LLM à l'étape suivante, plutôt qu'à une regex fragile.

Effet mesuré sur les 200 premières pages du PDF :

| Segmentation | Blocs générés (200 pages) | Nature |
|---|---|---|
| v1 (regex) | 1176 | majoritairement des fragments d'entrées coupées |
| v2 (pages) | 100 | entrées complètes |

Extrapolé sur les 1609 pages : **~805 blocs contre ~9450**, soit environ **11,7× moins d'appels LLM**, en plus de la correction de qualité.

**Attribution précise de la page source.** Un bloc regroupant plusieurs pages, `PageBlockBuilder` insère un marqueur explicite (`【PAGE_SOURCE=n】`) avant le texte de chaque page à l'intérieur du bloc ; le LLM attribue à chaque entrée le numéro du marqueur le plus proche plutôt que systématiquement la première page du bloc. En complément, `PDFExtractor` détecte automatiquement le **numéro de page réellement imprimé** dans le contenu de chaque page du dictionnaire (juste après la date d'export), plus fiable que la position physique dans le fichier PDF : cette détection fonctionne même sur un extrait découpé du PDF d'origine, sans réglage manuel (`AUTO_DETECT_PRINTED_PAGE=true` par défaut ; `--page-offset` reste un filet de secours si la détection échoue).

## Étape 3 — Structuration par LLM (`llm_extractor.py`)

Chaque bloc de texte brut est envoyé à un LLM avec un prompt système strict qui :

- interdit toute invention de traduction (le modèle doit s'en tenir au texte source) ;
- explique la structure attendue en sortie (JSON avec liste d'entrées lexicales, chacune ayant sens, traductions FR/EN, notes grammaticales, synonymes, exemples) ;
- explique comment traiter le chevauchement contextuel entre blocs sans le re-structurer inutilement.

**Multi-fournisseur.** Le module encapsule cinq fournisseurs LLM derrière une interface commune (`LLMClient`) :

- **Anthropic (Claude)** — qualité la plus fiable, payant.
- **Groq (Llama 3.3 70B)** — tier gratuit, mais quota journalier restrictif (voir [6. Problèmes Rencontrés](06-problemes.md)). Le client calcule dynamiquement `max_tokens` en fonction de la taille réelle du prompt envoyé, pour éviter les rejets 413 (le tier gratuit Groq compte prompt + tokens de réponse réservés dans la même limite par minute).
- **Gemini** — tier gratuit, quota par modèle et par jour.
- **OpenRouter** — passerelle vers de nombreux modèles (dont certains gratuits, suffixés `:free`), ajoutée en cours de projet pour diversifier les sources de quota.
- **Mistral** — fournisseur supplémentaire, ajouté pour les mêmes raisons de diversification.

Le fournisseur est sélectionnable via `--provider` en ligne de commande, ou par défaut dans `.env` (`DEFAULT_LLM_PROVIDER`).

**Parsing JSON tolérant.** Le module extrait le premier bloc JSON valide dans la réponse, même si le modèle a ajouté du texte parasite autour (balises markdown, etc.), et retente automatiquement en cas de JSON illisible ou d'erreur réseau/quota (backoff exponentiel, `MAX_RETRIES`).

## Étape 4 — Validation (`validator.py`, `models.py`)

- Schéma **Pydantic** (`SenseEntry`) pour chaque sens d'un mot : lemme, `sense_id`, catégorie grammaticale, traductions FR/EN, notes grammaticales, synonymes, exemples.
- **Validation sens par sens** : si un bloc renvoie 5 sens dont 1 mal formé, les 4 valides sont conservés (le sens invalide est journalisé, pas tout le bloc rejeté).
- **Règle de rejet minimale** : un sens est rejeté s'il n'a **ni traduction française ni traduction anglaise** (le strict minimum pour être exploitable).
- **Déduplication** sur la clé `(lemme, gourmantchema)` (et non `(lemme, sense_id, gourmantchema)`), car le chevauchement contextuel entre blocs peut faire ressortir deux fois la même entrée avec un `sense_id` différent d'un appel à l'autre.
- **Détection non bloquante de perte de diacritiques** Gourmantchéma (signal informatif dans les logs).

## Étape 5 — Construction du dataset (`dataset_builder.py`)

Chaque `SenseEntry` validée est éclatée en :

- **1 ligne "definition"** (le sens lui-même) ;
- **N lignes "example"** (une par exemple d'usage rattaché à ce sens).

Écriture **incrémentale** (par lots de N blocs, `--flush-every`) en CSV (UTF-8 avec BOM), XLSX (mise en forme, en-têtes figées) et Parquet, avec déduplication finale sur l'identifiant unique de chaque ligne (hash déterministe basé sur lemme + sens + type + contenu).

## Étape 6 — Orchestration (`main.py`)

- CLI complet : `--input`, `--output`, `--provider`, `--start-page` / `--end-page`, `--workers`, `--resume`, `--dry-run`, `--segmentation`.
- **Parallélisation** via `ThreadPoolExecutor` (`--workers`), chaque thread ayant son propre client LLM et son propre accès au cache disque (pas de collision d'écriture).
- **Cache disque** (`src/cache.py`) : clé = hash(fournisseur + modèle + version de prompt + texte du bloc). Un bloc déjà traité avec succès n'est jamais repayé, même après interruption.
- **Reprise après interruption** (`--resume`) : un fichier `<output>.progress.json` retient les blocs déjà traités avec succès ; une relance avec `--resume` ignore ces blocs — essentiel pour un travail réparti sur plusieurs jours et plusieurs clés API (voir [6. Problèmes Rencontrés](06-problemes.md)).

## Interface web (`app.py`)

Une interface Flask minimale (`templates/index.html`) permet de lancer un run du pipeline sur une plage de pages, suivre sa progression, et télécharger le dataset produit (CSV / XLSX / Parquet) — utile pour des tests ponctuels sans passer par la ligne de commande. Voir [8. Guide d'Utilisation](08-utilisation.md).
