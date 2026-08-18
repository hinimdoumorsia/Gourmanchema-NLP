# Projet GulMuLLM — Dataset Gourmantchéma

Bienvenue sur la documentation du projet **GulMuLLM** (Gourmantchéma Language Learning Model).

Ce projet construit le premier dataset structuré librement réutilisable pour la langue **Gourmantchéma** (Gulmancema), une langue Gur parlée par environ 1,1 à 1,5 million de personnes au Burkina Faso, au Togo, au Niger et au Bénin.

---

## Objectifs du projet

- ✅ Transformer un dictionnaire papier Gourmantchéma ⇄ Français ⇄ Anglais (PDF) en un corpus structuré et exploitable
- ✅ Développer un pipeline d'extraction reproductible, piloté par LLM, avec support multi-fournisseurs
- ✅ Fournir une ressource pour le Traitement Automatique des Langues (TAL) sur une langue peu dotée
- ✅ Préserver et valoriser le patrimoine linguistique gourmantché

---

## Le dataset en un coup d'œil

| Élément | Valeur |
|---|---|
| **Volume** | 25 689 lignes (18 496 définitions + 7 193 exemples), 18 311 lemmes uniques |
| **Langues** | Gourmantchéma ↔ Français ↔ Anglais |
| **Formats** | CSV, XLSX |
| **Source** | Dictionnaire papier numérisé (PDF, 1609 pages, born-digital) — première source traitée, voir [2. Sources des Données Brutes](02-donnees-brutes.md) pour les autres sources en cours d'ajout |
| **Couverture** | Intégralité des 1609 pages du dictionnaire |

## Pipeline d'extraction

Le dataset est construit à partir du dictionnaire PDF via un pipeline en 5 étapes : extraction du texte natif (PyMuPDF), segmentation en blocs, structuration par LLM (Anthropic / Groq / Gemini), validation qualité (Pydantic), puis assemblage du dataset final. Voir [3. Pipeline d'Extraction](03-pipeline.md) pour le détail.

## Pour commencer

- Nouveau sur le projet ? Commencez par [1. Présentation du Projet](01-presentation.md).
- Vous voulez utiliser le dataset ou relancer le pipeline ? Voir [8. Guide d'Utilisation](08-utilisation.md).
- Une erreur ou un comportement inattendu ? Voir [6. Problèmes Rencontrés et Solutions](06-problemes.md).

---

## Équipe et contributeurs

Ce travail a été réalisé par l'équipe **GulMuLLM**, composée de :

- **Hinimdou Morsia Guitdam**
- **Abdoul Aziz Balma**
- **Djibril Sall**

Chaque membre a pris en charge l'extraction d'environ un tiers du dictionnaire (~536 pages), avant fusion des trois portions en un dataset unique.
