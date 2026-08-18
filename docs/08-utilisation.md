# 8. Guide d'Utilisation

## Installation des dépendances

```bash
pip install pandas datasets transformers
```

## Chargement avec Hugging Face

```python
from datasets import load_dataset

# Charger le dataset
dataset = load_dataset("ton_nom/gourmenchema")

# Afficher un exemple
print(dataset["train"][0])

# Afficher les statistiques
print(dataset["train"].shape)
```

## Chargement avec Pandas (JSONL)

```python
import pandas as pd
import json

data = []

with open("gourmenchema_dataset.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        data.append(json.loads(line))

df = pd.DataFrame(data)

print(df.head())
print(df.info())
```

## Chargement avec Pandas (CSV)

```python
import pandas as pd

df = pd.read_csv("gourmenchema_dataset.csv")

print(df.head())
```

## Entraînement d'un modèle de traduction

```python
from transformers import (
    AutoTokenizer,
    DataCollatorForSeq2Seq,
    AutoModelForSeq2SeqLM
)

tokenizer = AutoTokenizer.from_pretrained("google/mt5-small")

model = AutoModelForSeq2SeqLM.from_pretrained("google/mt5-small")

def tokenize_function(examples):
    return tokenizer(
        examples["text"],
        padding=True,
        truncation=True,
        max_length=128
    )

tokenized_dataset = dataset.map(
    tokenize_function,
    batched=True
)

collator = DataCollatorForSeq2Seq(tokenizer)
```

## Visualisation des données

```python
import matplotlib.pyplot as plt

df["theme"].value_counts().plot(kind="bar")
plt.title("Distribution des thèmes")
plt.show()

df["text_len"] = df["text"].str.len()
df["text_len"].hist()

plt.title("Distribution de la longueur des phrases")
plt.xlabel("Longueur")
plt.ylabel("Fréquence")
plt.show()
```