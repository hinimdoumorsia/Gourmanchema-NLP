"""
models.py
=========
Schémas Pydantic définissant la structure attendue des données extraites
par le LLM, ainsi que la ligne finale du dataset tabulaire (CSV/XLSX).

Ces modèles sont la source de vérité pour :
- la validation automatique (module validator.py)
- la sérialisation finale (module dataset_builder.py)
"""

from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# lemme se terminant par un numéro d'homonyme collé, ex: "à1", "álì2"
_HOMONYM_SUFFIX_RE = re.compile(r"^(?P<base>.*?[^\d\s])(?P<num>\d{1,2})$")


class ExampleEntry(BaseModel):
    """Un exemple d'usage associé à un sens précis d'un lemme."""

    gourmantchema: str = Field(..., min_length=1)
    french: Optional[str] = ""
    english: Optional[str] = ""

    @field_validator("gourmantchema")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Le champ 'gourmantchema' de l'exemple est vide.")
        return v.strip()


class SenseEntry(BaseModel):
    """
    Un sens unique d'un lemme, tel que retourné brut par le LLM.
    Un lemme polysémique produit plusieurs SenseEntry (un par sens).
    """

    lemma: str = Field(..., min_length=1)
    sense_id: int = Field(..., ge=1)
    pos: Optional[str] = ""            # catégorie grammaticale
    type: str = Field(default="definition")  # "definition" ou "example"
    gourmantchema: str = Field(..., min_length=1)
    french: Optional[str] = ""
    english: Optional[str] = ""
    grammar_notes: Optional[str] = ""
    synonyms: List[str] = Field(default_factory=list)
    examples: List[ExampleEntry] = Field(default_factory=list)
    source_page: Optional[int] = None
    # marqué True quand l'entrée est conservée malgré un défaut mineur
    # (ex: aucune traduction fr/en) et doit être revue par un humain
    needs_review: bool = False

    @field_validator("lemma", "gourmantchema")
    @classmethod
    def strip_and_check(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Champ obligatoire vide (lemma / gourmantchema).")
        return v.strip()

    @field_validator("pos", "french", "english", "grammar_notes", mode="before")
    @classmethod
    def none_to_empty(cls, v):
        return v if v is not None else ""

    @model_validator(mode="before")
    @classmethod
    def coerce_type(cls, data):
        """
        Le LLM confond parfois 'type' (definition/example) avec une
        catégorie grammaticale ou stylistique (ex: 'exclamation',
        'expression', 'idiom'). Plutôt que de rejeter toute l'entrée,
        on récupère cette valeur dans 'pos' si ce champ est vide, et on
        force 'type' à 'definition' (ou 'example' si déjà correct).
        """
        if isinstance(data, dict):
            allowed = {"definition", "example"}
            raw_type = (data.get("type") or "definition")
            normalized = str(raw_type).strip().lower()
            if normalized not in allowed:
                if not (data.get("pos") or "").strip():
                    data["pos"] = raw_type
                data["type"] = "definition"
        return data

    @model_validator(mode="after")
    def split_homonym_number(self) -> "SenseEntry":
        # Dans le dictionnaire source, "à1" / "à2" désigne deux homonymes.
        # Le chiffre n'appartient pas au mot : on le déplace dans
        # grammar_notes ("homonyme N") pour garder un lemme propre sans
        # perdre l'information.
        m = _HOMONYM_SUFFIX_RE.match(self.lemma)
        if m:
            self.lemma = m.group("base").strip()
            note = f"homonyme {m.group('num')}"
            notes = (self.grammar_notes or "").strip()
            if note not in notes:
                self.grammar_notes = f"{notes}; {note}".strip("; ").strip()
        gm = _HOMONYM_SUFFIX_RE.match(self.gourmantchema)
        if gm:
            self.gourmantchema = gm.group("base").strip()
        return self

    @model_validator(mode="after")
    def check_translation_present(self) -> "SenseEntry":
        # Une entrée sans traduction fr/en n'est plus rejetée d'office :
        # si elle porte un autre contenu lexicographique (synonymes,
        # exemples, notes grammaticales), on la conserve en la marquant
        # 'needs_review' pour validation humaine. Rejeter systématiquement
        # faisait perdre des entrées légitimes (renvois, traduction perdue
        # par l'OCR...). Seules les entrées vraiment vides sont rejetées.
        has_translation = bool(
            (self.french or "").strip() or (self.english or "").strip()
        )
        if not has_translation:
            has_other_content = bool(
                self.synonyms
                or self.examples
                or (self.grammar_notes or "").strip()
            )
            if not has_other_content:
                raise ValueError(
                    f"L'entrée '{self.lemma}' (sens {self.sense_id}) n'a "
                    "aucune traduction française ni anglaise, ni aucun autre "
                    "contenu (synonymes, exemples, notes)."
                )
            self.needs_review = True
        return self


class LLMExtractionResult(BaseModel):
    """
    Conteneur pour la liste de sens retournée par un appel LLM.
    Une liste vide est valide : elle signifie que le bloc de texte fourni
    ne contenait aucune entrée lexicale exploitable (cf. règle 6 du prompt).
    """

    senses: List[SenseEntry] = Field(default_factory=list)


class DatasetRow(BaseModel):
    """
    Une ligne unitaire du dataset final. Une SenseEntry peut générer
    plusieurs DatasetRow : une ligne 'definition' + une ligne par exemple.
    """

    id: str
    lemma: str
    sense_id: int
    pos: str = ""
    type: str  # "definition" | "example"
    gourmantchema: str
    french: str = ""
    english: str = ""
    grammar_notes: str = ""
    synonyms: str = ""       # sérialisé en chaîne "syn1;syn2"
    source_page: Optional[int] = None
    validation_humaine: str = "non"  # "oui" / "non" / "à vérifier"

    model_config = ConfigDict(extra="forbid")


DATASET_COLUMNS = [
    "id",
    "lemma",
    "sense_id",
    "pos",
    "type",
    "gourmantchema",
    "french",
    "english",
    "grammar_notes",
    "synonyms",
    "source_page",
    "validation_humaine",
]