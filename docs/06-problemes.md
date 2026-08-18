# 6. Problèmes Rencontrés et Solutions

Cette page recense les problèmes réels rencontrés pendant le développement et l'exécution du pipeline, avec la solution retenue pour chacun.

## 1. La segmentation par regex ratait presque toutes les entrées

**Constat.** L'heuristique initiale (`EntrySegmenter`) cherchait des abréviations grammaticales génériques (`n.`, `v.`, `adj.`…) pour détecter le début d'une nouvelle entrée. Ce dictionnaire utilise son propre vocabulaire (`yèli.`, `mámáado.`, `genre:`, `synonyme:`…), donc la regex ne matchait presque jamais. Le pipeline retombait alors sur un découpage arbitraire par paquets de 8 lignes, qui **coupait des entrées lexicales en deux et en mélangeait d'autres**.

**Solution.** Nouvelle stratégie par défaut, `PageBlockBuilder` : regroupement par page (jusqu'à une taille cible d'environ 3500 caractères), avec un court chevauchement contextuel entre blocs. La détection fine des frontières d'entrées est déléguée au LLM, qui excelle à cette tâche. Effet mesuré : ~11,7× moins de blocs sur l'ensemble du dictionnaire, et des entrées complètes au lieu de fragments. Voir [3. Pipeline d'Extraction](03-pipeline.md).

## 2. Choix du moteur d'extraction PDF

**Constat.** Plusieurs moteurs candidats (PyMuPDF, pdftotext, pdfplumber, Tesseract OCR) donnent des résultats très différents en vitesse, en préservation des diacritiques et en respect de l'ordre de lecture sur une mise en page à deux colonnes.

**Solution.** Comparatif mesuré (`scripts/benchmark_extraction.py`) sur 8 pages réelles : PyMuPDF l'emporte largement (rapide, 100 % des diacritiques préservées, ordre de lecture correct). pdfplumber mélange les colonnes ; Tesseract perd 72 % des diacritiques toniques — inacceptable pour une langue où elles sont porteuses de sens.

## 3. Quotas gratuits des API LLM très restrictifs

**Constat.** Le tier gratuit de Groq (modèle `llama-3.3-70b-versatile`) est limité à environ **100 000 tokens/jour** et 12 000 tokens/minute par clé. Un bloc représentant en moyenne ~10 000 à 11 000 tokens (prompt système + texte + réponse JSON), une seule clé ne permet de traiter qu'**environ 9 à 10 blocs par jour** en pratique — bien moins que les dizaines de blocs par jour espérées initialement.

**Solution.**

- Réduction du nombre de workers parallèles à `--workers 1` sur tier gratuit, pour éviter les rejets en cascade par dépassement du quota par minute (TPM), qui gaspillaient du quota journalier en tentatives systématiquement rejetées.
- **Rotation de plusieurs clés API**, y compris entre plusieurs fournisseurs (Groq, Gemini, OpenRouter, Mistral), une fois une clé épuisée pour la journée.
- Reprise systématique via `--resume` : chaque changement de clé ou de fournisseur reprend exactement là où le run précédent s'est arrêté, sans repayer les blocs déjà réussis (grâce au cache disque, indépendant de la clé utilisée).
- Ajout d'**OpenRouter** comme quatrième fournisseur pour diversifier les sources de quota gratuit (voir point 6 ci-dessous).

## 4. Réponses JSON tronquées

**Constat.** Avec une limite de tokens de sortie trop basse (`GROQ_MAX_TOKENS=4000`), les réponses du LLM étaient parfois coupées en plein milieu du JSON pour les blocs les plus denses (nombreuses entrées sur une page). Le pipeline détectait bien le JSON invalide et retentait automatiquement — mais chaque tentative retentée **consommait à nouveau la quasi-totalité du quota**, sans jamais aboutir : un cercle vicieux qui épuisait le quota journalier en quelques minutes sans réel progrès.

**Solution.** Augmentation de la limite de tokens de sortie (`GROQ_MAX_TOKENS` porté à 8000, `GEMINI_MAX_TOKENS` à 16000), suffisante pour couvrir les blocs les plus denses sans troncature.

## 5. Traduction anglaise "fuyant" dans le champ français

**Constat.** Le dictionnaire source formate systématiquement ses définitions `français; anglais.` (ex. `léopard; leopard.`). Sur environ 270 lignes de type `definition`, le LLM a recopié l'intégralité de ce motif dans le champ `french` au lieu de le séparer proprement (`french = "creusement; digging"` au lieu de `french = "creusement"`, `english = "digging"`).

**Solution.** Script de nettoyage dédié (`scripts/clean_dataset_separators.py`) : détection du motif par comparaison du nombre de segments séparés par `;` entre `french` et `english`, extraction de la partie anglaise excédentaire de `french`, et récupération de la traduction anglaise manquante quand elle était totalement absente. Les cas réellement ambigus (synonymes multiples parallèles dans les deux langues, entrées-proverbes très denses) sont volontairement laissés de côté plutôt que "corrigés" à l'aveugle.

## 6. Plusieurs exemples compressés dans une seule ligne

**Constat.** Pour certaines entrées à exemples multiples, le LLM regroupait parfois plusieurs exemples distincts dans une seule ligne `example`, en séparant les phrases gourmantchéma par `;` et leurs traductions par `:` à l'intérieur d'un même champ, au lieu de générer une ligne par exemple.

**Solution.** Script de post-traitement qui détecte ces lignes (nombre de segments cohérent entre `gourmantchema`, `french` et `english`) et les éclate en autant de lignes distinctes qu'il y a d'exemples, en régénérant un identifiant unique pour chacune. Les lignes où le nombre de segments ne correspond pas exactement entre les trois champs sont laissées inchangées plutôt que découpées au hasard.

## 7. Modèles gratuits qui disparaissent ou changent sans préavis

**Constat.** Plusieurs modèles utilisés en cours de projet sont devenus indisponibles gratuitement en cours de route : `gemini-1.5-pro` (retiré du tier gratuit), `gemini-2.5-flash` ("no longer available to new users"), le modèle gratuit `meta-llama/llama-3.3-70b-instruct:free` d'OpenRouter (retiré de l'offre gratuite). Le SDK Python `google-generativeai` est lui-même officiellement déprécié par Google en cours de projet.

**Solution.** Configuration du modèle **entièrement paramétrable par variable d'environnement** (`GROQ_MODEL`, `GEMINI_MODEL`, `OPENROUTER_MODEL`), permettant de basculer sur un modèle encore disponible sans modifier le code. Vérification régulière de la disponibilité réelle des modèles gratuits (ex. liste des modèles `:free` d'OpenRouter via son API publique) plutôt que de se fier à une documentation qui change vite.

## 8. Modèles gratuits d'OpenRouter trop lents pour être exploitables

**Constat.** Malgré un quota théorique attractif (50 requêtes gratuites/jour, sans achat de crédit), plusieurs modèles gratuits testés sur OpenRouter (`openai/gpt-oss-20b:free`, `google/gemma-4-26b-a4b-it:free`) ont montré des temps de réponse de **4 à 7 minutes par appel**, avec des réponses parfois vides — la capacité de calcul allouée au tier gratuit étant fortement mutualisée.

**Solution.** OpenRouter reste intégré au pipeline (utile si un modèle gratuit plus rapide apparaît), mais n'a pas été retenu comme source principale de débit pour ce projet : Groq et Gemini, malgré leurs quotas plus stricts, sont restés plus rapides et fiables en pratique.

## 9. Clés API corrompues par des caractères visuellement identiques

**Constat.** Une clé API copiée-collée s'est retrouvée avec plusieurs caractères latins remplacés par des homoglyphes cyrilliques visuellement indiscernables (ex. `і` cyrillique au lieu de `i` latin, `Н` au lieu de `H`, `С` au lieu de `C`), rendant l'authentification systématiquement invalide sans que l'erreur soit visible à l'œil nu dans un éditeur.

**Solution.** Vérification systématique de la clé (longueur attendue, absence de caractères non-ASCII) avant chaque tentative d'utilisation ; en cas d'échec d'authentification, comparaison caractère par caractère plutôt que de supposer une clé simplement révoquée.

## 10. Fichier source supprimé accidentellement en cours de projet

**Constat.** Le PDF source (`data/dictionnaire_gulmance.pdf`, non versionné dans Git car exclu par `.gitignore`) a disparu du dossier `data/` en cours de projet, probablement supprimé par erreur en dehors du dépôt.

**Solution.** Une copie de sauvegarde existait dans un dossier d'expérimentation antérieur (`decoupagePDF/`), qui a permis de restaurer le fichier après vérification d'intégrité (nombre de pages, contenu d'une page test). Ce dossier `decoupagePDF/` (issu d'une expérience de découpage jamais branchée au pipeline réel) mérite d'être conservé comme filet de sécurité, ou à défaut, le PDF source devrait être sauvegardé dans un emplacement partagé de l'équipe en dehors du dépôt Git.

## 11. Attribution de page imprécise sur un bloc multi-pages

**Constat.** Signalé après usage réel du dataset : quand un bloc d'extraction regroupait plusieurs pages, toutes ses entrées héritaient par défaut de la page du **début** du bloc, y compris celles provenant en réalité de la page suivante — gênant pour qui veut vérifier une entrée extraite face au PDF original.

**Solution.** Deux corrections complémentaires : (1) `PageBlockBuilder` insère désormais un marqueur explicite avant le texte de chaque page à l'intérieur d'un bloc, et le LLM attribue chaque entrée au marqueur le plus proche plutôt qu'à la première page par défaut ; (2) `PDFExtractor` détecte automatiquement le numéro de page **réellement imprimé** dans le contenu de chaque page du dictionnaire, ce qui reste fiable même sur un extrait du PDF découpé indépendamment (contrairement à la position physique dans un fichier isolé, qui recommence toujours à 1). Voir [3. Pipeline d'Extraction](03-pipeline.md).
