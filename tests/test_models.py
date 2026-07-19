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


def test_sense_entry_rejects_fully_empty_entry():
    # sans traduction NI aucun autre contenu : rejet
    with pytest.raises(ValidationError):
        SenseEntry(
            lemma="mot",
            sense_id=1,
            gourmantchema="mot",
            french="",
            english="",
        )


def test_sense_entry_without_translation_kept_flagged():
    # sans traduction mais avec du contenu (synonymes) : conservée
    # et marquée pour revue humaine au lieu d'être perdue
    entry = SenseEntry(
        lemma="mot",
        sense_id=1,
        gourmantchema="mot",
        french="",
        english="",
        synonyms=["autremot"],
    )
    assert entry.needs_review is True


def test_sense_entry_homonym_number_moved_to_notes():
    # "à1" = homonyme n°1 : le chiffre ne doit pas rester dans le lemme
    entry = SenseEntry(
        lemma="à1",
        sense_id=1,
        gourmantchema="à1",
        french="tu, toi",
    )
    assert entry.lemma == "à"
    assert entry.gourmantchema == "à"
    assert "homonyme 1" in entry.grammar_notes


def test_sense_entry_with_translation_not_flagged():
    entry = SenseEntry(
        lemma="mot",
        sense_id=1,
        gourmantchema="mot",
        french="traduction",
    )
    assert entry.needs_review is False


def test_sense_entry_rejects_blank_lemma():
    with pytest.raises(ValidationError):
        SenseEntry(lemma="   ", sense_id=1, gourmantchema="x", french="y")


def test_sense_entry_invalid_type_recovered_into_pos():
    # un 'type' non reconnu n'est pas une erreur : il est récupéré dans
    # 'pos' (si vide) et 'type' est forcé à 'definition' (cf. coerce_type)
    entry = SenseEntry(
        lemma="mot",
        sense_id=1,
        gourmantchema="mot",
        french="traduction",
        type="exclamation",
    )
    assert entry.type == "definition"
    assert entry.pos == "exclamation"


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
