# 1. Présentation du Projet

## Contexte
Le Gourmenchéma (parlé par environ 800 000 personnes au Burkina Faso, Togo et Bénin) est sous-représenté dans les bases de données NLP. Ce projet comble ce vide en proposant une méthodologie d'extraction reproductible.

## Problématique
- Absence de corpus textuels standards
- Données existantes dispersées (livres religieux, archives orales, dictionnaires papiers)
- Nécessité de nettoyer et d'aligner ces données

## Objectifs du Pipeline
1. **Scraper** ou numériser les sources disponibles
2. **Nettoyer** les textes (caractères spéciaux, fautes de frappe)
3. **Structurer** en paires (phrase source, phrase cible) ou en audio-textes
4. **Exporter** dans un format interopérable (JSONL, Parquet)

!!! info "Note"
    Ce projet est open-source et les données seront mises à disposition sous licence CC-BY-SA.

## Public cible
- Chercheurs en linguistique
- Développeurs NLP
- Traducteurs
- Communauté gourmenchéma