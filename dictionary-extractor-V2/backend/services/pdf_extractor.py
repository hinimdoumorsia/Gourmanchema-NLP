"""
pdf_extractor.py

Etape 1 du pipeline : analyse et extraction brute du PDF.

Responsabilites :
- Detecter, page par page, si le texte natif est exploitable ou si une page
  necessite l'OCR (page scannee / peu ou pas de texte).
- Extraire le texte natif via PyMuPDF (fitz).
- Fournir une architecture ouverte pour brancher un moteur OCR (Tesseract ou
  autre) sur les pages qui en ont besoin, sans modifier l'appelant.

Ce module NE fait PAS de nettoyage linguistique ni de segmentation : il ne
fait que produire du texte brut, page par page, avec des metadonnees sur la
maniere dont il a ete obtenu.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, Protocol


class PageSource(str, Enum):
    NATIVE = "native"       # texte natif PDF exploitable
    OCR = "ocr"              # texte obtenu via OCR
    EMPTY = "empty"          # aucun texte exploitable trouve


@dataclass
class PageResult:
    page_number: int  # 1-indexed
    text: str
    source: PageSource
    char_count: int = 0
    native_char_count: int = 0  # ce que PyMuPDF a trouve avant tout OCR

    def __post_init__(self) -> None:
        self.char_count = len(self.text)


@dataclass
class PDFAnalysis:
    file_path: str
    total_pages: int
    native_text_pages: int
    ocr_pages: int
    empty_pages: int
    pages: list[PageResult] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        """Concatene tout le texte avec des marqueurs de page pour tracabilite."""
        parts = []
        for p in self.pages:
            parts.append(f"\n\n<<<PAGE {p.page_number}>>>\n\n{p.text}")
        return "".join(parts)


class OCREngine(Protocol):
    """Interface commune pour brancher n'importe quel moteur OCR."""

    def ocr_page_image(self, image_bytes: bytes) -> str:
        ...


class TesseractOCREngine:
    """
    Implementation OCR par defaut, basee sur Tesseract via pytesseract.

    Ce module ne l'importe que si necessaire (import paresseux) pour ne pas
    imposer la dependance a ceux qui n'ont que des PDF texte natif.
    """

    def __init__(self, lang: str = "fra") -> None:
        self.lang = lang

    def ocr_page_image(self, image_bytes: bytes) -> str:
        try:
            import io

            import pytesseract
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError(
                "pytesseract et Pillow sont requis pour l'OCR. "
                "Installez-les avec: pip install pytesseract pillow"
            ) from exc

        image = Image.open(io.BytesIO(image_bytes))
        return pytesseract.image_to_string(image, lang=self.lang)


class PDFExtractor:
    """
    Analyse un PDF et extrait son texte, page par page, en decidant
    automatiquement quelles pages necessitent l'OCR.

    Seuil de decision : une page est consideree "pauvre en texte" si son
    nombre de caracteres natifs est en dessous de `min_chars_per_page`,
    ce qui declenche l'OCR (si un moteur OCR est fourni).
    """

    def __init__(
        self,
        min_chars_per_page: int = 20,
        ocr_engine: Optional[OCREngine] = None,
        ocr_dpi: int = 300,
    ) -> None:
        self.min_chars_per_page = min_chars_per_page
        self.ocr_engine = ocr_engine
        self.ocr_dpi = ocr_dpi

    def analyze(self, pdf_path: str | Path) -> PDFAnalysis:
        try:
            import fitz  # PyMuPDF
        except ImportError as exc:
            raise RuntimeError(
                "PyMuPDF est requis. Installez-le avec: pip install pymupdf"
            ) from exc

        pdf_path = str(pdf_path)
        doc = fitz.open(pdf_path)

        pages: list[PageResult] = []
        native_count = 0
        ocr_count = 0
        empty_count = 0

        try:
            for i, page in enumerate(doc, start=1):
                native_text = page.get_text("text") or ""
                native_len = len(native_text.strip())

                if native_len >= self.min_chars_per_page:
                    pages.append(
                        PageResult(
                            page_number=i,
                            text=native_text,
                            source=PageSource.NATIVE,
                            native_char_count=native_len,
                        )
                    )
                    native_count += 1
                    continue

                # Page pauvre en texte natif -> tentative OCR si un moteur
                # est configure, sinon on garde ce qu'on a (potentiellement
                # vide) et on le signale.
                if self.ocr_engine is not None:
                    pix = page.get_pixmap(dpi=self.ocr_dpi)
                    image_bytes = pix.tobytes("png")
                    ocr_text = self.ocr_engine.ocr_page_image(image_bytes)
                    if len(ocr_text.strip()) > 0:
                        pages.append(
                            PageResult(
                                page_number=i,
                                text=ocr_text,
                                source=PageSource.OCR,
                                native_char_count=native_len,
                            )
                        )
                        ocr_count += 1
                        continue

                pages.append(
                    PageResult(
                        page_number=i,
                        text=native_text,
                        source=PageSource.EMPTY,
                        native_char_count=native_len,
                    )
                )
                empty_count += 1
        finally:
            doc.close()

        return PDFAnalysis(
            file_path=pdf_path,
            total_pages=len(pages),
            native_text_pages=native_count,
            ocr_pages=ocr_count,
            empty_pages=empty_count,
            pages=pages,
        )


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python pdf_extractor.py <chemin_pdf>")
        sys.exit(1)

    extractor = PDFExtractor(ocr_engine=TesseractOCREngine())
    analysis = extractor.analyze(sys.argv[1])
    print(f"Pages totales     : {analysis.total_pages}")
    print(f"Pages texte natif : {analysis.native_text_pages}")
    print(f"Pages OCR         : {analysis.ocr_pages}")
    print(f"Pages vides       : {analysis.empty_pages}")