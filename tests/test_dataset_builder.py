from pathlib import Path

from src.dataset_builder import DatasetBuilder, senses_to_rows
from src.models import ExampleEntry, SenseEntry


def make_entry():
    return SenseEntry(
        lemma="adaa",
        sense_id=1,
        pos="nom",
        gourmantchema="adaa",
        french="coupe-coupe",
        english="cutlass",
        synonyms=["adagu"],
        examples=[
            ExampleEntry(gourmantchema="O mangi o adaa.", french="Il aiguise son coupe-coupe.", english="He sharpens his cutlass.")
        ],
        source_page=12,
    )


def test_senses_to_rows_produces_definition_and_example_rows():
    rows = senses_to_rows([make_entry()])
    assert len(rows) == 2  # 1 definition + 1 example
    types = {r.type for r in rows}
    assert types == {"definition", "example"}
    assert all(r.source_page == 12 for r in rows)


def test_dataset_builder_writes_csv_and_xlsx(tmp_path: Path):
    builder = DatasetBuilder(output_dir=tmp_path)
    df = builder.build(
        [make_entry()], csv_name="out.csv", xlsx_name="out.xlsx", parquet_name="out.parquet"
    )
    assert (tmp_path / "out.csv").exists()
    assert (tmp_path / "out.xlsx").exists()
    assert (tmp_path / "out.parquet").exists()
    assert len(df) == 2


def test_dataset_builder_append_deduplicates(tmp_path: Path):
    builder = DatasetBuilder(output_dir=tmp_path)
    entry = make_entry()
    builder.build([entry], csv_name="out.csv", xlsx_name="out.xlsx")
    combined = builder.append([entry], csv_name="out.csv", xlsx_name="out.xlsx")
    # même entrée ajoutée deux fois -> pas de doublons dans le fichier final
    assert len(combined) == 2
