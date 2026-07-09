from pathlib import Path

from src.validator import QualityValidator


def make_validator(tmp_path: Path) -> QualityValidator:
    return QualityValidator(
        errors_path=tmp_path / "errors.json",
        log_path=tmp_path / "log.txt",
    )


def test_valid_entry_passes(tmp_path):
    validator = make_validator(tmp_path)
    raw = [
        {
            "lemma": "bori",
            "sense_id": 1,
            "gourmantchema": "bori",
            "french": "courir",
            "english": "to run",
        }
    ]
    report = validator.validate_batch(raw)
    assert report.n_valid == 1
    assert report.n_issues == 0


def test_missing_translation_is_flagged(tmp_path):
    validator = make_validator(tmp_path)
    raw = [
        {
            "lemma": "bori",
            "sense_id": 1,
            "gourmantchema": "bori",
            "french": "",
            "english": "",
        }
    ]
    report = validator.validate_batch(raw)
    assert report.n_valid == 0
    assert report.n_issues == 1
    assert validator.errors_path.exists()


def test_duplicate_entries_are_removed(tmp_path):
    validator = make_validator(tmp_path)
    raw = [
        {"lemma": "bori", "sense_id": 1, "gourmantchema": "bori", "french": "courir"},
        {"lemma": "bori", "sense_id": 1, "gourmantchema": "bori", "french": "courir"},
    ]
    report = validator.validate_batch(raw)
    assert report.n_valid == 1
    assert report.duplicates_removed == 1


def test_replacement_char_is_rejected(tmp_path):
    validator = make_validator(tmp_path)
    raw = [
        {"lemma": "b\ufffdri", "sense_id": 1, "gourmantchema": "bori", "french": "courir"},
    ]
    report = validator.validate_batch(raw)
    assert report.n_valid == 0
    assert report.n_issues == 1
