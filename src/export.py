"""DataFrame export utilities (CSV, Excel, JSON, PDF) with safe PDF layout & Unicode handling."""

from __future__ import annotations

import io

from fpdf import FPDF
from fpdf.enums import XPos, YPos
import pandas as pd


def _sanitize_latin1(text: str) -> str:
    """Replace common Unicode punctuation and encode safely for core PDF fonts."""
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "--",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2022": "*",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def df_to_excel_bytes(df: pd.DataFrame) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Report")
    return output.getvalue()


def df_to_json_bytes(df: pd.DataFrame) -> bytes:
    return df.to_json(orient="records", indent=4, date_format="iso").encode("utf-8")


def df_to_pdf_bytes(df: pd.DataFrame, title: str = "SQL Query Report") -> bytes:
    pdf = FPDF(orientation="landscape")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    # Report Title
    pdf.set_font("helvetica", style="B", size=12)
    pdf.cell(
        0,
        9,
        text=_sanitize_latin1(title),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        align="L",
    )
    pdf.ln(2)

    if df.empty or len(df.columns) == 0:
        pdf.set_font("helvetica", size=10)
        pdf.cell(
            0,
            10,
            text="No data available",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="L",
        )
        return bytes(pdf.output())

    # Calculate proportional column widths and scale to fit printable landscape width
    usable_width = pdf.w - pdf.l_margin - pdf.r_margin
    raw_widths: list[float] = []
    for col in df.columns:
        max_col_len = int(df[col].astype(str).map(len).max()) if not df.empty else 0
        max_len = max(max_col_len, len(str(col)), 4)
        raw_widths.append(min(max_len * 2.2, 60.0) + 4.0)

    total_raw = sum(raw_widths)
    if total_raw > usable_width and total_raw > 0:
        scale = usable_width / total_raw
        col_widths = [max(w * scale, 12.0) for w in raw_widths]
        # Re-normalize if min-width floor pushed total slightly over usable_width
        final_total = sum(col_widths)
        if final_total > usable_width:
            col_widths = [w * (usable_width / final_total) for w in col_widths]
    else:
        col_widths = raw_widths

    font_size = 9 if len(df.columns) <= 8 else 7
    line_height = font_size * 0.7 + 2.5

    def _fit_text(val: str, col_w: float) -> str:
        safe = _sanitize_latin1(val).replace("\n", " ").replace("\r", " ")
        # Approximate character capacity for cell width
        max_chars = max(int(col_w / (font_size * 0.24)), 4)
        if len(safe) > max_chars:
            return safe[: max_chars - 3] + "..."
        return safe

    # Header row
    pdf.set_font("helvetica", style="B", size=font_size)
    for i, col in enumerate(df.columns):
        pdf.cell(col_widths[i], line_height, text=_fit_text(str(col), col_widths[i]), border=1)
    pdf.ln(line_height)

    # Data rows
    pdf.set_font("helvetica", size=font_size)
    for row in df.itertuples(index=False):
        for i, val in enumerate(row):
            pdf.cell(col_widths[i], line_height, text=_fit_text(str(val), col_widths[i]), border=1)
        pdf.ln(line_height)

    return bytes(pdf.output())
