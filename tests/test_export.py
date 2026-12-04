import json

import pandas as pd

from src.export import (
    df_to_csv_bytes,
    df_to_excel_bytes,
    df_to_json_bytes,
    df_to_pdf_bytes,
)


def test_exports_standard_dataframe():
    df = pd.DataFrame(
        [
            {"offender_name": "Jane O’Connor — Active", "balance": 125.50},
            {"offender_name": "John “JD” Smith", "balance": 0.0},
        ]
    )

    csv_bytes = df_to_csv_bytes(df)
    assert b"offender_name,balance" in csv_bytes

    excel_bytes = df_to_excel_bytes(df)
    assert len(excel_bytes) > 100

    json_bytes = df_to_json_bytes(df)
    parsed = json.loads(json_bytes.decode("utf-8"))
    assert len(parsed) == 2

    pdf_bytes = df_to_pdf_bytes(df, title="Unicode — Test Report")
    assert pdf_bytes.startswith(b"%PDF")


def test_pdf_export_empty_and_wide_table():
    empty_pdf = df_to_pdf_bytes(pd.DataFrame())
    assert empty_pdf.startswith(b"%PDF")

    wide_df = pd.DataFrame([{f"column_name_very_long_{i}": f"value_{i}_data" for i in range(15)}])
    wide_pdf = df_to_pdf_bytes(wide_df)
    assert wide_pdf.startswith(b"%PDF")
