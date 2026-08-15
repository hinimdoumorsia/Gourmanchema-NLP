# dictionary-extractor — Pipeline PDF → CSV/XLSX pour dictionnaires Gourmanchema


## 🎥 Démonstration

> **GulMuLLM Dictionary Extractor V2** propose un pipeline automatisé permettant d’extraire et de structurer les entrées lexicales à partir de dictionnaires au format PDF.
>
> La démonstration ci-dessous présente le fonctionnement de l’outil, depuis le traitement du document jusqu’à l’extraction des données structurées.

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

# README

Pour démarrer le projet, il faut le placer à la **racine du projet**, puis lancer le fichier `app.py`.

```bash
python app.py
