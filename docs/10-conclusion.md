# 10. Conclusion

## Bilan du projet

Le projet GulMuLLM a atteint son objectif principal :

- ✅ Construire un **dataset structuré Gourmantchéma ⇄ Français ⇄ Anglais**, à partir d'un premier dictionnaire papier numérisé (1609 pages) — voir [2. Sources des Données Brutes](02-donnees-brutes.md) pour les autres sources en cours d'ajout.
- ✅ Développer un **pipeline d'extraction reproductible et documenté**, capable de repartir sur un autre dictionnaire similaire.
- ✅ Couvrir l'**intégralité du document source**, malgré des contraintes fortes de quotas d'API gratuits.
- ✅ Produire une documentation destinée à faciliter la réutilisation du dataset et du pipeline.

## Résultats clés

| Métrique | Valeur |
|---|---|
| Lignes du dataset final | 25 689 |
| Lemmes uniques | 18 311 |
| Pages sources couvertes | 1609 / 1609 (100 %) |
| Fournisseurs LLM intégrés | 3 (Anthropic, Groq, Gemini) |
| Formats de sortie | CSV, XLSX |

## Impact

- **Préservation numérique** d'une ressource lexicographique jusqu'ici uniquement disponible sous forme papier/PDF.
- **Ressource de recherche** pour la linguistique et le TAL sur une langue peu dotée.
- **Base réutilisable** pour des applications futures (dictionnaire numérique consultable, traduction automatique, outils pédagogiques).

## Limites actuelles

- **Aucune relecture humaine systématique n'a encore été effectuée** : la colonne `validation_humaine` vaut `non` sur l'ensemble des 25 689 lignes. Le dataset reflète directement la sortie du pipeline automatisé (LLM + validation Pydantic), pas une correction linguistique experte.
- **Attribution de page** : imprécise (±1 page) sur `dataset_final.xlsx`, produit avant la correction du pipeline sur ce point ; un nouveau run la résoudrait (voir [4. Format du Dataset Final](04-format-dataset.md)).
- **Débit d'extraction contraint** par les quotas gratuits des API LLM, ce qui a demandé une gestion active de plusieurs clés/fournisseurs plutôt qu'un traitement en un seul run continu (voir [6. Problèmes Rencontrés et Solutions](06-problemes.md)).
- Certaines entrées denses (proverbes, exemples multiples imbriqués) restent imparfaitement structurées malgré les scripts de nettoyage — volontairement laissées telles quelles plutôt que "corrigées" par une heuristique risquée.

## Perspectives d'évolution

**Court terme**

- **Regénérer le dataset** avec la version corrigée du pipeline (attribution de page exacte, gestion Groq améliorée) pour remplacer `dataset_final.xlsx`.
- Mettre en place une **relecture humaine** (au moins par échantillonnage) pour faire progresser `validation_humaine`.
- Traiter manuellement les quelques dizaines d'entrées signalées comme structurellement ambiguës par les scripts de nettoyage.

**Moyen terme**

- Publier le dataset sur une plateforme comme Hugging Face Datasets pour faciliter sa réutilisation par la communauté TAL.
- Construire une interface de consultation type dictionnaire numérique (recherche par lemme, par sens, par catégorie).

**Long terme**

- Étendre le pipeline à d'autres sources ou d'autres dictionnaires de langues Gur peu dotées.
- Explorer l'entraînement d'un modèle de traduction Gourmantchéma ↔ Français à partir de ce corpus.

## Remerciements et licence

Merci à toutes les personnes ayant contribué à la relecture, aux tests et à la correction du pipeline au fil du projet. Les conditions de réutilisation du dataset et du code sont précisées avec l'équipe — voir [11. Contact](11-contact.md).
