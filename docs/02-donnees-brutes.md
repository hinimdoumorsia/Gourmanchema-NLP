# 2. Sources des Données Brutes

Voici la liste des sources identifiées pour ce projet :

| Source | Type | Volume estimé | Statut |
| :--- | :--- | :--- | :--- |
| **Traduction de la Bible** | Textes parallèles (Français-Gourmenchéma) | ~30 000 versets | ✅ Disponible |
| **Archives de la radio Rood Wooko** | Audio + Transcriptions partielles | ~50 heures | ⏳ En cours de numérisation |
| **Dictionnaire SIL** | Fichier PDF/XML | ~5 000 entrées | ✅ Extrait |
| **Livres scolaires** | PDF scannés | ~200 pages | ❌ À traiter (OCR) |

## Problèmes rencontrés avec les sources
- Les PDFs contiennent souvent des polices non reconnues (encodage Unicode défectueux)
- Les audios ont des bruits de fond importants
- Certains textes sont en ancienne orthographe

## Stratégies d'acquisition
- Web scraping avec `BeautifulSoup` et `requests`
- OCR avec `Tesseract` pour les documents scannés
- Extraction automatique de texte depuis XML