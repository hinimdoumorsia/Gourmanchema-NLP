# GulMuLLM v2 — Pipeline d'extraction lexicale Gourmantchéma

Pipeline qui transforme le dictionnaire papier Gourmantchéma ⇄ Français ⇄
Anglais (PDF) en un jeu de données structuré (CSV/XLSX), exploitable pour
l'entraînement ou l'évaluation de modèles de langue.

```
PDF source → extraction texte → segmentation en blocs → structuration LLM
    → validation qualité → dataset CSV / XLSX
```

Ce document réunit : le fonctionnement du pipeline, **tous les
changements apportés par rapport à la version d'origine** (avec les
mesures qui les justifient), et un **guide de test étape par étape**.

---

## Sommaire

1. [Architecture du pipeline](#1-architecture-du-pipeline)
2. [Changements apportés (v1 → v2)](#2-changements-apportés-v1--v2)
3. [Installation](#3-installation)
4. [Configuration (.env)](#4-configuration-env)
5. [Guide de test étape par étape](#5-guide-de-test-étape-par-étape)
6. [Lancer le traitement complet](#6-lancer-le-traitement-complet)
7. [Dépannage](#7-dépannage)
8. [Limites connues](#8-limites-connues)

---

## 1. Architecture du pipeline

| Module | Rôle |
|---|---|
| `src/pdf_extractor.py` | Lit le PDF, extrait le texte (PyMuPDF, +secours pdftotext/OCR), nettoie, découpe en blocs |
| `src/llm_extractor.py` | Envoie chaque bloc au LLM (Claude / Groq / Gemini), parse la réponse JSON |
| `src/models.py` | Schéma Pydantic des entrées lexicales (validation de structure) |
| `src/validator.py` | Contrôle qualité (traductions manquantes, doublons, caractères suspects) |
| `src/dataset_builder.py` | Agrège les entrées validées en CSV/XLSX |
| `src/cache.py` | Cache disque des réponses LLM (évite de repayer un bloc déjà traité) |
| `src/main.py` | Orchestration CLI de bout en bout, parallélisation |
| `scripts/benchmark_extraction.py` | Comparatif des moteurs d'extraction PDF (réutilisable) |
| `config.py` | Toute la configuration, lue depuis `.env` |

---

## 2. Changements apportés (v1 → v2)

### 2.1 Bug critique corrigé : la segmentation en entrées

**Constat empirique**, reproduit sur le PDF réel du dictionnaire :
l'ancienne heuristique (`_ENTRY_START_RE`, dans `EntrySegmenter`)
cherchait des abréviations grammaticales génériques (`n.`, `v.`, `adj.`,
`interj.`...) juste après le mot-vedette. Or ce dictionnaire utilise son
propre vocabulaire grammatical (`yèli.`, `yènàali.`, `genre:`,
`Adjectif.`, `interjection.`, `synonyme:`, `Emprunt:`, `Pluriel:`,
`Catégorie :`...). La regex ne matchait donc presque jamais, et le
pipeline retombait systématiquement sur un mode de secours découpant le
texte en paquets fixes de 8 lignes — **coupant des entrées lexicales en
deux et en mélangeant d'autres**, indépendamment de la qualité du prompt
LLM utilisé ensuite.

**Correction :** nouvelle stratégie de segmentation par défaut,
`PageBlockBuilder` (`src/pdf_extractor.py`). Le texte est regroupé par
page (ou plusieurs pages jusqu'à une taille cible d'environ 3500
caractères), avec un court chevauchement contextuel entre blocs
consécutifs. La détection fine des frontières d'entrées est déléguée au
LLM — qui excelle à cette tâche — plutôt qu'à une regex fragile et
spécifique à un seul ouvrage.

**Effet mesuré** sur les 200 premières pages du PDF :

| Segmentation | Blocs générés (200 pages) | Nature |
|---|---|---|
| v1 (regex) | 1176 | majoritairement des fragments d'entrées coupées |
| v2 (pages) | 100 | entrées complètes |

Extrapolé sur les 1609 pages : **~805 blocs contre ~9450**, soit environ
**11,7× moins d'appels LLM** — en plus de la correction qualité.

L'ancienne segmentation regex reste disponible via `--segmentation regex`
pour des dictionnaires au format grammatical homogène et connu.

### 2.2 Choix du moteur d'extraction PDF, validé par benchmark

Script : `scripts/benchmark_extraction.py`, exécuté sur 8 pages réelles
du dictionnaire (réparties du début à la fin).

| Méthode | Temps (8 pages) | Diacritiques préservés | Ordre de lecture (2 colonnes) |
|---|---|---|---|
| **PyMuPDF** (retenu) | 0,07 s | 866/866 (100 %) | ✅ correct |
| pdftotext (poppler) | 0,19 s | 866/866 (100 %) | ✅ correct |
| pdfplumber | 3,14 s | 866/866 (100 %) | ❌ mélange les colonnes |
| Tesseract OCR | 38,30 s | 239/866 (28 %) | ✅ correct |
| docling | échec dans l'environnement de test (dépendance torch/transformers lourde, télécharge des modèles HuggingFace au premier lancement) | — | — |

**Découverte clé :** le PDF source n'est pas scanné. Vérifié sur les
1609 pages (échantillonnage systématique) : 0 page pauvre en texte
natif. C'est un PDF **entièrement "born-digital"**.

**Décision :** PyMuPDF reste le moteur principal (déjà le cas en v1,
confirmé optimal par la mesure). `pdftotext` est ajouté comme second
avis léger avant de basculer en OCR (`SECONDARY_ENGINE_ENABLED=true`).
Tesseract est conservé mais relégué en tout dernier recours : sur ce PDF
il ne devrait jamais se déclencher, et c'est voulu — il fait perdre 72 %
des diacritiques toniques du Gourmantchéma, critiques pour le sens.

### 2.3 Parallélisation du traitement

`src/main.py` traitait les blocs strictement en série. Ajout d'un
`ThreadPoolExecutor` (`--workers`, défaut `MAX_WORKERS=6` dans `.env`).
Le cache disque (clé = hash du bloc, écriture atomique) est nativement
compatible avec l'exécution concurrente ; seuls le tracker de
progression et l'écriture du dataset sont protégés par verrou
(`threading.Lock`).

### 2.4 Prompt LLM adapté à la nouvelle granularité

`src/llm_extractor.py` : le prompt système explique désormais qu'un bloc
contient généralement **plusieurs** entrées (et non un fragment d'une
seule), et comment traiter la section de contexte de chevauchement
(`[[CONTEXTE_PAGE_PRECEDENTE]]...[[/CONTEXTE_PAGE_PRECEDENTE]]`) sans la
re-structurer inutilement. `max_tokens` porté de 4000 à 8000 (Anthropic,
Groq, Gemini) car un bloc produit désormais bien plus d'entrées JSON par
appel.

### 2.5 Déduplication assouplie

`src/validator.py` : la clé de déduplication passe de
`(lemme, sense_id, gourmantchema)` à `(lemme, gourmantchema)`. Raison :
avec le chevauchement contextuel entre blocs (§2.1), une même entrée
peut être vue deux fois par le LLM, avec un `sense_id` différent d'un
appel à l'autre — l'ancienne clé aurait laissé passer ces doublons.
Ajout d'une détection non bloquante de perte de diacritiques
Gourmantchéma (signal informatif dans les logs, n'invalide pas
l'entrée).

### 2.6 Nettoyage

- **`decoupagePDF/` retiré** : dossier de 52 Mo (800 PDF de 2 pages)
  issu d'une expérience de découpage jamais branchée au pipeline réel —
  code mort, redondant avec la nouvelle segmentation par pages.
- **`.env.example` ajouté** : référencé par l'ancien README mais absent
  de l'archive d'origine.
- **`tests/test_models.py::test_sense_entry_invalid_type` corrigé** : ce
  test préexistant attendait une `ValidationError`, alors que le
  validateur `coerce_type` (`src/models.py`) est explicitement conçu
  (voir sa docstring) pour *récupérer* un type non standard renvoyé par
  le LLM plutôt que de rejeter toute l'entrée. Le test contredisait le
  comportement documenté du code — corrigé pour vérifier la récupération
  plutôt que le rejet. Bug préexistant, indépendant des changements
  ci-dessus.

### 2.7 Ce qui n'a PAS changé

`src/models.py` (schéma Pydantic), `src/cache.py` (déjà thread-safe par
construction) et `src/dataset_builder.py` (logique d'agrégation déjà
correcte) sont inchangés — déjà solides dans la version d'origine.

---

## 3. Installation

### Windows / VS Code

```powershell
# Dans le dossier du projet, terminal VS Code (Ctrl+`)
py -3.11 --version          # vérifie Python 3.11 disponible

py -3.11 -m venv venv
venv\Scripts\activate       # l'invite doit afficher (venv)
```

Sélectionne l'interpréteur dans VS Code : `Ctrl+Shift+P` →
**"Python: Select Interpreter"** → `.\venv\Scripts\python.exe`.

```powershell
pip install -r requirements.txt
```

`pdftotext` (poppler, optionnel — filet de sécurité secondaire
uniquement) :
- Binaires Windows : https://github.com/oschwartz10612/poppler-windows/releases
- Ajoute `Library\bin` au PATH système, puis rouvre le terminal.
- Vérifie : `pdftotext -v`

### macOS / Linux

```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
sudo apt install poppler-utils      # Ubuntu/Debian
# ou : brew install poppler         # macOS
```

---

## 4. Configuration (.env)

```powershell
copy .env.example .env      # Windows
# cp .env.example .env      # macOS/Linux
```

Édite `.env`, en choisissant **un** fournisseur LLM :

**Option A — Claude (Anthropic), payant, qualité la plus fiable pour ce type de tâche :**
```env
DEFAULT_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-api03-...
```
Clé sur https://console.anthropic.com/ → API Keys → Create Key.

**Option B — Groq, tier gratuit disponible :**
```env
DEFAULT_LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```
Clé sur https://console.groq.com/ → API Keys → Create API Key. À vérifier
sur un échantillon avant le run complet : Llama 3.3 est généralement
moins précis que Claude sur une tâche de structuration stricte avec
diacritiques.

**Option C — Gemini, tier gratuit disponible :**
```env
DEFAULT_LLM_PROVIDER=gemini
GEMINI_API_KEY=...
```

⚠️ Ne commite jamais `.env` (vérifie qu'il est bien dans `.gitignore`).

---

## 5. Guide de test étape par étape

Chaque étape doit passer avant de lancer la suivante.

### Étape 1 — Tests unitaires (aucune clé API requise)

```bash
python -m pytest tests/ -v
```
✅ Attendu : `26 passed`. Couvre le nettoyage de texte, la segmentation
(`EntrySegmenter` et `PageBlockBuilder`), la validation, le cache, la
construction du dataset et les modèles Pydantic.

### Étape 2 — Dry-run sur tout le PDF (aucune clé API requise, aucun coût)

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf --dry-run
```
✅ Vérifie que l'extraction/segmentation tourne sans erreur sur
l'intégralité du livre et affiche le nombre total de blocs (~800-900
attendus sur ce dictionnaire). Un nombre très différent (>3000 ou <200)
indique un problème à examiner avant de continuer.

### Étape 3 — Test réel sur un petit échantillon (clé API requise)

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --start-page 1 --end-page 20 \
    --output output/test_20pages.csv \
    --workers 3
```

Puis vérifie :
- `output/test_20pages.csv` — entrées complètes, diacritiques corrects,
  traductions cohérentes avec le texte source (comparer manuellement
  quelques lignes avec les pages 1-20 du PDF).
- `logs/invalid_entries.json` — entrées rejetées par le validateur
  (vide ou presque vide = bon signe).
- `logs/pipeline.log` — pas d'erreurs API (clé invalide, rate limit...).

### Étape 4 — Test du script de benchmark (optionnel, aucune clé API requise)

Utile si tu traites un jour un autre PDF (potentiellement scanné) :
```bash
python scripts/benchmark_extraction.py --pdf data/dictionnaire_gulmance.pdf
```

### Étape 5 — Test de la reprise (`--resume`)

Simule une interruption pour vérifier que la reprise fonctionne avant de
compter dessus sur le run complet :
```bash
# lance, puis interromps volontairement avec Ctrl+C après quelques blocs
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --start-page 1 --end-page 40 --output output/test_resume.csv --workers 3
# (Ctrl+C ici)

# relance avec --resume : doit reprendre sans retraiter les blocs déjà faits
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --start-page 1 --end-page 40 --output output/test_resume.csv --workers 3 --resume
```
✅ Le log doit afficher `Reprise activée : N/M blocs déjà traités`.

Si les 5 étapes passent, tu peux lancer le traitement complet.

---

## 6. Lancer le traitement complet

```bash
python -m src.main --input data/dictionnaire_gulmance.pdf \
    --output output/dataset_complet.csv \
    --workers 5
```

Pour un run long, en tâche de fond (macOS/Linux) :
```bash
nohup python -m src.main --input data/dictionnaire_gulmance.pdf \
    --output output/dataset_complet.csv --workers 5 \
    > logs/run_complet.out 2>&1 &
```

Suivi en direct :
```bash
tail -f logs/pipeline.log
```

En cas d'interruption, relance avec `--resume` (voir §5, étape 5) — il
ne repaiera pas les blocs déjà traités.

Ordres de grandeur (à affiner avec ton propre test de l'étape 3, §5) sur
~805 blocs, avec Claude Sonnet ($3/$15 par million de tokens) : coût
estimé grossièrement entre 15 et 30 USD, temps estimé entre 30 min et
1h30 avec 5-6 workers.

---

## 7. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Erreurs 429 dans les logs | Rate limit API dépassé | Baisser `--workers` (ex: 3) et/ou augmenter `REQUEST_DELAY_SECONDS` dans `.env` |
| `pdftotext` introuvable | poppler non installé/pas dans le PATH | Voir §3, ou laisser tel quel : PyMuPDF suffit seul pour ce PDF |
| Beaucoup d'entrées dans `invalid_entries.json` | Prompt mal adapté au fournisseur LLM choisi (surtout avec Groq/Gemini) | Relire quelques cas rejetés, ajuster `SYSTEM_PROMPT` dans `src/llm_extractor.py` si un motif d'échec récurrent apparaît |
| Nombre de blocs très différent de ~800-900 en dry-run | PDF de mise en page différente de l'original | Relancer `scripts/benchmark_extraction.py` sur ce PDF pour revalider le choix de moteur |
| Process interrompu, run à reprendre | Normal sur un traitement long | `--resume` avec les mêmes `--output` et plage de pages |

---

## 8. Limites connues (et corrections apportées)

**Correction (v2.1) — `source_page` désormais exact, même sur un bloc
multi-pages.** Signalé après usage réel : quand un bloc regroupait
plusieurs pages, toutes ses entrées héritaient par défaut de la
*première* page du bloc, même celles qui provenaient en réalité de la
page suivante — problématique pour qui utilise `source_page` afin de
vérifier la conformité d'une entrée extraite face au PDF original.

**Correction :** `PageBlockBuilder` insère désormais un marqueur explicite
(`【PAGE_SOURCE=n】`) avant le texte de chaque page à l'intérieur d'un bloc.
Le LLM est invité à attribuer à chaque entrée le numéro de page du
marqueur le plus proche, plutôt que de recevoir par défaut la première
page du bloc. Un garde-fou (`llm_extractor.py::_to_senses`) vérifie que la
valeur renvoyée reste dans la plage réelle du bloc ; toute valeur hors
plage (hallucination du modèle) est journalisée et remplacée par la
première page du bloc plutôt que d'être conservée telle quelle. 4 tests
dédiés couvrent ce comportement (`tests/test_llm_extractor.py`,
`tests/test_pdf_extractor.py`).

Résiduel : si le LLM se trompe de marqueur (rare mais possible), le
garde-fou ne peut détecter l'erreur que si la valeur sort de la plage du
bloc — une erreur "page voisine dans la même plage" resterait possible en
théorie. En pratique, réduire `SEGMENT_TARGET_CHARS`/`SEGMENT_MAX_CHARS`
dans `.env` pour limiter le nombre de pages par bloc diminue encore ce
risque résiduel (au prix de plus d'appels LLM).

**Correction (v2.2) — `source_page` correct même sur un extrait autonome
découpé du PDF complet, sans réglage manuel.** Signalé après usage réel :
en testant le pipeline sur un PDF de quelques pages découpé à part (ex.
`bloc_2.pdf`, un extrait des pages 3-4 du dictionnaire complet),
`source_page` valait 1-2 (numérotation propre à ce fichier isolé) au lieu
de 3-4 (numérotation réelle dans le livre) — attendu techniquement
(PyMuPDF numérote toujours à partir de 1 pour un fichier ouvert seul),
mais gênant pour qui utilise `source_page` afin de vérifier une entrée
extraite face au PDF d'origine.

Une première correction a introduit `--page-offset` (décalage manuel,
uniforme pour tout le fichier). **Une meilleure solution a ensuite été
trouvée** : le dictionnaire Gourmantchéma imprime son propre numéro de
page réel directement dans le contenu de chaque page (juste après une
date d'export, ex. `16/03/2021\n1234\n`) — vérifié sur l'intégralité des
1609 pages, ce numéro correspond exactement à la position réelle dans
l'ouvrage. `PDFExtractor` le détecte désormais automatiquement
(`auto_detect_printed_page=True` par défaut) et l'utilise en priorité :
**aucun réglage manuel n'est nécessaire**, quel que soit l'endroit du
livre où l'extrait a été découpé, tant que le numéro imprimé est présent
dans le texte. `--page-offset` reste disponible comme filet de secours
pour les pages où cette détection échoue (ex: un futur dictionnaire sans
cette convention d'export), ou désactivable entièrement via
`--disable-page-autodetect` en cas de faux positif sur un autre PDF.
4 tests dédiés couvrent ce comportement, dont un scénario reproduisant
exactement le découpage arbitraire signalé.
