# GulMuLLM v2 — Journal des changements

Audit + refonte du pipeline d'extraction, réalisés sur le PDF réel du
dépôt (`dictionnaire_gulmance.pdf`, 1609 pages). Toutes les mesures
ci-dessous sont issues d'exécutions réelles, pas d'estimations.

## 1. Benchmark des méthodes d'extraction

Script : `scripts/benchmark_extraction.py` (réutilisable sur tout futur PDF).

| Méthode | Temps (8 pages) | Diacritiques préservés | Ordre de lecture (2 colonnes) |
|---|---|---|---|
| **PyMuPDF** | 0.07s | 866/866 (100%) | ✅ correct |
| pdftotext (poppler) | 0.19s | 866/866 (100%) | ✅ correct |
| pdfplumber | 3.14s | 866/866 (100%) | ❌ mélange les colonnes |
| Tesseract OCR | 38.30s | 239/866 (28%) | ✅ correct |
| docling | échec (dépendance torch/transformers non installable proprement dans l'environnement de test ; télécharge par ailleurs des modèles depuis HuggingFace Hub au premier lancement) | — | — |

**Découverte clé : le PDF source n'est pas scanné.** Vérifié sur les 1609
pages (échantillonnage systématique) : 0 page pauvre en texte natif.
C'est un PDF **entièrement "born-digital"**.

**Décision (implémentée) :** PyMuPDF reste le moteur principal (déjà le
cas en v1, confirmé optimal). `pdftotext` est ajouté comme second avis
léger avant de basculer en OCR. Tesseract est conservé mais relégué en
tout dernier recours — sur ce PDF il ne devrait jamais être déclenché, et
c'est voulu : il fait perdre 72% des diacritiques toniques du
Gourmantchéma, critiques pour le sens.

## 2. Bug critique corrigé : la segmentation en entrées

**Constat empirique** (reproductible avec l'ancien code) : l'heuristique
`_ENTRY_START_RE` cherchait des abréviations grammaticales génériques
(`n.`, `v.`, `adj.`...) alors que ce dictionnaire utilise son propre
vocabulaire (`yèli.`, `yènàali.`, `genre:`, `Adjectif.`, `interjection.`,
`synonyme:`, `Emprunt:`, `Pluriel:`, `Catégorie :`...). Résultat : la
regex ne matchait presque jamais, et le pipeline retombait systématique-
ment sur le mode de secours (paquets fixes de 8 lignes), qui **coupe des
entrées lexicales en deux et en mélange d'autres** — vérifié sur des
blocs réels de la page 1.

**Correction :** nouvelle stratégie par défaut (`SEGMENTATION_STRATEGY=pages`)
dans `src/pdf_extractor.py::PageBlockBuilder`. Le texte est regroupé par
page (ou plusieurs pages jusqu'à une taille cible, ~3500 car.), avec un
court chevauchement contextuel entre blocs. La détection fine des
frontières d'entrée est déléguée au LLM (qui excelle à cette tâche) plutôt
qu'à une regex fragile et spécifique à un seul ouvrage.

Effet mesuré sur les 200 premières pages :
- v1 (regex) : **1176 blocs**, majoritairement des fragments d'entrées coupées
- v2 (pages) : **100 blocs**, chacun contenant des entrées complètes

Extrapolé sur les 1609 pages : **~805 blocs contre ~9450** → environ
**11,7× moins d'appels LLM**, en plus de la correction qualité.

L'ancienne segmentation regex est conservée (`--segmentation regex`) pour
les cas où un dictionnaire suit un format grammatical homogène et connu.

## 3. Parallélisation du pipeline

`src/main.py` traitait les blocs strictement en série. Sur ~800-1000
blocs, même en série, c'est maintenant raisonnable — mais l'ajout d'un
`ThreadPoolExecutor` (paramètre `--workers`, défaut `MAX_WORKERS=6`) était
déjà noté comme piste connue dans le README et restait pertinent pour la
robustesse à plus grande échelle (autre dictionnaire, plus gros corpus).
Le cache disque (clé = hash du bloc, écriture atomique) est nativement
compatible avec l'exécution concurrente ; seuls le tracker de progression
et l'écriture du dataset sont protégés par verrou.

## 4. Autres corrections

- **`src/validator.py`** : la clé de déduplication n'inclut plus
  `sense_id` (elle utilise désormais `(lemme, gourmantchema)` normalisés).
  Raison : avec le chevauchement contextuel entre blocs (§2), une même
  entrée peut être vue deux fois par le LLM avec un `sense_id` différent
  d'un appel à l'autre. Ajout d'une détection (non bloquante, informative)
  de perte de diacritiques Gourmantchéma.
- **`src/llm_extractor.py`** : prompt mis à jour pour la nouvelle
  granularité (un bloc = plusieurs entrées, potentiellement précédées
  d'un contexte de continuité à ne pas re-structurer). `max_tokens` porté
  de 4000 à 8000 (un bloc produit désormais bien plus d'entrées JSON par
  appel).
- **`tests/test_models.py::test_sense_entry_invalid_type`** : corrigé.
  Le test attendait une `ValidationError`, alors que le validateur
  `coerce_type` est explicitement conçu (cf. sa docstring) pour
  *récupérer* un type non standard plutôt que rejeter toute l'entrée. Le
  test contredisait le comportement documenté et voulu du code — corrigé
  pour vérifier la récupération plutôt que le rejet. Bug préexistant,
  sans lien avec les changements ci-dessus (reproductible sur le dépôt
  original).
- **`decoupagePDF/`** retiré de cette livraison : dossier de 52 Mo (800
  PDF de 2 pages) issu d'une expérience de découpage jamais branchée au
  pipeline réel (`src/pdf_extractor.py` ouvrait toujours le PDF source
  complet). Code mort, non nécessaire avec la nouvelle segmentation par
  pages qui s'appuie directement sur `PyMuPDF`/pages du PDF original.
- **`.env.example`** ajouté (référencé par le README mais absent de
  l'archive), avec toutes les nouvelles variables de configuration.

## 5. Suite de tests

26/26 tests passent (`pytest tests/ -v`), dont 5 nouveaux tests couvrant
`PageBlockBuilder` (regroupement par taille cible, chevauchement,
gestion des pages vides).

## 6. Ce qui n'a PAS été changé

- `src/models.py` (schéma Pydantic) : déjà solide, inchangé.
- `src/cache.py` : déjà thread-safe par construction (écriture atomique
  tmp+replace), inchangé.
- `src/dataset_builder.py` : logique d'agrégation/déduplication déjà
  correcte, inchangé.

## Limite connue (v2)

Un bloc peut désormais couvrir plusieurs pages ; le champ `source_page`
d'une entrée est calé sur la **première** page du bloc, avec une marge
d'imprécision possible de ±1 page pour une entrée proche de la fin d'un
bloc multi-pages. Compromis jugé largement positif face à la correction
du bug de segmentation (§2), mais à garder en tête si `source_page` est
utilisé pour un usage nécessitant une précision page-exacte.
