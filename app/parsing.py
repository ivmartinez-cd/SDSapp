# app/parsing.py
from __future__ import annotations

import io
import re
from typing import Optional

import pandas as pd
from dateutil import parser as dtparser


# Encabezados esperados (pero toleramos variantes)
COL_MAP = {
    "Tipo de evento": "tipo",
    "Código de evento": "codigo",
    "Codigo de evento": "codigo",  # por si viene sin tilde
    "Fecha de evento": "fecha",
    "N.º total de impresiones": "contador",
    "N° total de impresiones": "contador",
    "Nº total de impresiones": "contador",
    "Nro total de impresiones": "contador",
    "Versión del firmware": "firmware",
    "Version del firmware": "firmware",
    "Ayuda": "ayuda",
}


def month_map_es(s: str) -> str:
    """
    Convierte meses en español abreviados para que dateutil los entienda.
    Ej: '03-feb-2026 23:03:59' -> '03-feb-2026 23:03:59' (pero con feb->feb/ene->jan/etc)

    Soporta: ene, feb, mar, abr, may, jun, jul, ago, sep, oct, nov, dic
    """
    m = {
        "ene": "jan",
        "feb": "feb",
        "mar": "mar",
        "abr": "apr",
        "may": "may",
        "jun": "jun",
        "jul": "jul",
        "ago": "aug",
        "sep": "sep",
        "oct": "oct",
        "nov": "nov",
        "dic": "dec",
    }

    def repl(match):
        mon = match.group(1).lower()
        return "-" + m.get(mon, mon) + "-"

    return re.sub(r"-(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)-", repl, s, flags=re.IGNORECASE)


def parse_datetime_es(dt_str: str) -> Optional[pd.Timestamp]:
    """
    Parsea fechas tipo '03-feb-2026 23:03:59' con dayfirst=True.
    Devuelve pd.Timestamp o None.
    """
    dt_str = (dt_str or "").strip()
    if not dt_str:
        return None

    dt_str2 = month_map_es(dt_str)
    try:
        dt = dtparser.parse(dt_str2, dayfirst=True)
        return pd.Timestamp(dt)
    except Exception:
        return None


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    # rename por coincidencia exacta
    rename = {k: v for k, v in COL_MAP.items() if k in df.columns}
    df = df.rename(columns=rename)

    # asegurar columnas mínimas
    for c in ["tipo", "codigo", "fecha", "contador", "firmware", "ayuda"]:
        if c not in df.columns:
            df[c] = ""

    return df


def parse_pasted_table(text: str) -> pd.DataFrame:
    """
    Entrada: texto pegado desde el portal (tabulado con encabezados).
    Salida: DataFrame con columnas normalizadas y parseadas:
      - tipo, codigo, fecha, contador, firmware, ayuda
      - fecha_dt (Timestamp)
      - contador_num (float/Int coercible)
    """
    text = (text or "").strip()
    if not text:
        return pd.DataFrame()

    # Leemos como TSV. dtype=str para evitar que pandas “adivine” tipos raros.
    try:
        df = pd.read_csv(io.StringIO(text), sep="\t", dtype=str, engine="python")
    except Exception:
        # fallback: algunos copiados vienen con múltiples espacios en vez de TAB
        try:
            df = pd.read_csv(io.StringIO(text), sep=r"\s{2,}", dtype=str, engine="python")
        except Exception:
            return pd.DataFrame()

    df = _normalize_columns(df)

    # Limpieza base
    df["tipo"] = df["tipo"].fillna("").astype(str).str.strip()
    df["codigo"] = df["codigo"].fillna("").astype(str).str.strip()
    df["fecha"] = df["fecha"].fillna("").astype(str).str.strip()
    df["firmware"] = df["firmware"].fillna("").astype(str).str.strip()
    df["ayuda"] = df["ayuda"].fillna("").astype(str).str.strip()

    # Parse fecha + contador
    df["fecha_dt"] = df["fecha"].apply(parse_datetime_es)
    df["contador_num"] = pd.to_numeric(df["contador"], errors="coerce")

    # Filtrar basura (filas sin fecha válida)
    df = df[df["fecha_dt"].notna()].copy()

    # Orden temporal
    df = df.sort_values("fecha_dt").reset_index(drop=True)

    return df
