"""
column_extractor.py
====================
Extracteur PDF "conscient des colonnes", pensé comme un COMPLEMENT à
pdf_extractor.py (ne remplace rien, ne le modifie pas).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import fitz  # PyMuPDF

try:
    from config import settings
except ImportError:  # permet de tester ce module isolément
    class _FallbackSettings:
        ocr_enabled = True
        ocr_lang = "fra"
        ocr_dpi = 300
        ocr_min_chars_threshold = 40
    settings = _FallbackSettings()

# On réutilise les mêmes structures que pdf_extractor.py pour rester
# compatible avec TextCleaner / EntrySegmenter en aval.
from pdf_extractor import PageText  # noqa: E402

logger = logging.getLogger("column_extractor")


# ---------------------------------------------------------------------------
# Détection de la ligne de séparation des colonnes
# ---------------------------------------------------------------------------
def detect_column_separator_x(
    page: "fitz.Page",
    min_height_ratio: float = 0.5,
    max_width_pt: float = 3.0,
) -> Optional[float]:
    page_height = page.rect.height
    best: Optional[Tuple[float, float]] = None  # (x, height)

    for d in page.get_drawings():
        rect = d.get("rect")
        if rect is None:
            continue
        width = rect.width
        height = rect.height
        if width <= max_width_pt and height >= page_height * min_height_ratio:
            x_center = (rect.x0 + rect.x1) / 2
            if best is None or height > best[1]:
                best = (x_center, height)

    return best[0] if best else None


def _estimate_separator_from_blocks(blocks: list, page_width: float) -> float:
    xs = sorted(b["bbox"][0] for b in blocks if "lines" in b)
    if not xs:
        return page_width / 2
    mid = page_width / 2
    left_xs = [x for x in xs if x < mid]
    right_xs = [x for x in xs if x >= mid]
    if left_xs and right_xs:
        return (max(left_xs) + min(right_xs)) / 2
    return mid


# ---------------------------------------------------------------------------
# Classement des blocs
# ---------------------------------------------------------------------------
@dataclass
class _ClassifiedBlock:
    bbox: Tuple[float, float, float, float]
    text: str
    role: str  # "header" | "footer" | "left" | "right" | "straddle"


def _block_text(block: dict) -> str:
    lines = []
    for line in block.get("lines", []):
        spans = "".join(span["text"] for span in line.get("spans", []))
        lines.append(spans)
    return "\n".join(lines).strip()


def classify_blocks(
    page: "fitz.Page",
    sep_x: float,
    header_margin_pt: float = 60.0,
    footer_margin_pt: float = 60.0,
    straddle_tolerance_pt: float = 12.0,
) -> List[_ClassifiedBlock]:
    page_height = page.rect.height
    d = page.get_text("dict")
    classified: List[_ClassifiedBlock] = []

    for b in d["blocks"]:
        if "lines" not in b:
            continue  # image, etc.
        text = _block_text(b)
        if not text:
            continue
        x0, y0, x1, y1 = b["bbox"]

        if y1 <= header_margin_pt:
            role = "header"
        elif y0 >= page_height - footer_margin_pt:
            role = "footer"
        elif x1 <= sep_x + straddle_tolerance_pt:
            role = "left"
        elif x0 >= sep_x - straddle_tolerance_pt:
            role = "right"
        else:
            role = "straddle"

        classified.append(_ClassifiedBlock(bbox=(x0, y0, x1, y1), text=text, role=role))

    return classified


def _order_page_text(
    classified: List[_ClassifiedBlock], include_header_footer: bool = False
) -> str:
    """
    Reconstruit le texte de la page dans l'ordre de lecture réel.

    IMPORTANT : par défaut, header et footer sont EXCLUS du texte
    reconstruit (include_header_footer=False). Ce sont des blocs de pur
    bruit de mise en page (mot-vedette de rappel, date, numéro de page)
    qui ne portent aucune information lexicographique. Les laisser dans
    le flux de texte est dangereux : EntrySegmenter ne détecte les
    limites d'entrées que via le motif "mot + catégorie grammaticale"
    (_ENTRY_START_RE), donc tout texte de footer situé après la dernière
    entrée détectée sur la page est mécaniquement rattaché (concaténé) au
    bloc lexical précédent, contaminant l'entrée. C'est le cas par
    exemple d'un footer "16/03/2021" placé après le dernier bloc de la
    colonne de droite : sans ce filtrage, il finit collé à la fin de la
    dernière entrée de la page.
    """
    header = sorted([c for c in classified if c.role == "header"], key=lambda c: c.bbox[1])
    footer = sorted([c for c in classified if c.role == "footer"], key=lambda c: c.bbox[1])
    left = sorted([c for c in classified if c.role == "left"], key=lambda c: c.bbox[1])
    right = sorted([c for c in classified if c.role == "right"], key=lambda c: c.bbox[1])
    straddle = sorted([c for c in classified if c.role == "straddle"], key=lambda c: c.bbox[1])

    left_texts = [c.text for c in left]
    for s in reversed(straddle):
        insert_at = 0
        for i, c in enumerate(left):
            if c.bbox[1] >= s.bbox[1]:
                insert_at = i
                break
        else:
            insert_at = len(left)
        left_texts.insert(insert_at, s.text)

    parts = list(left_texts) + [c.text for c in right]
    if include_header_footer:
        parts = [c.text for c in header] + parts + [c.text for c in footer]

    return "\n\n".join(p for p in parts if p)


# ---------------------------------------------------------------------------
# OCR par colonne (pages scannées)
# ---------------------------------------------------------------------------
def _ocr_column(page: "fitz.Page", clip: "fitz.Rect", dpi: int, lang: str) -> str:
    import pytesseract
    from PIL import Image
    import io

    zoom = dpi / 72
    matrix = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=matrix, clip=clip)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(img, lang=lang)


def _ocr_page_two_columns(page: "fitz.Page", sep_x: float, dpi: int, lang: str) -> str:
    r = page.rect
    left_clip = fitz.Rect(r.x0, r.y0, sep_x, r.y1)
    right_clip = fitz.Rect(sep_x, r.y0, r.x1, r.y1)
    left_text = _ocr_column(page, left_clip, dpi, lang)
    right_text = _ocr_column(page, right_clip, dpi, lang)
    return f"{left_text}\n\n{right_text}"


# ---------------------------------------------------------------------------
# API haut niveau : drop-in pour PDFExtractor.extract_pages()
# ---------------------------------------------------------------------------
class TwoColumnPDFExtractor:
    def __init__(
        self,
        pdf_path: str | Path,
        ocr_enabled: Optional[bool] = None,
        ocr_lang: Optional[str] = None,
        ocr_dpi: Optional[int] = None,
        ocr_min_chars_threshold: Optional[int] = None,
        header_margin_pt: float = 60.0,
        footer_margin_pt: float = 60.0,
    ):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF introuvable: {self.pdf_path}")

        self.ocr_enabled = settings.ocr_enabled if ocr_enabled is None else ocr_enabled
        self.ocr_lang = ocr_lang or settings.ocr_lang
        self.ocr_dpi = ocr_dpi or settings.ocr_dpi
        self.ocr_min_chars_threshold = (
            ocr_min_chars_threshold
            if ocr_min_chars_threshold is not None
            else settings.ocr_min_chars_threshold
        )
        self.header_margin_pt = header_margin_pt
        self.footer_margin_pt = footer_margin_pt
        self._ocr_available = self._check_ocr_available() if self.ocr_enabled else False

    @staticmethod
    def _check_ocr_available() -> bool:
        try:
            import pytesseract
            pytesseract.get_tesseract_version()
            return True
        except Exception:
            return False

    def extract_pages(
        self, start_page: int = 1, end_page: Optional[int] = None
    ) -> Iterator[PageText]:
        doc = fitz.open(self.pdf_path)
        try:
            total_pages = doc.page_count
            first = max(1, start_page)
            last = min(total_pages, end_page or total_pages)

            for page_index in range(first - 1, last):
                page = doc.load_page(page_index)
                page_number = page_index + 1

                sep_x = detect_column_separator_x(page)
                native_text = page.get_text("text") or ""
                used_ocr = False

                if len(native_text.strip()) < self.ocr_min_chars_threshold:
                    if self.ocr_enabled and self._ocr_available:
                        if sep_x is None:
                            sep_x = page.rect.width / 2
                        try:
                            text = _ocr_page_two_columns(
                                page, sep_x, self.ocr_dpi, self.ocr_lang
                            )
                            used_ocr = True
                        except Exception as exc:  # pragma: no cover
                            logger.error(
                                "Échec OCR (2 colonnes) page %s: %s.", page_number, exc
                            )
                            text = native_text
                    else:
                        text = native_text
                else:
                    if sep_x is None:
                        d = page.get_text("dict")
                        sep_x = _estimate_separator_from_blocks(
                            d["blocks"], page.rect.width
                        )
                    classified = classify_blocks(
                        page,
                        sep_x,
                        header_margin_pt=self.header_margin_pt,
                        footer_margin_pt=self.footer_margin_pt,
                    )
                    text = _order_page_text(classified)

                yield PageText(page_number=page_number, text=text, used_ocr=used_ocr)
        finally:
            doc.close()


# ---------------------------------------------------------------------------
# Pipeline complet équivalent à extract_lexical_blocks(), mais 2-colonnes
# ---------------------------------------------------------------------------
def extract_lexical_blocks_two_column(
    pdf_path: str | Path,
    start_page: int = 1,
    end_page: Optional[int] = None,
):
    from pdf_extractor import TextCleaner, EntrySegmenter

    extractor = TwoColumnPDFExtractor(pdf_path)
    segmenter = EntrySegmenter()

    all_blocks = []
    for page in extractor.extract_pages(start_page=start_page, end_page=end_page):
        cleaned = TextCleaner.clean(page.text)
        page_clean = PageText(page.page_number, cleaned, page.used_ocr)
        blocks = segmenter.segment_page(page_clean)
        all_blocks.extend(blocks)
        logger.debug(
            "Page %s: %d bloc(s) extrait(s) (ocr=%s, sep_detectee=%s)",
            page.page_number,
            len(blocks),
            page.used_ocr,
            True,
        )
    logger.info("Extraction (2 colonnes) terminée: %d blocs candidats.", len(all_blocks))
    return all_blocks