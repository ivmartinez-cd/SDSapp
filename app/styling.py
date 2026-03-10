# Estilos (Streamlit + Excel)
# app/styling.py
"""
Estilos para Streamlit y Excel, más helpers para compatibilidad con openpyxl.
"""

from typing import List, Any

import pandas as pd

from config import (
    CSS_CRIT, CSS_HIGH, CSS_MED, CSS_INFO,
    FILL_CRIT, FILL_HIGH, FILL_MED, FILL_INFO,
)


def style_rows_by_sev(row) -> List[str]:
    """
    Para Streamlit: colorea toda la fila según la severidad.
    Se usa con: df.style.apply(style_rows_by_sev, axis=1)
    """
    sev = row.get("severidad", "INFO")
    if sev == "CRITICO":
        css = CSS_CRIT
    elif sev == "ALTO":
        css = CSS_HIGH
    elif sev == "MEDIO":
        css = CSS_MED
    else:
        css = CSS_INFO
    return [css] * len(row)


def excel_fill_for_sev(sev: str):
    """
    Devuelve PatternFill según severidad.
    """
    if sev == "CRITICO":
        return FILL_CRIT
    if sev == "ALTO":
        return FILL_HIGH
    if sev == "MEDIO":
        return FILL_MED
    return FILL_INFO


def safe_for_excel(v: Any):
    """
    Convierte valores pandas (pd.NA / NaT / NaN) a None para que openpyxl no explote.
    También convierte numpy scalars a Python nativos.
    """
    # pd.isna cubre pd.NA, NaN, NaT
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass

    # numpy -> python
    try:
        import numpy as np
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            return float(v)
        if isinstance(v, (np.bool_,)):
            return bool(v)
    except Exception:
        pass

    return v
