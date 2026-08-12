import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.cleaner import clean_text, detect_suspect_characters
from backend.services.segmenter import segment_text

FIXTURE = Path(__file__).parent / "fixtures" / "sample_extract.txt"


def load_fixture() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_segmenter_finds_expected_entry_count():
    entries = segment_text(load_fixture())
    # 50 entrees verifiees manuellement sur l'extrait de reference
    assert len(entries) == 50


def test_multiple_senses_of_same_lemma_are_kept_separate():
    entries = segment_text(load_fixture())
    a_entries = [e for e in entries if e.raw_text.split(";")[0].strip() == "a"]
    # "a" apparait avec 7 sens distincts (ah, tu, toi, ton/ta, tes, les, ses)
    assert len(a_entries) == 7

    acika_entries = [
        e for e in entries if e.raw_text.split(";")[0].strip() == "àcíkà"
    ]
    assert len(acika_entries) == 6


def test_cross_reference_continuation_is_merged_not_split():
    entries = segment_text(load_fixture())
    matches = [e for e in entries if e.raw_text.startswith("à4ádà /")]
    assert len(matches) == 1
    assert "4aadi" in matches[0].raw_text


def test_section_headers_are_not_treated_as_entries():
    entries = segment_text(load_fixture())
    assert not any(e.raw_text.strip() == "A" for e in entries)


def test_cleaner_preserves_diacritics():
    cleaned, report = clean_text("àcíkà; vrai (prix) ; indique moi le prix")
    assert "àcíkà" in cleaned


def test_cleaner_normalizes_spacing_around_semicolons():
    cleaned, _ = clean_text("abaa   ;   ah bon  ;   note")
    assert "abaa; ah bon; note" == cleaned


def test_cleaner_flags_suspect_digit_in_word_without_removing_it():
    cleaned, report = clean_text("à4ádà / à4ádànba ; dimanche")
    assert "à4ádà" in cleaned  # jamais supprime
    assert "digit_in_word" in report.anomalies


def test_cleaner_strips_isolated_page_numbers():
    cleaned, _ = clean_text("abaa; ah bon\n42\nabija; petit mil")
    assert "\n42\n" not in cleaned