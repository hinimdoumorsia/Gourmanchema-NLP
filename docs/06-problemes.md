# 6. Problèmes Rencontrés et Solutions

## Problème 1 : Encodage des PDFs
**Problème** : Les PDFs contiennent des caractères mal encodés. Exemple : "é" devient "Ã©", "ç" devient "Ã§"

**Solution** : Détection automatique de l'encodage avec `chardet`
```python
import chardet

def detect_and_fix_encoding(file_path):
    # Détecter l'encodage
    with open(file_path, 'rb') as f:
        raw_data = f.read()
        result = chardet.detect(raw_data)
        encoding = result['encoding']
    
    # Lire avec le bon encodage
    with open(file_path, 'r', encoding=encoding, errors='ignore') as f:
        content = f.read()
    
    # Nettoyer les caractères problématiques
    replacements = {
        'Ã©': 'é',
        'Ã¨': 'è', 
        'Ã§': 'ç',
        'Ã ': 'à',
        'Ã´': 'ô',
        'Ã®': 'î',
        'Ã»': 'û'
    }
    for wrong, correct in replacements.items():
        content = content.replace(wrong, correct)
    
    return content