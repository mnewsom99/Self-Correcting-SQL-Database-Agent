import pandas as pd
import io
import json
from fpdf import FPDF

def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode('utf-8')

def df_to_excel_bytes(df: pd.DataFrame) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Report')
    return output.getvalue()

def df_to_json_bytes(df: pd.DataFrame) -> bytes:
    # orient='records' creates a list of dictionaries
    return df.to_json(orient="records", indent=4).encode('utf-8')

def df_to_pdf_bytes(df: pd.DataFrame) -> bytes:
    pdf = FPDF(orientation="landscape")
    pdf.add_page()
    pdf.set_font("helvetica", size=10)
    
    if df.empty:
        pdf.cell(200, 10, txt="No data available", ln=1, align='L')
        return bytes(pdf.output())
        
    # Heuristic for column widths: max string length in column + header length
    col_widths = []
    for col in df.columns:
        max_col_len = df[col].astype(str).map(len).max() if not df.empty else 0
        max_len = max(max_col_len, len(str(col)))
        # Scale to mm (approximate) and cap at 60mm
        col_widths.append(min(max_len * 2.2, 60) + 4)
        
    line_height = pdf.font_size * 2.5
    
    # Header
    pdf.set_font("helvetica", style="B", size=10)
    for i, col in enumerate(df.columns):
        # Truncate header if too long
        header_text = str(col)
        if len(header_text) > 25:
            header_text = header_text[:22] + "..."
        pdf.cell(col_widths[i], line_height, header_text, border=1)
    pdf.ln(line_height)
    
    # Rows
    pdf.set_font("helvetica", size=9)
    for row in df.itertuples(index=False):
        for i, val in enumerate(row):
            # Truncate value if too long
            val_text = str(val)
            if len(val_text) > 30:
                val_text = val_text[:27] + "..."
            pdf.cell(col_widths[i], line_height, val_text, border=1)
        pdf.ln(line_height)
        
    return bytes(pdf.output())
