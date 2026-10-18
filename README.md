# GulMuLLM Dictionary Extractor V2 — Extraction et préparation de données lexicales Gourmanchema pour les LLM

## Présentation du projet

Le **Gourmanchema**, également appelé *Gourmanchéma* ou *Gulmancema*, est une langue de la famille des langues gur, parlée par plusieurs millions de personnes dans différentes régions d'Afrique de l'Ouest, notamment au Burkina Faso, au Niger, au Bénin et au Togo. Malgré son importance linguistique et culturelle, cette langue reste peu représentée dans les corpus numériques et les ressources disponibles pour le traitement automatique des langues (*Natural Language Processing — NLP*) et l'entraînement des grands modèles de langage (*Large Language Models — LLM*).

Le manque de données linguistiques numériques structurées constitue un obstacle au développement de modèles capables de comprendre, de traiter et de générer du contenu en Gourmanchema. La constitution de ressources lexicales exploitables représente donc une étape essentielle pour favoriser son intégration dans les technologies d'intelligence artificielle.

**GulMuLLM Dictionary Extractor V2** est un projet visant à répondre à ce besoin en développant un pipeline automatisé d'extraction et de préparation de données lexicales à partir de dictionnaires Gourmanchema au format PDF. L'objectif est de transformer ces documents en fichiers structurés, notamment au format Excel (XLSX) et CSV, afin de rendre leur contenu plus facilement exploitable par des outils informatiques et des modèles de langage.

Le pipeline est conçu pour extraire le texte des dictionnaires, nettoyer et segmenter les entrées lexicales, puis préparer progressivement les données en vue de leur structuration et de leur validation. À terme, ces ressources pourront contribuer à la constitution de corpus linguistiques et de jeux de données destinés à l'entraînement, à l'évaluation et au *fine-tuning* de grands modèles de langage adaptés au Gourmanchema.

Ce projet s'inscrit ainsi dans une démarche de valorisation des langues africaines à faibles ressources, en facilitant la transformation de documents linguistiques existants en données numériques structurées, réutilisables pour la recherche linguistique et le développement de technologies NLP.

## Objectif du projet

L'objectif principal de ce dépôt est de transformer des dictionnaires Gourmanchema au format PDF en **données lexicales structurées, nettoyées et réutilisables**, destinées à la recherche linguistique et au développement de systèmes de traitement automatique des langues.

Les dictionnaires constituent des sources précieuses d'informations linguistiques, mais leur format documentaire ne permet pas toujours une exploitation directe dans les applications informatiques. Il est donc nécessaire d'extraire leur contenu, de le nettoyer, de le segmenter et de l'organiser dans des formats adaptés au traitement automatique.

Ce projet vise ainsi à construire progressivement un pipeline automatisé permettant de passer de documents PDF à des données lexicales exploitables par des outils de recherche, des applications NLP et des grands modèles de langage (*Large Language Models — LLM*).

Les données préparées pourront notamment contribuer à :

- La constitution de lexiques numériques Gourmanchema.
- La création de corpus linguistiques structurés.
- L'analyse et l'exploitation automatique des entrées lexicales.
- La préparation de jeux de données destinés à l'entraînement et à l'évaluation de modèles de langage.
- L'adaptation de modèles existants aux langues à faibles ressources, notamment par le *fine-tuning*, lorsque la quantité et la qualité des données le permettent.
- Le développement futur d'outils linguistiques pour la documentation, la recherche lexicale et les applications multilingues.

## Fonctionnalités et approche technique

Le pipeline est conçu pour traiter progressivement les différentes étapes de préparation des données :

- **Extraction PDF :** lecture des documents page par page avec PyMuPDF et possibilité de recourir à un moteur OCR pour les pages contenant des images de texte.
- **Nettoyage du texte :** normalisation des espaces et traitement des anomalies documentaires, tout en préservant les caractères linguistiques importants, notamment les diacritiques.
- **Segmentation lexicale :** identification des entrées candidates, gestion des continuations et des renvois, et prise en compte de la structure des dictionnaires.
- **Préparation des données pour les LLM :** objectif des phases ultérieures, consistant à transformer les entrées candidates en enregistrements structurés à l'aide de modèles de langage.
- **Structuration et exportation :** objectif à terme, avec validation des données et production de formats réutilisables tels que JSON, CSV et XLSX.

L'approche privilégie une préparation des données aussi fidèle que possible au contenu des sources, car la conservation des formes lexicales et des caractères spécifiques est essentielle pour les langues disposant de ressources numériques limitées.

## 🎥 Démonstration

**GulMuLLM Dictionary Extractor V2** propose un pipeline automatisé permettant d'extraire et de préparer les entrées lexicales de dictionnaires Gourmanchema au format PDF.

La démonstration ci-dessous présente le fonctionnement de l'outil, depuis le traitement du document jusqu'aux premières étapes d'extraction, de nettoyage et de segmentation du texte.

Cette version se concentre sur la première phase du pipeline. L'intégration des grands modèles de langage pour la structuration des entrées, la validation des données et la génération de fichiers exploitables sera développée progressivement.

<!-- Remplacer le chemin ci-dessous par celui du GIF de démonstration présent dans le dépôt. -->
![Démonstration de GulMuLLM Dictionary Extractor V2](image/demo.gif)

<p align="center">
  <img src="image/mon-demo.gif" alt="Démonstration de GulMuLLM Dictionary Extractor V2" width="900">
</p>

## État actuel : Phase 1 terminée

Ce que contient cette version :

- `backend/services/pdf_extractor.py` — analyse un PDF page par page avec
  PyMuPDF, détecte les pages sans texte natif exploitable et bascule
  automatiquement sur OCR (Tesseract, branchable) si un moteur est fourni.
- `backend/services/cleaner.py` — normalise les espaces, retire les numéros
  de page isolés, **ne supprime jamais** de caractère linguistique
  (diacritiques, `4`, etc.) ; se contente de signaler les anomalies
  suspectes pour revue en aval.
- `backend/services/segmenter.py` — découpe le texte nettoyé en entrées
  candidates, en gérant les cas difficiles du corpus : plusieurs sens pour
  un même lemme sur des lignes consécutives, renvois/continuations sans
  nouveau lemme, en-têtes de section alphabétique à ignorer.
- `tests/test_segmenter.py` — 8 tests, tous verts, basés sur un extrait réel
  du dictionnaire (`tests/fixtures/sample_extract.txt`).

**⚠️ Aucun PDF réel n'a encore été testé** : l'extrait fourni était du texte
collé dans le message, pas un fichier PDF. Pour valider `pdf_extractor.py`
en conditions réelles (détection natif/scanné, OCR), il faut uploader un
vrai fichier `.pdf` du corpus (ex: `partie_004.pdf`).

## Lancer les tests

```bash
pip install -r requirements.txt --break-system-packages
python3 -m pytest tests/ -v
```

## Tester le segmenteur sur un texte

```bash
python3 backend/services/segmenter.py tests/fixtures/sample_extract.txt
```

## Prochaines phases (non commencées)

- Phase 2 : chunking des entrées segmentées en batches configurables pour le LLM
- Phase 3 : extraction structurée via LLM (schéma JSON `{gourmanchema, francais, ...}`)
- Phase 4 : `GroqProvider` (fournisseur par défaut)
- Phase 5 : `MistralProvider`, `AnthropicProvider`, `OpenAIProvider` via l'interface `LLMProvider` commune
- Phase 6 : validation + déduplication
- Phase 7 : export CSV / XLSX
- Phase 8 : API FastAPI (`/upload`, `/extract`, `/status/{job_id}`, `/download/...`)
- Phase 9 : frontend (upload, choix du fournisseur, barre de progression)
- Phase 10 : test bout-en-bout sur le PDF réel

## Structure

```
dictionary-extractor/
├── backend/
│   └── services/
│       ├── pdf_extractor.py   # PDF -> texte (natif + OCR)
│       ├── cleaner.py         # normalisation sans perte linguistique
│       └── segmenter.py       # texte -> entrées candidates
├── tests/
│   ├── fixtures/sample_extract.txt
│   └── test_segmenter.py
├── requirements.txt
└── .env.example
```
