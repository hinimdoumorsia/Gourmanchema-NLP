"""
dataset_builder.py
===================
Transforme la liste de SenseEntry validées en lignes DatasetRow (une ligne
par définition + une ligne par exemple), puis génère :
- dataset.csv
- dataset.xlsx (mise en forme minimale : en-têtes figées, largeur auto)

La traçabilité est assurée par :
- id unique et déterministe par ligne (basé sur lemma + sense_id + type + index)
- source_page conservé depuis l'extraction PDF
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Iterable, List

import pandas as pd

from src.models import DATASET_COLUMNS, DatasetRow, SenseEntry

logger = logging.getLogger("dataset_builder")


def _make_id(lemma: str, sense_id: int, row_type: str, salt: str) -> str:
    h = hashlib.sha1(f"{lemma}|{sense_id}|{row_type}|{salt}".encode("utf-8")).hexdigest()
    return h[:12]


def senses_to_rows(entries: Iterable[SenseEntry]) -> List[DatasetRow]:
    """
    Éclate chaque SenseEntry en une ligne 'definition' + N lignes 'example'
    (une par exemple d'usage rattaché à ce sens).
    """
    rows: List[DatasetRow] = []
    for entry in entries:
        synonyms_str = ";".join(s.strip() for s in entry.synonyms if s.strip())

        def_id = _make_id(entry.lemma, entry.sense_id, "definition", entry.gourmantchema)
        rows.append(
            DatasetRow(
                id=def_id,
                lemma=entry.lemma,
                sense_id=entry.sense_id,
                pos=entry.pos or "",
                type="definition",
                gourmantchema=entry.gourmantchema,
                french=entry.french or "",
                english=entry.english or "",
                grammar_notes=entry.grammar_notes or "",
                synonyms=synonyms_str,
                source_page=entry.source_page,
                validation_humaine="non",
            )
        )

        for i, ex in enumerate(entry.examples):
            ex_id = _make_id(entry.lemma, entry.sense_id, "example", f"{i}-{ex.gourmantchema}")
            rows.append(
                DatasetRow(
                    id=ex_id,
                    lemma=entry.lemma,
                    sense_id=entry.sense_id,
                    pos=entry.pos or "",
                    type="example",
                    gourmantchema=ex.gourmantchema,
                    french=ex.french or "",
                    english=ex.english or "",
                    grammar_notes="",
                    synonyms="",
                    source_page=entry.source_page,
                    validation_humaine="non",
                )
            )
    return rows


def rows_to_dataframe(rows: List[DatasetRow]) -> pd.DataFrame:
    data = [r.model_dump() for r in rows]
    df = pd.DataFrame(data, columns=DATASET_COLUMNS)
    return df


class DatasetBuilder:
    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def build(
        self,
        entries: List[SenseEntry],
        csv_name: str = "dataset.csv",
        xlsx_name: str = "dataset.xlsx",
        parquet_name: str = "dataset.parquet",
    ) -> pd.DataFrame:
        rows = senses_to_rows(entries)
        df = rows_to_dataframe(rows)

        csv_path = self.output_dir / csv_name
        xlsx_path = self.output_dir / xlsx_name
        parquet_path = self.output_dir / parquet_name

        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        logger.info("Dataset CSV écrit: %s (%d lignes)", csv_path, len(df))

        self._write_xlsx(df, xlsx_path)
        logger.info("Dataset XLSX écrit: %s (%d lignes)", xlsx_path, len(df))

        df.to_parquet(parquet_path, index=False)
        logger.info("Dataset Parquet écrit: %s (%d lignes)", parquet_path, len(df))

        return df

    @staticmethod
    def _write_xlsx(df: pd.DataFrame, xlsx_path: Path) -> None:
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="dataset")
            worksheet = writer.sheets["dataset"]
            worksheet.freeze_panes = "A2"
            for i, col in enumerate(df.columns, start=1):
                max_len = max(
                    [len(str(col))] + [len(str(v)) for v in df[col].astype(str).values[:2000]]
                )
                worksheet.column_dimensions[
                    worksheet.cell(row=1, column=i).column_letter
                ].width = min(max(max_len + 2, 10), 60)

    def append(
        self,
        entries: List[SenseEntry],
        csv_name: str = "dataset.csv",
        xlsx_name: str = "dataset.xlsx",
        parquet_name: str = "dataset.parquet",
    ) -> pd.DataFrame:
        """
        Ajoute de nouvelles entrées à un dataset existant (utile pour un
        traitement par lots / reprise après interruption), en dédupliquant
        sur l'id.
        """
        csv_path = self.output_dir / csv_name
        new_rows = senses_to_rows(entries)
        new_df = rows_to_dataframe(new_rows)

        if csv_path.exists():
            existing_df = pd.read_csv(csv_path, encoding="utf-8-sig")
            combined = pd.concat([existing_df, new_df], ignore_index=True)
            combined = combined.drop_duplicates(subset=["id"], keep="first")
        else:
            combined = new_df

        combined.to_csv(csv_path, index=False, encoding="utf-8-sig")
        self._write_xlsx(combined, self.output_dir / xlsx_name)
        combined.to_parquet(self.output_dir / parquet_name, index=False)
        return combined
