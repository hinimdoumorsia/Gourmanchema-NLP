"""
scripts/benchmark_extraction.py
================================
Benchmark comparatif des méthodes d'extraction de texte PDF, à ré-exécuter
si un nouveau PDF source (potentiellement scanné, ou de mise en page
différente) est utilisé avec ce pipeline.

Compare : PyMuPDF (fitz), pdfplumber, pdftotext (poppler), Tesseract OCR
(sur rasterisation), et docling si installé.

Usage :
    python scripts/benchmark_extraction.py --pdf data/mon_dictionnaire.pdf
    python scripts/benchmark_extraction.py --pdf data/mon_dictionnaire.pdf \
        --pages 1 2 3 50 500

Métriques rapportées :
- temps d'exécution (sur l'échantillon de pages)
- nombre de caractères extraits
- nombre de caractères spéciaux/diacritiques préservés
- taux de caractères de remplacement Unicode (indicateur de corruption)
- similarité (ratio difflib, normalisé) par rapport à la référence PyMuPDF

Sur le dictionnaire Gourmantchéma de référence de ce projet (PDF natif,
mise en page 2 colonnes), PyMuPDF est ressorti comme le meilleur choix :
le plus rapide, fidélité diacritique à 100%, seul à respecter nativement
l'ordre de lecture en colonnes. Voir le rapport d'audit du pipeline pour
le détail. Ce script permet de revalider ce choix sur un autre corpus.
"""

from __future__ import annotations

import argparse
import difflib
import io
import subprocess
import time
import unicodedata
from pathlib import Path

import fitz  # PyMuPDF

# Diacritiques/caractères spéciaux fréquents en Gourmantchéma (à adapter
# selon la langue source du dictionnaire traité).
DEFAULT_SPECIAL_CHARS = set("ŋɲɛɔʼàáèéìíòóùú")


def count_special_chars(text: str, special_chars: set[str]) -> int:
    return sum(1 for c in text if c in special_chars or unicodedata.combining(c))


def count_replacement_chars(text: str) -> int:
    return text.count("\ufffd") + text.count("??") + text.count("||")


def normalize_for_similarity(text: str) -> str:
    """Neutralise les différences de mise en forme non significatives
    (espaces, sauts de ligne) pour comparer le CONTENU plutôt que la mise
    en page brute entre moteurs."""
    return " ".join(text.split())


def run_pymupdf(pdf_path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    doc = fitz.open(pdf_path)
    texts = {}
    t0 = time.perf_counter()
    for p in pages:
        texts[p] = doc.load_page(p - 1).get_text("text")
    elapsed = time.perf_counter() - t0
    doc.close()
    return texts, elapsed


def run_pdfplumber(pdf_path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    import pdfplumber
    texts = {}
    t0 = time.perf_counter()
    with pdfplumber.open(pdf_path) as pdf:
        for p in pages:
            texts[p] = pdf.pages[p - 1].extract_text() or ""
    elapsed = time.perf_counter() - t0
    return texts, elapsed


def run_pdftotext(pdf_path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    texts = {}
    t0 = time.perf_counter()
    for p in pages:
        out = subprocess.run(
            ["pdftotext", "-f", str(p), "-l", str(p), "-enc", "UTF-8", str(pdf_path), "-"],
            capture_output=True, text=True, timeout=30,
        )
        texts[p] = out.stdout
    elapsed = time.perf_counter() - t0
    return texts, elapsed


def run_tesseract(pdf_path: Path, pages: list[int], lang: str = "fra+eng") -> tuple[dict[int, str], float]:
    import pytesseract
    from PIL import Image
    doc = fitz.open(pdf_path)
    texts = {}
    t0 = time.perf_counter()
    for p in pages:
        page = doc.load_page(p - 1)
        zoom = 300 / 72
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        texts[p] = pytesseract.image_to_string(img, lang=lang)
    elapsed = time.perf_counter() - t0
    doc.close()
    return texts, elapsed


def run_docling(pdf_path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    from docling.document_converter import DocumentConverter
    converter = DocumentConverter()
    t0 = time.perf_counter()
    result = converter.convert(str(pdf_path))
    elapsed = time.perf_counter() - t0
    return {"_all": result.document.export_to_markdown()}, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, help="Chemin du PDF à tester.")
    parser.add_argument(
        "--pages", type=int, nargs="+", default=None,
        help="Pages à échantillonner (1-indexé). Défaut : 8 pages réparties sur tout le document.",
    )
    parser.add_argument(
        "--special-chars", default=None,
        help="Chaîne de caractères spéciaux/diacritiques attendus (défaut: jeu Gourmantchéma).",
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    special_chars = set(args.special_chars) if args.special_chars else DEFAULT_SPECIAL_CHARS

    if args.pages:
        pages = args.pages
    else:
        doc = fitz.open(pdf_path)
        n = doc.page_count
        doc.close()
        step = max(1, n // 8)
        pages = list(range(1, n + 1, step))[:8]

    methods = {
        "PyMuPDF": run_pymupdf,
        "pdfplumber": run_pdfplumber,
        "pdftotext (poppler)": run_pdftotext,
        "Tesseract OCR": run_tesseract,
        "docling": run_docling,
    }

    reference = None
    print(f"Échantillon : {len(pages)} pages {pages}\n")
    header = f"{'Méthode':<22}{'Temps (s)':<12}{'Caractères':<12}{'Car. spéciaux':<15}{'Corrompus':<12}{'Similarité':<12}"
    print(header)
    print("-" * len(header))

    for name, fn in methods.items():
        try:
            texts, elapsed = fn(pdf_path, pages)
            total_chars = sum(len(t) for t in texts.values())
            special = sum(count_special_chars(t, special_chars) for t in texts.values())
            corrupted = sum(count_replacement_chars(t) for t in texts.values())
            if name == "PyMuPDF":
                reference = texts
                sim = 1.0
            elif reference and "_all" not in texts:
                sims = [
                    difflib.SequenceMatcher(
                        None,
                        normalize_for_similarity(reference.get(p, "")),
                        normalize_for_similarity(texts.get(p, "")),
                    ).ratio()
                    for p in pages
                ]
                sim = sum(sims) / len(sims) if sims else 0.0
            else:
                sim = float("nan")
            print(f"{name:<22}{elapsed:<12.2f}{total_chars:<12}{special:<15}{corrupted:<12}{sim:<12.3f}")
        except Exception as exc:
            print(f"{name:<22}ÉCHEC : {type(exc).__name__}: {str(exc)[:80]}")

    print(
        "\nSimilarité calculée après normalisation des espaces/sauts de ligne "
        "(compare le contenu, pas la mise en page brute)."
    )


if __name__ == "__main__":
    main()
