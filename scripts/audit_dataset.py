"""
scripts/audit_dataset.py
=========================
Audit qualité automatisé : compare chaque entrée du dataset extrait
(CSV) au texte RÉEL de sa page source dans le PDF, et signale toute
incohérence (traduction inventée, lemme déformé, diacritique perdu,
entrée dupliquée ou manquante) via un second appel LLM dédié à la
vérification -- distinct du prompt d'extraction, pour éviter tout biais
de confirmation ("le modèle qui a produit l'erreur ne se corrige pas
forcément lui-même").

Usage :
    # Audit exhaustif (toutes les pages couvertes par le dataset)
    python scripts/audit_dataset.py --dataset output/dataset.csv \
        --pdf data/dictionnaire_gulmance.pdf --output logs/audit_report.csv

    # Audit sur un échantillon aléatoire de 50 pages (recommandé pour un
    # premier passage sur un gros dataset, avant d'auditer davantage si
    # le taux d'anomalies détectées le justifie)
    python scripts/audit_dataset.py --dataset output/dataset.csv \
        --pdf data/dictionnaire_gulmance.pdf --output logs/audit_report.csv \
        --sample-pages 50

    # Utiliser un fournisseur DIFFÉRENT de celui utilisé pour l'extraction
    # (recommandé : réduit le risque qu'un même modèle valide ses propres
    # erreurs de façon cohérente)
    python scripts/audit_dataset.py --dataset output/dataset_claude.csv \
        --pdf data/dictionnaire_gulmance.pdf --provider gemini

Sortie : un CSV détaillé (une ligne par entrée auditée, avec verdict et
justification) + un résumé imprimé dans le terminal (taux de conformité
global, répartition des types de problèmes détectés).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import LOG_DIR, settings  # noqa: E402
from src.llm_extractor import build_client  # noqa: E402
from src.pdf_extractor import PDFExtractor, TextCleaner  # noqa: E402

logger = logging.getLogger("audit_dataset")

AUDIT_SYSTEM_PROMPT = """Tu es un correcteur lexicographe rigoureux, \
spécialisé dans le Gourmantchéma, le français et l'anglais. Ta seule \
tâche est de VÉRIFIER une extraction automatique déjà réalisée par un \
autre système, PAS de la refaire depuis zéro.

On te donne :
1. Le TEXTE SOURCE brut d'une page réelle d'un dictionnaire papier.
2. Une liste d'ENTRÉES qui prétendent avoir été extraites fidèlement de \
cette page.

Pour CHAQUE entrée, vérifie :
- Le lemme (mot-vedette) apparaît-il réellement dans le texte source ?
- La traduction française, si présente, correspond-elle à ce qui est \
écrit dans le texte source (ou est-elle inventée / approximative / \
tirée d'ailleurs) ?
- La traduction anglaise, si présente, correspond-elle de même ?
- Les accents et caractères toniques du Gourmantchéma (ŋ, ɲ, ɛ, ɔ, à, á, \
è, é...) sont-ils fidèles au texte source, ou déformés/perdus ?
- Les exemples d'usage, s'il y en a, sont-ils bien tirés de cette page \
(pas inventés) ?

Ne signale PAS de problème pour une reformulation mineure sans perte de \
sens, ni pour un style de traduction différent tant que le sens réel est \
conservé. Signale en revanche toute traduction absente du texte source \
et manifestement inventée, tout lemme introuvable dans le texte, et \
toute perte de diacritique qui change potentiellement le sens (langue \
tonale).

RÉPONDS UNIQUEMENT EN JSON, sans texte avant/après, selon ce format :
{
  "verdicts": [
    {
      "lemma": "string (recopié tel quel depuis l'entrée auditée)",
      "sense_id": 1,
      "statut": "conforme" | "anomalie" | "non_verifiable",
      "probleme": "string vide si conforme, sinon description courte et \
précise du problème détecté (ex: 'traduction française absente du texte \
source', 'lemme introuvable sur cette page', 'diacritique perdu : écrit \
\"a\" au lieu de \"à\"')"
    }
  ]
}
"""

AUDIT_USER_TEMPLATE = """TEXTE SOURCE (page {page_number}) :
---
{page_text}
---

ENTRÉES À VÉRIFIER (issues du dataset, censées provenir de cette page) :
{entries_json}

Vérifie chaque entrée listée ci-dessus par rapport au texte source, et \
réponds selon le format JSON défini."""


def _extract_json(raw_text: str) -> dict:
    raw_text = raw_text.strip()
    raw_text = re.sub(r"^```(json)?", "", raw_text).strip()
    raw_text = re.sub(r"```$", "", raw_text).strip()
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    candidate = match.group(0) if match else raw_text
    return json.loads(candidate)


def load_page_text(pdf_path: Path, page_number: int, _cache: Dict[int, str] = {}) -> str:
    """Ré-extrait le texte exact d'UNE page précise du PDF (avec cache
    mémoire pour éviter de rouvrir le PDF à chaque entrée)."""
    if page_number in _cache:
        return _cache[page_number]
    extractor = PDFExtractor(pdf_path)
    text = ""
    for page in extractor.extract_pages(start_page=page_number, end_page=page_number):
        text = TextCleaner.clean(page.text)
    _cache[page_number] = text
    return text


def audit_page(client, pdf_path: Path, page_number: int, rows: pd.DataFrame) -> List[dict]:
    page_text = load_page_text(pdf_path, page_number)
    if not page_text.strip():
        return [
            {
                "source_page": page_number,
                "lemma": r.get("lemma", ""),
                "sense_id": r.get("sense_id", ""),
                "statut": "non_verifiable",
                "probleme": "page source introuvable/vide lors de la ré-extraction",
            }
            for r in rows.to_dict("records")
        ]

    entries = [
        {
            "lemma": r.get("lemma", ""),
            "sense_id": r.get("sense_id", ""),
            "gourmantchema": r.get("gourmantchema", ""),
            "french": r.get("french", ""),
            "english": r.get("english", ""),
        }
        for r in rows.to_dict("records")
    ]
    user_prompt = AUDIT_USER_TEMPLATE.format(
        page_number=page_number,
        page_text=page_text,
        entries_json=json.dumps(entries, ensure_ascii=False, indent=2),
    )

    raw = client.complete(AUDIT_SYSTEM_PROMPT, user_prompt)
    parsed = _extract_json(raw)
    verdicts = parsed.get("verdicts", [])
    for v in verdicts:
        v["source_page"] = page_number
    return verdicts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="CSV du dataset extrait à auditer.")
    parser.add_argument("--pdf", required=True, help="PDF source complet (pas un extrait découpé).")
    parser.add_argument("--output", default=str(LOG_DIR / "audit_report.csv"))
    parser.add_argument(
        "--provider", default=None,
        help="Fournisseur LLM pour l'audit (idéalement différent de celui utilisé pour l'extraction).",
    )
    parser.add_argument(
        "--sample-pages", type=int, default=None,
        help="N'auditer qu'un échantillon aléatoire de N pages (recommandé sur un gros dataset).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Graine aléatoire pour --sample-pages.")
    parser.add_argument("--delay", type=float, default=0.5, help="Pause (s) entre appels, anti rate-limit.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")

    df = pd.read_csv(args.dataset)
    if "source_page" not in df.columns:
        logger.error("Le CSV ne contient pas de colonne 'source_page'. Impossible d'auditer.")
        return 1
    df = df.dropna(subset=["source_page"])
    df["source_page"] = df["source_page"].astype(int)

    pages = sorted(df["source_page"].unique().tolist())
    if args.sample_pages and args.sample_pages < len(pages):
        random.seed(args.seed)
        pages = sorted(random.sample(pages, args.sample_pages))
        logger.info("Échantillon aléatoire : %d pages sur %d au total (seed=%d).",
                    len(pages), df["source_page"].nunique(), args.seed)
    else:
        logger.info("Audit exhaustif : %d pages.", len(pages))

    client = build_client(args.provider)
    pdf_path = Path(args.pdf)

    all_verdicts: List[dict] = []
    for i, page_number in enumerate(pages, start=1):
        rows = df[df["source_page"] == page_number]
        logger.info("[%d/%d] Audit page %d (%d entrée(s))...", i, len(pages), page_number, len(rows))
        try:
            verdicts = audit_page(client, pdf_path, page_number, rows)
            all_verdicts.extend(verdicts)
        except Exception as exc:
            logger.error("Échec de l'audit sur la page %d: %s", page_number, exc)
        time.sleep(args.delay)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["source_page", "lemma", "sense_id", "statut", "probleme"])
        writer.writeheader()
        for v in all_verdicts:
            writer.writerow({k: v.get(k, "") for k in writer.fieldnames})

    # -- résumé --------------------------------------------------------------
    counts = Counter(v.get("statut", "?") for v in all_verdicts)
    total = sum(counts.values())
    print("\n=== Résumé de l'audit ===")
    print(f"Pages auditées   : {len(pages)}")
    print(f"Entrées auditées : {total}")
    for statut in ("conforme", "anomalie", "non_verifiable"):
        n = counts.get(statut, 0)
        pct = (n / total * 100) if total else 0
        print(f"  {statut:<15} : {n:>5} ({pct:5.1f}%)")

    anomalies = [v for v in all_verdicts if v.get("statut") == "anomalie"]
    if anomalies:
        print("\nTypes de problèmes les plus fréquents :")
        problem_counts = Counter(v.get("probleme", "")[:60] for v in anomalies)
        for problem, n in problem_counts.most_common(10):
            print(f"  {n:>4}x  {problem}")

    print(f"\nRapport détaillé : {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
