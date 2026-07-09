"""
cache.py
========
Cache disque simple (fichiers JSON indexés par hash) permettant d'éviter
de renvoyer deux fois le même bloc de texte à l'API LLM — critique pour
un dictionnaire de plusieurs milliers de pages, où une interruption
(crash, coupure réseau, quota dépassé) est probable.

Clé de cache = hash(provider + model + prompt_version + texte du bloc)
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Optional

from config import settings, CACHE_DIR

logger = logging.getLogger("cache")


class ExtractionCache:
    def __init__(self, cache_dir: Optional[Path] = None, enabled: Optional[bool] = None):
        self.cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.enabled = settings.cache_enabled if enabled is None else enabled

    @staticmethod
    def make_key(provider: str, model: str, prompt_version: str, block_text: str) -> str:
        h = hashlib.sha256()
        h.update(provider.encode("utf-8"))
        h.update(b"|")
        h.update(model.encode("utf-8"))
        h.update(b"|")
        h.update(prompt_version.encode("utf-8"))
        h.update(b"|")
        h.update(block_text.encode("utf-8"))
        return h.hexdigest()

    def _path_for(self, key: str) -> Path:
        # sous-répertoires par les 2 premiers caractères pour éviter des
        # dossiers avec des dizaines de milliers de fichiers plats
        sub = self.cache_dir / key[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{key}.json"

    def get(self, key: str) -> Optional[Any]:
        if not self.enabled:
            return None
        path = self._path_for(key)
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Cache corrompu pour %s (%s), ignoré.", key, exc)
            return None

    def set(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        path = self._path_for(key)
        tmp_path = path.with_suffix(".tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False, indent=2)
            tmp_path.replace(path)
        except OSError as exc:
            logger.error("Impossible d'écrire le cache %s: %s", key, exc)

    def has(self, key: str) -> bool:
        return self._path_for(key).exists() if self.enabled else False
