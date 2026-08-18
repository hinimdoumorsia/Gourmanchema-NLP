"""
pdf_extractor.py
================
Module responsable de :
1. Lire un PDF (natif ou scanné) page par page.
2. Extraire le texte via PyMuPDF -- moteur retenu après benchmark comparatif
   (voir scripts/benchmark_extraction.py) face à pdfplumber, pdftotext et
   Tesseract OCR sur ce corpus précis. PyMuPDF s'est avéré le plus rapide,
   le seul à préserver 100% des diacritiques toniques du Gourmantchéma
   (ŋ, ɲ, ɛ, ɔ, tons...) et le seul à respecter nativement l'ordre de
   lecture en 2 colonnes du dictionnaire source.
3. Basculer en OCR (Tesseract) uniquement en dernier recours, si une page
   contient trop peu de texte natif (page réellement scannée en image).
   Sur le PDF de référence de ce projet, aucune page scannée n'a été
   détectée (1609/1609 pages en texte natif) : l'OCR n'est donc là que
   comme filet de sécurité pour un futur PDF de nature différente.
4. Nettoyer les artefacts OCR/PDF courants.
5. Regrouper le texte nettoyé en "blocs" prêts à être envoyés au LLM.

---------------------------------------------------------------------------
CHANGEMENT MAJEUR PAR RAPPORT À LA V1 -- stratégie de segmentation
---------------------------------------------------------------------------
La v1 découpait le texte en blocs candidats via une heuristique regex
cherchant un mot suivi d'une abréviation grammaticale générique
(n. / v. / adj. / interj. ...). Sur ce dictionnaire précis, les marqueurs
grammaticaux réels sont propres à l'ouvrage (yèli., yènàali., genre:,
Adjectif., interjection., synonyme:, Emprunt:, Pluriel:, Catégorie :...),
si bien que la regex ne matchait quasiment jamais et le pipeline retombait
systématiquement sur un mode de secours "paquets fixes de N lignes", qui
coupe des entrées au hasard (vérifié empiriquement : voir le rapport
d'audit -- une majorité de blocs générés mélangeaient la fin d'une entrée
et le début de la suivante).

Plutôt que de maintenir une regex fragile et spécifique à un seul ouvrage,
la v2 délègue la détection des frontières d'entrées au LLM lui-même (qui
excelle à cette tâche), en lui fournissant des blocs de granularité "page"
(éventuellement plusieurs pages regroupées jusqu'à une taille cible), avec
un court chevauchement contextuel entre blocs pour ne jamais couper une
entrée pile à la frontière. Cette approche :
- élimine la classe de bug la plus grave du pipeline (entrées tronquées) ;
- réduit fortement le nombre d'appels LLM (un bloc = plusieurs pages
  fusionnées jusqu'à ~max_block_chars, au lieu d'un bloc par fragment
  regex) donc réduit coût ET temps de traitement ;
- reste générique : fonctionne quel que soit le vocabulaire grammatical
  employé par le dictionnaire source, sans regex à maintenir.

L'ancienne segmentation par regex (EntrySegmenter) est conservée et
exposée pour les dictionnaires dont le format est réellement homogène et
bien connu (elle réduit encore un peu plus la taille des blocs dans ce
cas), mais n'est plus la stratégie par défaut.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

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
    page_number: int  # première page couverte par ce bloc (traçabilité)
    page_range: Tuple[int, int]  # (première page, dernière page) incluses
    raw_text: str


# ---------------------------------------------------------------------------
# Extraction bas niveau (PyMuPDF + OCR fallback + pdftotext de secours)
# ---------------------------------------------------------------------------
class PDFExtractor:
    def __init__(
        self,
        pdf_path: str | Path,
        ocr_enabled: Optional[bool] = None,
        ocr_lang: Optional[str] = None,
        ocr_dpi: Optional[int] = None,
        ocr_min_chars_threshold: Optional[int] = None,
        secondary_engine_enabled: Optional[bool] = None,
        page_offset: int = 0,
        auto_detect_printed_page: Optional[bool] = None,
    ):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF introuvable: {self.pdf_path}")

        # Décalage ajouté à la numérotation interne du fichier PDF pour
        # obtenir le numéro de page RÉEL dans l'ouvrage d'origine. Ne sert
        # plus que de FILET DE SECOURS : voir auto_detect_printed_page
        # ci-dessous, mécanisme prioritaire et plus fiable.
        self.page_offset = page_offset

        # Si activé (par défaut), tente de lire le numéro de page RÉEL
        # directement imprimé dans le contenu de chaque page (ex: juste
        # après une date d'export en pied/en-tête). Ce numéro survit à
        # n'importe quel découpage du PDF d'origine en extrait autonome,
        # contrairement à la position physique dans le fichier -- il est
        # donc utilisé en priorité sur --page-offset quand il est trouvé.
        self.auto_detect_printed_page = (
            settings.auto_detect_printed_page
            if auto_detect_printed_page is None
            else auto_detect_printed_page
        )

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
        # pdftotext (poppler) sert de second avis uniquement quand PyMuPDF
        # renvoie un texte anormalement pauvre pour une page donnée alors
        # que la page contient bien un flux de texte natif (cas limite
        # rare : polices non standard, PDF généré par un outil atypique).
        self.secondary_engine_enabled = (
            settings.secondary_engine_enabled
            if secondary_engine_enabled is None
            else secondary_engine_enabled
        )
        self._pdftotext_available = self._check_pdftotext_available()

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

    @staticmethod
    def _check_pdftotext_available() -> bool:
        try:
            subprocess.run(
                ["pdftotext", "-v"], capture_output=True, timeout=5, check=False
            )
            return True
        except (FileNotFoundError, OSError):
            return False

    # Numéro de page imprimé dans le contenu même de la page, souvent
    # juste après une date d'export (ex: "16/03/2021\n1234\n"). Format de
    # date volontairement souple (/, . ou - comme séparateur) pour
    # s'adapter à d'autres exports. Vérifié sur l'intégralité du
    # dictionnaire Gourmantchéma (1609/1609 pages) : ce numéro correspond
    # exactement à la position réelle dans l'ouvrage d'origine, et reste
    # lisible même si le PDF a été découpé en un extrait autonome.
    _PRINTED_PAGE_NUMBER_RE = re.compile(
        r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}[ \t]*\n[ \t]*(\d{1,5})[ \t]*\n"
    )

    @classmethod
    def _detect_printed_page_number(cls, text: str) -> Optional[int]:
        """Retourne le numéro de page imprimé dans le contenu de la page,
        s'il est détecté, sinon None (repli sur page_offset attendu)."""
        if not text:
            return None
        match = cls._PRINTED_PAGE_NUMBER_RE.search(text)
        if not match:
            return None
        try:
            return int(match.group(1))
        except ValueError:
            return None

    def _ocr_page(self, page: "fitz.Page") -> str:
        """Rasterise la page et applique Tesseract (dernier recours)."""
        import pytesseract
        from PIL import Image
        import io

        zoom = self.ocr_dpi / 72  # 72 dpi = résolution native de fitz
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img, lang=self.ocr_lang)
        return text

    def _pdftotext_page(self, page_number: int) -> str:
        """Ré-extrait une page unique via pdftotext (poppler), en secours."""
        try:
            result = subprocess.run(
                [
                    "pdftotext", "-f", str(page_number), "-l", str(page_number),
                    "-enc", "UTF-8", str(self.pdf_path), "-",
                ],
                capture_output=True, text=True, timeout=20, check=False,
            )
            return result.stdout or ""
        except (subprocess.SubprocessError, OSError) as exc:
            logger.warning("pdftotext indisponible pour la page %s: %s", page_number, exc)
            return ""

    def extract_pages(
        self, start_page: int = 1, end_page: Optional[int] = None
    ) -> Iterator[PageText]:
        """
        Génère le texte de chaque page.

        Ordre de priorité par page :
        1. Texte natif PyMuPDF (rapide, fidèle -- voir benchmark).
        2. Si le texte natif est trop pauvre (< ocr_min_chars_threshold) ET
           que pdftotext est disponible : seconde tentative via pdftotext
           (moteur différent, peut réussir là où PyMuPDF échoue sur
           certains PDF atypiques, sans le coût ni les pertes de l'OCR).
        3. Si toujours trop pauvre ET OCR activé/disponible : rasterisation
           + Tesseract, en dernier recours seulement (pages réellement
           scannées en image).
        """
        doc = fitz.open(self.pdf_path)
        try:
            total_pages = doc.page_count
            first = max(1, start_page)
            last = min(total_pages, end_page or total_pages)

            for page_index in range(first - 1, last):
                page = doc.load_page(page_index)
                physical_page_number = page_index + 1  # position réelle dans CE fichier
                native_text = page.get_text("text") or ""

                # 0. Priorité à la détection automatique du numéro imprimé
                # dans le contenu de la page (fiable même sur un extrait
                # découpé de l'ouvrage d'origine -- voir docstring de la
                # regex). Repli sur position physique + décalage manuel
                # uniquement si rien n'est détecté.
                detected = (
                    self._detect_printed_page_number(native_text)
                    if self.auto_detect_printed_page
                    else None
                )
                if detected is not None:
                    page_number = detected
                    logger.debug(
                        "Page physique %s: numéro imprimé détecté (%s), "
                        "utilisé comme source_page.", physical_page_number, detected,
                    )
                else:
                    page_number = physical_page_number + self.page_offset
                    if self.auto_detect_printed_page:
                        logger.debug(
                            "Page physique %s: aucun numéro imprimé détecté, "
                            "repli sur position + décalage manuel (%s).",
                            physical_page_number, page_number,
                        )

                used_ocr = False
                text = native_text

                if len(native_text.strip()) < self.ocr_min_chars_threshold:
                    # 2. secours pdftotext -- utilise la position PHYSIQUE dans
                    # le fichier (pdftotext -f/-l ignore tout décalage logique)
                    if self.secondary_engine_enabled and self._pdftotext_available:
                        alt_text = self._pdftotext_page(physical_page_number)
                        if len(alt_text.strip()) > len(text.strip()):
                            logger.info(
                                "Page %s: texte natif pauvre, pdftotext a "
                                "fourni un meilleur résultat.", page_number,
                            )
                            text = alt_text

                    # 3. dernier recours OCR
                    if (
                        len(text.strip()) < self.ocr_min_chars_threshold
                        and self.ocr_enabled
                        and self._ocr_available
                    ):
                        try:
                            text = self._ocr_page(page)
                            used_ocr = True
                        except Exception as exc:  # pragma: no cover
                            logger.error(
                                "Échec OCR page %s: %s. Texte conservé tel quel.",
                                page_number, exc,
                            )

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
    # date isolée type "16/03/2021" (en-tête technique observé sur ce PDF)
    _DATE_LINE_RE = re.compile(r"^\s*\d{1,2}/\d{1,2}/\d{2,4}\s*$", re.MULTILINE)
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
        t = cls._DATE_LINE_RE.sub("", t)
        t = cls._PAGE_NUMBER_RE.sub("", t)
        t = cls._RUNNING_HEADER_RE.sub("", t)
        t = cls._MULTI_SPACE_RE.sub(" ", t)
        t = cls._MULTI_NEWLINE_RE.sub("\n\n", t)
        # trim par ligne
        t = "\n".join(line.strip() for line in t.split("\n"))
        t = cls._MULTI_NEWLINE_RE.sub("\n\n", t)
        return t.strip()


# ---------------------------------------------------------------------------
# Stratégie A (par défaut, v2) : blocs par regroupement de pages + overlap
# ---------------------------------------------------------------------------
class PageBlockBuilder:
    """
    Regroupe les pages nettoyées en blocs de taille cible, en conservant un
    court chevauchement contextuel entre blocs pour ne jamais présenter une
    entrée coupée pile à la frontière sans aucun contexte.

    La détection fine des entrées (où commence/finit chaque mot vedette)
    est laissée au LLM, qui dispose du texte complet de chaque page sans
    fragmentation arbitraire.

    Chaque page est précédée d'un marqueur invisible pour le lecteur final
    (【PAGE_SOURCE=n】) permettant au LLM d'attribuer à CHAQUE entrée sa page
    d'origine exacte (champ `source_page`), y compris quand un bloc
    regroupe plusieurs pages. Sans ce marqueur, toutes les entrées d'un
    bloc multi-pages seraient à tort attribuées à sa première page.
    """

    _OVERLAP_MARKER_START = "[[CONTEXTE_PAGE_PRECEDENTE]]"
    _OVERLAP_MARKER_END = "[[/CONTEXTE_PAGE_PRECEDENTE]]"
    # Marqueur de page explicite inséré devant le texte de chaque page dans
    # un bloc. Permet au LLM d'attribuer un source_page EXACT à chaque
    # entrée (et non plus seulement la première page du bloc) -- voir
    # correction du bug "source_page imprécis sur les blocs multi-pages".
    # Format volontairement improbable dans un texte de dictionnaire réel.
    _PAGE_MARKER_TEMPLATE = "\u3010PAGE_SOURCE={page}\u3011"
    _PAGE_MARKER_RE = re.compile(r"\u3010PAGE_SOURCE=(\d+)\u3011")

    @classmethod
    def _page_marker(cls, page_number: int) -> str:
        return cls._PAGE_MARKER_TEMPLATE.format(page=page_number)

    def __init__(
        self,
        target_block_chars: int = 3500,
        max_block_chars: int = 6000,
        overlap_chars: int = 300,
    ):
        self.target_block_chars = target_block_chars
        self.max_block_chars = max_block_chars
        self.overlap_chars = overlap_chars

    def build_blocks(self, pages: List[PageText]) -> List[LexicalBlock]:
        blocks: List[LexicalBlock] = []
        current_pages: List[PageText] = []
        current_len = 0
        block_index = 0
        prev_tail = ""  # fin du dernier bloc précédent, pour chevauchement
        prev_tail_page: Optional[int] = None  # page d'origine de ce chevauchement

        def flush():
            nonlocal current_pages, current_len, block_index, prev_tail, prev_tail_page
            if not current_pages:
                return
            marked_parts = [
                f"{self._page_marker(p.page_number)}\n{p.text}"
                for p in current_pages
                if p.text.strip()
            ]
            body = "\n\n".join(marked_parts)
            if not body.strip():
                current_pages = []
                current_len = 0
                return
            first_page = current_pages[0].page_number
            last_page = current_pages[-1].page_number

            full_text = body
            if prev_tail:
                full_text = (
                    f"{self._OVERLAP_MARKER_START}\n"
                    f"{self._page_marker(prev_tail_page)}\n{prev_tail}\n"
                    f"{self._OVERLAP_MARKER_END}\n\n{body}"
                )

            block_index += 1
            blocks.append(
                LexicalBlock(
                    block_id=f"p{first_page:04d}-p{last_page:04d}",
                    page_number=first_page,
                    page_range=(first_page, last_page),
                    raw_text=full_text,
                )
            )
            # Le chevauchement suivant est extrait de 'body' (donc peut
            # contenir un marqueur intermédiaire si le bloc couvrait
            # plusieurs pages) ; on retient explicitement la DERNIÈRE page
            # du bloc comme référence par défaut du chevauchement, plus
            # fiable qu'une coupe de caractères qui pourrait tomber pile
            # sur un marqueur.
            prev_tail = body[-self.overlap_chars:] if self.overlap_chars else ""
            prev_tail_page = last_page
            current_pages = []
            current_len = 0

        for page in pages:
            if not page.text.strip():
                continue
            page_len = len(page.text)
            if current_len + page_len > self.max_block_chars and current_pages:
                flush()
            current_pages.append(page)
            current_len += page_len
            if current_len >= self.target_block_chars:
                flush()
        flush()
        return blocks


# ---------------------------------------------------------------------------
# Stratégie B (héritée, optionnelle) : découpage fin par regex
# ---------------------------------------------------------------------------
class EntrySegmenter:
    """
    Découpe un texte de page en blocs candidats via une heuristique regex.

    Conservée pour les dictionnaires au format homogène et connu (où
    l'abréviation grammaticale est prévisible), mais N'EST PLUS LA
    STRATÉGIE PAR DÉFAUT (voir docstring du module). À utiliser via
    `--segmentation regex` en ligne de commande, en adaptant si besoin
    `_ENTRY_START_RE` au vocabulaire grammatical réel de l'ouvrage cible.
    """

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
            boundaries = [m.start() for m in matches] + [len(text)]
            for i in range(len(matches)):
                chunk = text[boundaries[i]: boundaries[i + 1]].strip()
                if not chunk:
                    continue
                blocks.append(self._make_block(page_text.page_number, i, chunk))
        else:
            lines = [l for l in text.split("\n") if l.strip()]
            for i in range(0, len(lines), self.fallback_lines_per_block):
                chunk = "\n".join(lines[i: i + self.fallback_lines_per_block]).strip()
                if chunk:
                    blocks.append(
                        self._make_block(page_text.page_number, i // self.fallback_lines_per_block, chunk)
                    )

        final_blocks: List[LexicalBlock] = []
        for b in blocks:
            if len(b.raw_text) <= self.max_block_chars:
                final_blocks.append(b)
            else:
                final_blocks.extend(self._split_long_block(b))
        return final_blocks

    def _make_block(self, page_number: int, local_index: int, chunk: str) -> LexicalBlock:
        block_id = f"p{page_number:04d}-b{local_index:03d}"
        return LexicalBlock(
            block_id=block_id, page_number=page_number,
            page_range=(page_number, page_number), raw_text=chunk,
        )

    def _split_long_block(self, block: LexicalBlock) -> List[LexicalBlock]:
        text = block.raw_text
        parts = [text[i: i + self.max_block_chars] for i in range(0, len(text), self.max_block_chars)]
        return [
            LexicalBlock(
                block_id=f"{block.block_id}-{j}",
                page_number=block.page_number,
                page_range=block.page_range,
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
    segmentation: str = "pages",
    page_offset: int = 0,
    auto_detect_printed_page: Optional[bool] = None,
) -> List[LexicalBlock]:
    """
    Pipeline complet: PDF -> pages -> nettoyage -> blocs.

    segmentation:
      - "pages" (défaut) : regroupement par pages avec chevauchement
        contextuel (PageBlockBuilder). Recommandé dans la quasi-totalité
        des cas -- robuste à n'importe quel vocabulaire grammatical.
      - "regex" : ancienne heuristique par motif grammatical
        (EntrySegmenter), à réserver aux dictionnaires au format connu et
        homogène, ou pour réduire encore la taille des blocs après
        validation manuelle de sa pertinence sur un échantillon.

    page_offset : décalage de secours, utilisé UNIQUEMENT sur les pages où
      auto_detect_printed_page échoue à trouver un numéro imprimé (voir
      ci-dessous). Inutile sur le dictionnaire Gourmantchéma de référence
      (numéro toujours détecté), utile pour un futur PDF sans cette
      convention d'export.

    auto_detect_printed_page : si True (défaut), lit le numéro de page
      RÉEL directement imprimé dans le contenu de chaque page (ex: juste
      après une date d'export). Ce numéro survit à n'importe quel
      découpage du PDF d'origine en extrait autonome -- contrairement à
      la position physique dans le fichier -- donc utilisé en priorité
      sur page_offset dès qu'il est trouvé.
    """
    extractor = PDFExtractor(
        pdf_path, page_offset=page_offset, auto_detect_printed_page=auto_detect_printed_page
    )

    cleaned_pages: List[PageText] = []
    n_ocr = 0
    for page in extractor.extract_pages(start_page=start_page, end_page=end_page):
        cleaned = TextCleaner.clean(page.text)
        cleaned_pages.append(PageText(page.page_number, cleaned, page.used_ocr))
        if page.used_ocr:
            n_ocr += 1

    if n_ocr:
        logger.info("%d page(s) sur %d traitée(s) via OCR (dernier recours).", n_ocr, len(cleaned_pages))

    if segmentation == "regex":
        segmenter = EntrySegmenter()
        all_blocks: List[LexicalBlock] = []
        for page in cleaned_pages:
            blocks = segmenter.segment_page(page)
            all_blocks.extend(blocks)
            logger.debug("Page %s: %d bloc(s) extrait(s).", page.page_number, len(blocks))
    else:
        builder = PageBlockBuilder()
        all_blocks = builder.build_blocks(cleaned_pages)

    logger.info(
        "Extraction terminée: %d blocs candidats (stratégie=%s, %d pages).",
        len(all_blocks), segmentation, len(cleaned_pages),
    )
    return all_blocks
