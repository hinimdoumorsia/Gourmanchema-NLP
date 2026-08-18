"""
clean_dataset_separators.py
============================
Two-pass cleanup for a dataset CSV produced by the extraction pipeline:

1. Un-leak the "french" column. The source dictionary formats definitions
   as "french; english." and the LLM sometimes copies that whole string
   into the `french` field instead of splitting it. Detected by comparing
   how many ';'-separated parts sit in `french` vs. in the already-clean
   `english` value for the same row: the trailing parts that match the
   english part count are dropped from `french` (and used to fill
   `english` if it was empty). Rows where this heuristic doesn't apply
   cleanly (legitimate multi-synonym entries, or already-known garbled
   proverb entries) are left untouched.
2. Replace any remaining ';' with ',' across all columns (legitimate
   synonym lists, the `synonyms` column, leftover unsplit multi-example
   rows, etc.).

Re-writes the CSV in place and regenerates the sibling .xlsx/.parquet.

Usage:
    python scripts/clean_dataset_separators.py output/dataset_pages538-1073.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def unleak_french(df: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    fixed = 0
    skipped = 0
    for idx, row in df.iterrows():
        french = str(row["french"]) if pd.notna(row["french"]) else ""
        if ";" not in french:
            continue
        fr_parts = [p.strip() for p in french.split(";")]
        english = str(row["english"]) if pd.notna(row["english"]) else ""
        en_parts = [p.strip() for p in english.split(";")] if english.strip() else []

        if en_parts and len(en_parts) < len(fr_parts):
            # trailing len(en_parts) chunks of french are the leaked english
            split_at = len(fr_parts) - len(en_parts)
            df.at[idx, "french"] = "; ".join(fr_parts[:split_at])
            fixed += 1
        elif not en_parts and len(fr_parts) == 2:
            # nothing in english yet: fr_parts[1] IS the missing translation
            df.at[idx, "french"] = fr_parts[0]
            df.at[idx, "english"] = fr_parts[1]
            fixed += 1
        else:
            # parallel synonym lists (len match) or too ambiguous to split
            skipped += 1
    return df, fixed, skipped


def replace_semicolons(df: pd.DataFrame) -> int:
    count = 0
    for col in df.columns:
        if df[col].dtype != object:
            continue
        mask = df[col].astype(str).str.contains(";", regex=False)
        count += int(mask.sum())
        df.loc[mask, col] = df.loc[mask, col].astype(str).str.replace(";", ",", regex=False)
    return count


def write_outputs(df: pd.DataFrame, csv_path: Path) -> None:
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    xlsx_path = csv_path.with_suffix(".xlsx")
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="dataset")
        ws = writer.sheets["dataset"]
        ws.freeze_panes = "A2"
        for i, col in enumerate(df.columns, start=1):
            max_len = max(
                [len(str(col))] + [len(str(v)) for v in df[col].astype(str).values[:2000]]
            )
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(
                max(max_len + 2, 10), 60
            )

    parquet_path = csv_path.with_suffix(".parquet")
    df.to_parquet(parquet_path, index=False)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python scripts/clean_dataset_separators.py <dataset.csv>")
        return 1
    csv_path = Path(argv[1])
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    df, fixed, skipped = unleak_french(df)
    print(f"french un-leak: {fixed} rows fixed, {skipped} rows left untouched (ambiguous).")

    n_replaced = replace_semicolons(df)
    print(f"';' -> ',' replacement: {n_replaced} remaining cell(s) touched.")

    write_outputs(df, csv_path)
    print(f"total rows: {len(df)}")
    print("CSV/XLSX/Parquet updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
