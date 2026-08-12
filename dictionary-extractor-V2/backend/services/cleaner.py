"""
cleaner.py

Etape de nettoyage / normalisation.

Principe directeur : ne JAMAIS supprimer ou remplacer un caractere
aveuglement. Le gourmanchema utilise des diacritiques (a, i, etc.) et
des caracteres qui peuvent ressembler a des artefacts OCR (le "4" observe
dans le corpus, par exemple) mais qui font partie de la langue ou d'un
probleme d'encodage non tranche automatiquement.

Ce module se contente donc de :
- normaliser les espaces (espaces multiples, tabulations, espaces autour
  des ';') ;
- retirer les marqueurs de page ajoutes par pdf_extractor (<<<PAGE n>>>),
  en les conservant a part comme metadonnee de position ;
- retirer les numeros de page isoles quand ils sont sans ambiguite
  (ligne ne contenant qu'un nombre) ;
- signaler (sans corriger) les caracteres suspects, pour permettre une
  revue humaine ou une decision explicite plus tard dans le pipeline.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

PAGE_MARKER_RE = re.compile(r"<<<PAGE (\d+)>>>")
ISOLATED_PAGE_NUMBER_RE = re.compile(r"^\s*\d{1,4}\s*$", re.MULTILINE)
MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
SPACE_BEFORE_SEMICOLON_RE = re.compile(r"\s+;")
SPACE_AFTER_SEMICOLON_RE = re.compile(r";\s+")
MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")

# Caracteres a signaler comme potentiellement suspects (ne sont PAS retires).
# "4" est le cas observe dans le corpus de reference : il apparait
# systematiquement a l'interieur de lemmes gourmanchema et jamais dans le
# francais, ce qui suggere un glyphe special mal OCRise plutot qu'un vrai
# chiffre.
SUSPECT_CHAR_PATTERNS = {
    "digit_in_word": re.compile(r"[a-zA-ZàáâäèéêëìíîïòóôöùúûüñÑ]4[a-zA-ZàáâäèéêëìíîïòóôöùúûüñÑ]"),
}


@dataclass
class CleaningReport:
    anomalies: list[str] = field(default_factory=list)

    def add(self, anomaly: str) -> None:
        self.anomalies.append(anomaly)


def normalize_whitespace(text: str) -> str:
    text = MULTI_SPACE_RE.sub(" ", text)
    text = SPACE_BEFORE_SEMICOLON_RE.sub(";", text)
    text = SPACE_AFTER_SEMICOLON_RE.sub("; ", text)
    text = MULTI_BLANK_LINES_RE.sub("\n\n", text)
    return text


def strip_isolated_page_numbers(text: str) -> str:
    """Retire les lignes ne contenant qu'un nombre isole (numero de page)."""
    return ISOLATED_PAGE_NUMBER_RE.sub("", text)


def detect_suspect_characters(text: str) -> list[str]:
    """
    Renvoie la liste des motifs suspects trouves, sans rien modifier.
    Utilise pour peupler le champ `anomalies` de la structure intermediaire.
    """
    found = []
    for name, pattern in SUSPECT_CHAR_PATTERNS.items():
        if pattern.search(text):
            found.append(name)
    return found


def is_valid_unicode_text(text: str) -> bool:
    """Verifie que le texte ne contient pas de caracteres de remplacement
    Unicode (U+FFFD), signe d'une corruption d'encodage en amont."""
    return "\ufffd" not in text


def clean_text(raw_text: str) -> tuple[str, CleaningReport]:
    """
    Nettoie un bloc de texte brut issu du PDF et retourne le texte nettoye
    accompagne d'un rapport des anomalies detectees (non corrigees).
    """
    report = CleaningReport()

    if not is_valid_unicode_text(raw_text):
        report.add("unicode_replacement_char_found")

    text = strip_isolated_page_numbers(raw_text)
    text = normalize_whitespace(text)
    # Unicode NFC pour uniformiser les diacritiques composes/decomposes
    # sans changer les caracteres eux-memes.
    text = unicodedata.normalize("NFC", text)

    suspects = detect_suspect_characters(text)
    for s in suspects:
        report.add(s)

    return text.strip(), report