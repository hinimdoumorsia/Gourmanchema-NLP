# 7. Ressources Nécessaires

## Ressources humaines

| Rôle | Contribution sur ce projet |
|---|---|
| **Développeurs Python** | Conception et maintenance du pipeline d'extraction (segmentation, appels LLM, validation, assemblage du dataset) |
| **3 extracteurs** | Répartition du dictionnaire (1609 pages) en trois plages, chacun exécutant le pipeline sur sa portion |
| **Relecture humaine** | Non encore réalisée systématiquement sur ce dataset (`validation_humaine = non` sur l'ensemble) — ressource à mobiliser pour la suite, voir [10. Conclusion](10-conclusion.md) |

Contrairement à un projet de constitution de corpus multi-sources, ce projet **n'a pas nécessité** de linguiste dédié à la transcription audio, ni d'annotateur pour du scraping web — l'essentiel de l'effort a porté sur l'ingénierie du pipeline d'extraction et sur la gestion des quotas d'API.

## Ressources techniques (matériel)

Le pipeline ne fait **aucun calcul local lourd** : l'extraction PDF est rapide (PyMuPDF), et la structuration est déléguée à des API LLM distantes. Aucun GPU n'est nécessaire.

| Ressource | Minimum | Confortable |
|---|---|---|
| RAM | 4 Go | 8 Go+ |
| Stockage | quelques centaines de Mo (PDF source ~12 Mo, cache et logs) | 1 Go |
| Processeur | tout processeur récent | — |
| GPU | non requis | non requis |
| Connexion internet | requise (appels API) | — |

## Ressources logicielles

- **Python 3.10+**
- Dépendances listées dans `requirements.txt` (voir [5. Documentation Technique](05-technique.md))
- `pdftotext` (paquet `poppler-utils` / `poppler`) — optionnel, second moteur d'extraction léger avant l'OCR
- Tesseract OCR — optionnel, filet de sécurité en dernier recours (non déclenché sur ce PDF, qui est entièrement born-digital)

## Ressources externes : clés API LLM

Le pipeline nécessite **au moins une** clé API parmi les cinq fournisseurs supportés. En pratique, sur des dictionnaires volumineux, **disposer de plusieurs clés (voire de plusieurs fournisseurs)** accélère fortement le traitement, les tiers gratuits étant restrictifs (voir [6. Problèmes Rencontrés et Solutions](06-problemes.md)).

| Fournisseur | Tier gratuit | Où obtenir une clé |
|---|---|---|
| **Anthropic (Claude)** | Non — payant | console.anthropic.com |
| **Groq (Llama 3.3 70B)** | Oui, quota journalier limité | console.groq.com |
| **Gemini** | Oui, quota par modèle très limité selon le modèle | ai.google.dev |
| **OpenRouter** | Modèles suffixés `:free` disponibles, mais capacité de calcul mutualisée et parfois lente ; le modèle par défaut du projet n'est **pas** gratuit, à changer explicitement pour rester en tier gratuit | openrouter.ai |
| **Mistral** | Non — payant | console.mistral.ai |

## Documentation

- Documentation projet (ce site).
- README et journal des changements (`CHANGES_V2.md`) dans le dépôt du code.
