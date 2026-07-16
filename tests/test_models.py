import pytest
from pydantic import ValidationError

from src.models import ExampleEntry, LLMExtractionResult, SenseEntry


def test_sense_entry_valid():
    entry = SenseEntry(
        lemma="àdáa",
        sense_id=1,
        pos="nom",
        type="definition",
        gourmantchema="àdáa",
        french="coupe-coupe",
        english="cutlass",
        grammar_notes="genre o/ba",
        synonyms=["adagu"],
        examples=[ExampleEntry(gourmantchema="O mangi o adaa.", french="Il a aiguisé son coupe-coupe.", english="He sharpened his cutlass.")],
    )
    assert entry.lemma == "àdáa"
    assert entry.examples[0].french.startswith("Il a")


def test_sense_entry_requires_translation():
    with pytest.raises(ValidationError):
        SenseEntry(
            lemma="mot",
            sense_id=1,
            gourmantchema="mot",
            french="",
            english="",
        )


def test_sense_entry_rejects_blank_lemma():
    with pytest.raises(ValidationError):
        SenseEntry(lemma="   ", sense_id=1, gourmantchema="x", french="y")


def test_sense_entry_invalid_type():
    """
    NOTE (correction v2) : ce test attendait à tort une ValidationError.
    Le validateur `coerce_type` de models.py est explicitement conçu (voir
    sa docstring) pour RÉCUPÉRER un 'type' non standard renvoyé par le LLM
    (ex: 'exclamation', 'idiom') en le replaçant dans 'pos' plutôt que de
    rejeter toute l'entrée -- une entrée partiellement mal étiquetée reste
    plus utile qu'une entrée perdue. Le test vérifie donc désormais ce
    comportement de récupération, cohérent avec le code et son intention
    documentée.
    """
    entry = SenseEntry(
        lemma="mot",
        sense_id=1,
        gourmantchema="mot",
        french="traduction",
        type="invalide",
    )
    assert entry.type == "definition"
    assert entry.pos == "invalide"


def test_extraction_result_allows_empty_list():
    result = LLMExtractionResult(senses=[])
    assert result.senses == []


def test_extraction_result_parses_multiple_senses():
    payload = {
        "senses": [
            {
                "lemma": "bori",
                "sense_id": 1,
                "gourmantchema": "bori",
                "french": "courir",
                "english": "to run",
            },
            {
                "lemma": "bori",
                "sense_id": 2,
                "gourmantchema": "bori",
                "french": "fuir",
                "english": "to flee",
            },
        ]
    }
    result = LLMExtractionResult.model_validate(payload)
    assert len(result.senses) == 2
    assert result.senses[1].sense_id == 2
