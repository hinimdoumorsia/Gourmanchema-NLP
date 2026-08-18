"""
config.py
=========
Configuration centralisée du pipeline d'extraction lexicale.
Toutes les valeurs sensibles / variables d'environnement sont lues ici,
et nulle part ailleurs dans le code, afin de garder une seule source de vérité.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Charge le fichier .env s'il existe (ne fait rien en production si les
# variables sont déjà injectées par l'environnement / le conteneur).
load_dotenv()

# ---------------------------------------------------------------------------
# Chemins du projet
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
LOG_DIR = BASE_DIR / "logs"
CACHE_DIR = BASE_DIR / "cache"

for _d in (DATA_DIR, OUTPUT_DIR, LOG_DIR, CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _get_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    try:
        return float(val)
    except ValueError:
        return default


@dataclass
class LLMProviderConfig:
    """Configuration d'un fournisseur LLM particulier."""

    name: str
    api_key: Optional[str]
    model: str
    base_url: Optional[str] = None
    max_tokens: int = 2000
    temperature: float = 0.0
    timeout: int = 60

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)


@dataclass
class Settings:
    # -- Fournisseur LLM par défaut ------------------------------------
    default_provider: str = field(
        default_factory=lambda: os.getenv("DEFAULT_LLM_PROVIDER", "anthropic")
    )

    # -- Anthropic (Claude) ----------------------------------------------
    anthropic: LLMProviderConfig = field(
        default_factory=lambda: LLMProviderConfig(
            name="anthropic",
            api_key=os.getenv("ANTHROPIC_API_KEY"),
            model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
            max_tokens=_get_int("ANTHROPIC_MAX_TOKENS", 4000),
            temperature=_get_float("ANTHROPIC_TEMPERATURE", 0.0),
            timeout=_get_int("ANTHROPIC_TIMEOUT", 60),
        )
    )

    # -- Groq --------------------------------------------------------------
    groq: LLMProviderConfig = field(
        default_factory=lambda: LLMProviderConfig(
            name="groq",
            api_key=os.getenv("GROQ_API_KEY"),
            model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
            max_tokens=_get_int("GROQ_MAX_TOKENS", 4000),
            temperature=_get_float("GROQ_TEMPERATURE", 0.0),
            timeout=_get_int("GROQ_TIMEOUT", 60),
        )
    )

    # -- Gemini --------------------------------------------------------------
    gemini: LLMProviderConfig = field(
        default_factory=lambda: LLMProviderConfig(
            name="gemini",
            api_key=os.getenv("GEMINI_API_KEY"),
            model=os.getenv("GEMINI_MODEL", "gemini-1.5-pro"),
            max_tokens=_get_int("GEMINI_MAX_TOKENS", 4000),
            temperature=_get_float("GEMINI_TEMPERATURE", 0.0),
            timeout=_get_int("GEMINI_TIMEOUT", 60),
        )
    )

    # -- OCR ----------------------------------------------------------------
    ocr_enabled: bool = field(default_factory=lambda: _get_bool("OCR_ENABLED", True))
    ocr_lang: str = field(default_factory=lambda: os.getenv("OCR_LANG", "fra+eng"))
    ocr_dpi: int = field(default_factory=lambda: _get_int("OCR_DPI", 300))
    # seuil (en caractères) en dessous duquel on considère qu'une page
    # nécessite un passage OCR (texte natif trop pauvre / absent)
    ocr_min_chars_threshold: int = field(
        default_factory=lambda: _get_int("OCR_MIN_CHARS_THRESHOLD", 40)
    )

    # -- Layout / Extraction PDF --------------------------------------------
    # Mode de layout du PDF : "auto" | "one_column" | "two_column"
    # "auto" : détection automatique de la présence de colonnes
    # "one_column" : forcer l'extraction en colonne unique (standard)
    # "two_column" : forcer l'extraction en deux colonnes (conscient des colonnes)
    layout_mode: str = field(
        default_factory=lambda: os.getenv("LAYOUT_MODE", "auto")
    )
    
    # Marge pour détecter les en-têtes (en points)
    header_margin_pt: float = field(
        default_factory=lambda: _get_float("HEADER_MARGIN_PT", 60.0)
    )
    
    # Marge pour détecter les pieds de page (en points)
    footer_margin_pt: float = field(
        default_factory=lambda: _get_float("FOOTER_MARGIN_PT", 60.0)
    )
    
    # Tolérance pour les blocs "à cheval" sur les colonnes (en points)
    straddle_tolerance_pt: float = field(
        default_factory=lambda: _get_float("STRADDLE_TOLERANCE_PT", 12.0)
    )

    # -- Pipeline / robustesse ----------------------------------------------
    max_retries: int = field(default_factory=lambda: _get_int("MAX_RETRIES", 4))
    retry_backoff_seconds: float = field(
        default_factory=lambda: _get_float("RETRY_BACKOFF_SECONDS", 2.0)
    )
    request_delay_seconds: float = field(
        default_factory=lambda: _get_float("REQUEST_DELAY_SECONDS", 0.3)
    )
    batch_size: int = field(default_factory=lambda: _get_int("BATCH_SIZE", 1))
    cache_enabled: bool = field(default_factory=lambda: _get_bool("CACHE_ENABLED", True))

    # -- Logging --------------------------------------------------------------
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    def provider(self, name: Optional[str] = None) -> LLMProviderConfig:
        name = (name or self.default_provider).lower()
        mapping = {
            "anthropic": self.anthropic,
            "claude": self.anthropic,
            "groq": self.groq,
            "gemini": self.gemini,
        }
        if name not in mapping:
            raise ValueError(
                f"Fournisseur LLM inconnu: '{name}'. Choix possibles: "
                f"{sorted(set(mapping.keys()))}"
            )
        return mapping[name]


# ---------------------------------------------------------------------------
# Fonctions d'aide pour l'extraction PDF
# ---------------------------------------------------------------------------
def get_two_column_extractor_config() -> dict:
    """Retourne la configuration pour TwoColumnPDFExtractor."""
    return {
        "header_margin_pt": settings.header_margin_pt,
        "footer_margin_pt": settings.footer_margin_pt,
    }


def get_pdf_extractor_config() -> dict:
    """Retourne la configuration pour PDFExtractor."""
    return {
        "ocr_enabled": settings.ocr_enabled,
        "ocr_lang": settings.ocr_lang,
        "ocr_dpi": settings.ocr_dpi,
        "ocr_min_chars_threshold": settings.ocr_min_chars_threshold,
    }


def get_extractor_mode() -> str:
    """Retourne le mode d'extraction à utiliser."""
    mode = settings.layout_mode.lower()
    if mode not in ["auto", "one_column", "two_column"]:
        return "auto"
    return mode


settings = Settings()