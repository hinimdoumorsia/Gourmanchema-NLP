"""
pdf_extractor.py
================
Module responsable de :
1. Lire un PDF (natif ou scanné) page par page.
2. Extraire le texte via PyMuPDF (rapide) et basculer en OCR
   (Tesseract via pytesseract) quand une page contient trop peu de texte
   natif (typiquement les pages scannées en image).
3. Nettoyer les artefacts OCR courants (césures, espaces multiples,
   caractères de contrôle, numéros de page isolés, etc.)
4. Découper le texte en "blocs d'entrée lexicale" candidats, prêts à être
   envoyés au module LLM pour structuration.

Le découpage en entrées lexicales est heuristique (un dictionnaire n'a pas
de format strictement homogène), et volontairement permissif : mieux vaut
envoyer un bloc un peu trop large au LLM (qui saura le structurer) que de
couper une entrée en deux.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional

import fitz  # PyMuPDF

from config import settings

logger = logging.getLogger("pdf_extractor")


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------
@dataclass
class PageText:
    page_number: int  # 1-indexé, correspond à source_page dans le dataset
    text: str
    used_ocr: bool


@dataclass
class LexicalBlock:
    """Un bloc de texte brut, candidat à contenir une ou plusieurs entrées."""

    block_id: str
    page_number: int
    raw_text: str


# ---------------------------------------------------------------------------
# Extraction bas niveau (PyMuPDF + OCR fallback)
# ---------------------------------------------------------------------------
class PDFExtractor:
    def __init__(
        self,
        pdf_path: str | Path,
        ocr_enabled: Optional[bool] = None,
        ocr_lang: Optional[str] = None,
        ocr_dpi: Optional[int] = None,
        ocr_min_chars_threshold: Optional[int] = None,
    ):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF introuvable: {self.pdf_path}")

        self.ocr_enabled = (
            settings.ocr_enabled if ocr_enabled is None else ocr_enabled
        )
        self.ocr_lang = ocr_lang or settings.ocr_lang
        self.ocr_dpi = ocr_dpi or settings.ocr_dpi
        self.ocr_min_chars_threshold = (
            ocr_min_chars_threshold
            if ocr_min_chars_threshold is not None
            else settings.ocr_min_chars_threshold
        )

        self._ocr_available = self._check_ocr_available() if self.ocr_enabled else False
        if self.ocr_enabled and not self._ocr_available:
            logger.warning(
                "OCR demandé mais pytesseract/Tesseract indisponible. "
                "Les pages scannées pauvres en texte natif seront ignorées "
                "ou renvoyées telles quelles."
            )

    @staticmethod
    def _check_ocr_available() -> bool:
        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401

            pytesseract.get_tesseract_version()
            return True
        except Exception:
            return False

    def _ocr_page(self, page: "fitz.Page") -> str:
        """Rasterise la page et applique Tesseract."""
        import pytesseract
        from PIL import Image
        import io

        zoom = self.ocr_dpi / 72  # 72 dpi = résolution native de fitz
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img, lang=self.ocr_lang)
        return text

    def extract_pages(
        self, start_page: int = 1, end_page: Optional[int] = None
    ) -> Iterator[PageText]:
        """
        Génère le texte de chaque page, en basculant automatiquement en OCR
        si la page contient moins de `ocr_min_chars_threshold` caractères
        de texte natif.
        """
        doc = fitz.open(self.pdf_path)
        try:
            total_pages = doc.page_count
            first = max(1, start_page)
            last = min(total_pages, end_page or total_pages)

            for page_index in range(first - 1, last):
                page = doc.load_page(page_index)
                page_number = page_index + 1
                native_text = page.get_text("text") or ""

                used_ocr = False
                text = native_text
                if (
                    len(native_text.strip()) < self.ocr_min_chars_threshold
                    and self.ocr_enabled
                    and self._ocr_available
                ):
                    try:
                        text = self._ocr_page(page)
                        used_ocr = True
                    except Exception as exc:  # pragma: no cover
                        logger.error(
                            "Échec OCR page %s: %s. Texte natif conservé.",
                            page_number,
                            exc,
                        )
                        text = native_text

                yield PageText(page_number=page_number, text=text, used_ocr=used_ocr)
        finally:
            doc.close()


# ---------------------------------------------------------------------------
# Nettoyage du texte
# ---------------------------------------------------------------------------
class TextCleaner:
    """Nettoyage des artefacts OCR / PDF les plus fréquents."""

    # numéro de page isolé sur sa propre ligne, ex: "42" ou "- 42 -"
    _PAGE_NUMBER_RE = re.compile(r"^\s*[-–—]?\s*\d{1,4}\s*[-–—]?\s*$", re.MULTILINE)
    # césure en fin de ligne : "diction-\nnaire" -> "dictionnaire"
    _HYPHEN_BREAK_RE = re.compile(r"(\w)-\s*\n\s*(\w)")
    # espaces multiples
    _MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
    # sauts de ligne multiples
    _MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
    # caractères de contrôle non imprimables (hors \n \t)
    _CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
    # en-têtes/pieds de page répétitifs typiques (à adapter par dictionnaire)
    _RUNNING_HEADER_RE = re.compile(
        r"^\s*(dictionnaire|lexique)\s+gourmantch[ée]ma.*$",
        re.IGNORECASE | re.MULTILINE,
    )

    @classmethod
    def clean(cls, text: str) -> str:
        if not text:
            return ""
        t = text
        t = cls._CONTROL_CHARS_RE.sub("", t)
        t = cls._HYPHEN_BREAK_RE.sub(r"\1\2", t)
        t = cls._PAGE_NUMBER_RE.sub("", t)
        t = cls._RUNNING_HEADER_RE.sub("", t)
        t = cls._MULTI_SPACE_RE.sub(" ", t)
        t = cls._MULTI_NEWLINE_RE.sub("\n\n", t)
        # trim par ligne
        t = "\n".join(line.strip() for line in t.split("\n"))
        t = cls._MULTI_NEWLINE_RE.sub("\n\n", t)
        return t.strip()


# ---------------------------------------------------------------------------
# Découpage en blocs d'entrées lexicales
# ---------------------------------------------------------------------------
class EntrySegmenter:
    """
    Découpe un texte de page (ou de plusieurs pages concaténées) en blocs
    candidats à être une entrée de dictionnaire.

    Heuristique : une nouvelle entrée démarre typiquement par un mot en
    gras/isolé suivi d'une catégorie grammaticale abrégée (n., v., adj. ...).
    Comme le style OCR ne préserve pas le gras, on se base sur un ensemble
    de règles de motifs + longueur, avec un mode de secours par
    "regroupement de N lignes" si aucune structure n'est détectée.
    """

    # mot en début de ligne suivi d'une abréviation grammaticale courante
    _ENTRY_START_RE = re.compile(
        r"^(?P<lemma>[A-Za-zÀ-ÿ'’ʼŋɲɛɔ̀́̃]{2,})\s*"
        r"(?P<pos>\(?n\.?|v\.?|adj\.?|adv\.?|pron\.?|interj\.?|conj\.?)\b",
        re.MULTILINE,
    )

    def __init__(self, max_block_chars: int = 1200, fallback_lines_per_block: int = 8):
        self.max_block_chars = max_block_chars
        self.fallback_lines_per_block = fallback_lines_per_block

    def segment_page(self, page_text: PageText) -> List[LexicalBlock]:
        text = page_text.text
        if not text.strip():
            return []

        matches = list(self._ENTRY_START_RE.finditer(text))
        blocks: List[LexicalBlock] = []

        if len(matches) >= 2:
            # découpage structuré : chaque match démarre une nouvelle entrée
            boundaries = [m.start() for m in matches] + [len(text)]
            for i in range(len(matches)):
                chunk = text[boundaries[i] : boundaries[i + 1]].strip()
                if not chunk:
                    continue
                blocks.append(self._make_block(page_text.page_number, i, chunk))
        else:
            # mode de secours : regroupement par paquets de lignes
            lines = [l for l in text.split("\n") if l.strip()]
            for i in range(0, len(lines), self.fallback_lines_per_block):
                chunk = "\n".join(lines[i : i + self.fallback_lines_per_block]).strip()
                if chunk:
                    blocks.append(
                        self._make_block(page_text.page_number, i // self.fallback_lines_per_block, chunk)
                    )

        # sécurité : si un bloc est trop long, on le retaille
        final_blocks: List[LexicalBlock] = []
        for b in blocks:
            if len(b.raw_text) <= self.max_block_chars:
                final_blocks.append(b)
            else:
                final_blocks.extend(self._split_long_block(b))
        return final_blocks

    def _make_block(self, page_number: int, local_index: int, chunk: str) -> LexicalBlock:
        block_id = f"p{page_number:04d}-b{local_index:03d}"
        return LexicalBlock(block_id=block_id, page_number=page_number, raw_text=chunk)

    def _split_long_block(self, block: LexicalBlock) -> List[LexicalBlock]:
        text = block.raw_text
        parts = []
        for i in range(0, len(text), self.max_block_chars):
            parts.append(text[i : i + self.max_block_chars])
        return [
            LexicalBlock(
                block_id=f"{block.block_id}-{j}",
                page_number=block.page_number,
                raw_text=p,
            )
            for j, p in enumerate(parts)
        ]


# ---------------------------------------------------------------------------
# API haut niveau
# ---------------------------------------------------------------------------
def extract_lexical_blocks(
    pdf_path: str | Path,
    start_page: int = 1,
    end_page: Optional[int] = None,
) -> List[LexicalBlock]:
    """Pipeline complet: PDF -> pages -> nettoyage -> blocs d'entrées."""
    extractor = PDFExtractor(pdf_path)
    segmenter = EntrySegmenter()

    all_blocks: List[LexicalBlock] = []
    for page in extractor.extract_pages(start_page=start_page, end_page=end_page):
        cleaned = TextCleaner.clean(page.text)
        page_clean = PageText(page.page_number, cleaned, page.used_ocr)
        blocks = segmenter.segment_page(page_clean)
        all_blocks.extend(blocks)
        logger.debug(
            "Page %s: %d bloc(s) extrait(s) (ocr=%s)",
            page.page_number,
            len(blocks),
            page.used_ocr,
        )
    logger.info("Extraction terminée: %d blocs candidats.", len(all_blocks))
    return all_blocks
