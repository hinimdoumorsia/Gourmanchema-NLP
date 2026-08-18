# 4. Format du Dataset Final

## Formats disponibles
- **JSON Lines (`.jsonl`)** : Un JSON par ligne, idéal pour l'entraînement de modèles
- **CSV** : Pour une ouverture facile dans Excel

## Structure des données
| Colonne | Type | Description |
|---------|------|-------------|
| `sentence_id` | string | Identifiant unique de la phrase |
| `text` | string | Texte en Gourmenchéma |
| `translation` | string | Traduction en Français |
| `audio_path` | string | Chemin du fichier audio (optionnel) |
| `speaker_gender` | string | Genre du locuteur (M/F) |
| `theme` | string | Thème : religion, agriculture, quotidien |
| `source` | string | Source : bible, dictionnaire, radio |
| `quality_score` | float | Score de qualité entre 0 et 1 |

## Exemple en JSONL
```json
{"sentence_id": "gour_001", "text": "Ning barma", "translation": "Bonjour le monde", "theme": "quotidien", "source": "radio", "quality_score": 0.95}
{"sentence_id": "gour_002", "text": "Moadi n yalgi", "translation": "Dieu est grand", "theme": "religion", "source": "bible", "quality_score": 0.98}