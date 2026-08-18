"""
validator.py
============
Contrôle qualité des SenseEntry extraites avant construction du dataset :

- Validation stricte du schéma (déjà appliquée par Pydantic en amont, mais
  revalidée ici défensivement, notamment lors d'une reprise depuis le cache).
- Détection des champs obligatoires manquants / vides.
- Détection des doublons exacts (même lemme + sense_id + gourmantchema).
- Contrôle de caractères suspects (mojibake, caractères de remplacement,
  séquences OCR non nettoyées).
- Journalisation des erreurs et isolement des entrées invalides dans un
  fichier séparé pour correction humaine, sans jamais bloquer le pipeline.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple

from pydantic import ValidationError

from src.models import SenseEntry

logger = logging.getLogger("validator")

# caractère de remplacement Unicode typique d'un problème d'encodage / OCR
_REPLACEMENT_CHAR = "\ufffd"
# séquences suspectes fréquentes en sortie OCR bruitée
_SUSPICIOUS_PATTERNS = [
    re.compile(r"\?{2,}"),          # "??" "???"
    re.compile(r"[|]{2,}"),         # artefacts de colonnes OCR
    re.compile(r"\b[A-Z]{6,}\b"),   # blocs de majuscules suspects (souvent en-têtes mal coupés)
]
# caractères/diacritiques attendus en Gourmantchéma : leur absence totale
# dans le champ 'gourmantchema' d'une entrée qui devrait en contenir est un
# signal (faible, informatif seulement) qu'un caractère tonal a pu être
# perdu lors de l'extraction ou de la structuration LLM. Volontairement
# non bloquant : beaucoup de lemmes courts n'ont légitimement aucun de ces
# caractères.
_GOURMANTCHEMA_SPECIAL_CHARS = set("ŋɲɛɔʼàáâèéêìíîòóôùúûñ")


@dataclass
class ValidationIssue:
    lemma: str
    sense_id: int
    reason: str
    raw: dict


@dataclass
class ValidationReport:
    valid_entries: List[SenseEntry] = field(default_factory=list)
    issues: List[ValidationIssue] = field(default_factory=list)
    duplicates_removed: int = 0

    @property
    def n_valid(self) -> int:
        return len(self.valid_entries)

    @property
    def n_issues(self) -> int:
        return len(self.issues)


class QualityValidator:
    def __init__(self, errors_path: Path, log_path: Path):
        self.errors_path = Path(errors_path)
        self.log_path = Path(log_path)
        self.errors_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._seen_keys: set[Tuple[str, str]] = set()

    # -- Contrôles unitaires -------------------------------------------------
    @staticmethod
    def _has_replacement_char(entry: SenseEntry) -> bool:
        fields_to_check = [entry.lemma, entry.gourmantchema, entry.french, entry.english]
        return any(_REPLACEMENT_CHAR in (f or "") for f in fields_to_check)

    @staticmethod
    def _has_suspicious_pattern(entry: SenseEntry) -> bool:
        text_blob = " ".join(
            [entry.lemma, entry.gourmantchema, entry.french or "", entry.english or ""]
        )
        return any(p.search(text_blob) for p in _SUSPICIOUS_PATTERNS)

    @staticmethod
    def _has_gourmantchema_special_char(text: str) -> bool:
        return any(c in _GOURMANTCHEMA_SPECIAL_CHARS for c in text)

    def _dedup_key(self, entry: SenseEntry) -> Tuple[str, str]:
        # NOTE v2 : la clé n'inclut plus sense_id. Avec la segmentation par
        # pages + chevauchement contextuel, une même entrée peut être vue
        # deux fois (une fois en fin de bloc N, une fois en tête de bloc
        # N+1 en tant que contexte) et le LLM peut lui attribuer un
        # sense_id différent d'un appel à l'autre. (lemme, gourmantchema)
        # normalisés suffisent à identifier un doublon réel dans ce cas.
        return (entry.lemma.strip().lower(), entry.gourmantchema.strip().lower())

    # -- Validation d'un lot ---------------------------------------------------
    def validate_batch(self, raw_dicts: List[dict]) -> ValidationReport:
        """
        Reçoit une liste de dicts bruts (par exemple relus depuis le cache
        JSON) et retourne un ValidationReport séparant entrées valides et
        entrées à corriger manuellement.
        """
        report = ValidationReport()

        for raw in raw_dicts:
            lemma = raw.get("lemma", "?")
            sense_id = raw.get("sense_id", -1)
            try:
                entry = SenseEntry.model_validate(raw)
            except ValidationError as exc:
                report.issues.append(
                    ValidationIssue(
                        lemma=str(lemma),
                        sense_id=sense_id if isinstance(sense_id, int) else -1,
                        reason=f"Erreur de schéma: {exc.errors()}",
                        raw=raw,
                    )
                )
                continue

            if self._has_replacement_char(entry):
                report.issues.append(
                    ValidationIssue(
                        lemma=entry.lemma,
                        sense_id=entry.sense_id,
                        reason="Caractère de remplacement Unicode détecté (encodage suspect).",
                        raw=raw,
                    )
                )
                continue

            if self._has_suspicious_pattern(entry):
                # on ne rejette pas, mais on journalise pour revue humaine
                logger.info(
                    "Motif suspect détecté pour '%s' (sens %d) — conservé mais à vérifier.",
                    entry.lemma,
                    entry.sense_id,
                )

            key = self._dedup_key(entry)
            if key in self._seen_keys:
                report.duplicates_removed += 1
                logger.info(
                    "Doublon ignoré: '%s' (sens %d, gourmantchema='%s')",
                    entry.lemma,
                    entry.sense_id,
                    entry.gourmantchema,
                )
                continue
            self._seen_keys.add(key)

            report.valid_entries.append(entry)

        self._flush(report)
        return report

    # -- Persistance -----------------------------------------------------------
    def _flush(self, report: ValidationReport) -> None:
        if report.issues:
            existing = []
            if self.errors_path.exists():
                try:
                    existing = json.loads(self.errors_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    existing = []
            existing.extend(
                [
                    {
                        "lemma": i.lemma,
                        "sense_id": i.sense_id,
                        "reason": i.reason,
                        "raw": i.raw,
                    }
                    for i in report.issues
                ]
            )
            self.errors_path.write_text(
                json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(
                f"[validator] valides={report.n_valid} "
                f"invalides={report.n_issues} "
                f"doublons_supprimes={report.duplicates_removed}\n"
            )
