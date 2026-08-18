# 3. Pipeline d'Extraction

Le pipeline est orchestré par un script Python (`extractor.py`). Voici les 4 étapes clés :

## Étape 1 : Acquisition
- **Web Scraping** : Récupération des textes en ligne via `BeautifulSoup`
- **OCR** : Utilisation de `Tesseract` pour les images/scans
- **Conversion Audio** : Découpage des fichiers `MP3/WAV` en segments de 30s

## Étape 2 : Nettoyage (Preprocessing)
```python
# Exemple de fonction de nettoyage
import re

def clean_text(text):
    text = text.lower()
    text = re.sub(r'[^a-zA-Zà-ú\s]', '', text)  # Garde les accents
    text = re.sub(r'\s+', ' ', text)  # Supprime les espaces multiples
    return text.strip()