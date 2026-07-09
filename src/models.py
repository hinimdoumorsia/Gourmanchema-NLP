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

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
    def check_translation_present(self) -> "SenseEntry":
        # On exige au moins une traduction (français OU anglais) pour
        # qu'une entrée ait une valeur lexicographique minimale.
        if not (self.french or "").strip() and not (self.english or "").strip():
            raise ValueError(
                f"L'entrée '{self.lemma}' (sens {self.sense_id}) n'a "
                "aucune traduction française ni anglaise."
            )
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