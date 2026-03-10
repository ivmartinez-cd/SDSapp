# Exportador Excel (openpyxl)
# app/excel_report.py
"""
Generación del reporte Excel (openpyxl).

Responsabilidad:
- Crear el workbook
- Hoja Resumen
- Hoja Eventos
- Hoja Incidentes
- Aplicar formatos y colores
- Devolver bytes para descarga

No contiene lógica de clasificación ni de incidentes.
"""

import io
from typing import Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment
from openpyxl.utils.dataframe import dataframe_to_rows

from config import FILL_HEADER
from styling import excel_fill_for_sev, safe_for_excel


def make_excel_report(
    df_events: pd.DataFrame,
    df_incidents: Optional[pd.DataFrame] = None,
) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)

    header_font = Font(bold=True)
    center = Alignment(vertical="top", wrap_text=True)

    # ==================================================
    # Hoja: Resumen
    # ==================================================
    ws = wb.create_sheet("Resumen")

    total = len(df_events)
    err = int((df_events["tipo"].str.lower() == "error").sum())
    warn = int((df_events["tipo"].str.lower() == "warning").sum())
    info = int((df_events["tipo"].str.lower() == "info").sum())

    sev_counts = df_events.get("severidad", pd.Series([], dtype=str)).value_counts()

    rows = [
        ["Métrica", "Valor"],
        ["Total eventos", total],
        ["Errores", err],
        ["Warnings", warn],
        ["Info", info],
    ]

    for sev in ["CRITICO", "ALTO", "MEDIO", "INFO"]:
        if sev in sev_counts:
            rows.append([f"Severidad {sev}", int(sev_counts[sev])])

    if df_incidents is not None and not df_incidents.empty:
        rows.append(["Incidentes (Warn+Err)", int(len(df_incidents))])

        if "Requiere técnico" in df_incidents.columns:
            req = int((df_incidents["Requiere técnico"].astype(str).str.lower() == "sí").sum())
            rows.append(["Incidentes con técnico sugerido", req])

    for r_idx, r in enumerate(rows, start=1):
        ws.append([safe_for_excel(x) for x in r])
        if r_idx == 1:
            for c in (1, 2):
                cell = ws.cell(row=r_idx, column=c)
                cell.font = header_font
                cell.fill = FILL_HEADER
                cell.alignment = center

    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 22

    # ==================================================
    # Hoja: Eventos
    # ==================================================
    ws = wb.create_sheet("Eventos")

    show_cols = [
        "tipo",
        "codigo",
        "fecha",
        "contador",
        "firmware",
        "categoria",
        "severidad",
        "incidente_id",
        "ayuda",
    ]

    df_out = df_events.copy()
    if "incidente_id" in df_out.columns:
        df_out["incidente_id"] = pd.to_numeric(df_out["incidente_id"], errors="coerce").astype("Int64")

    df_out = df_out[[c for c in show_cols if c in df_out.columns]]

    for r_idx, row in enumerate(dataframe_to_rows(df_out, index=False, header=True), start=1):
        ws.append([safe_for_excel(x) for x in row])

        if r_idx == 1:
            for c in range(1, len(df_out.columns) + 1):
                cell = ws.cell(row=r_idx, column=c)
                cell.font = header_font
                cell.fill = FILL_HEADER
                cell.alignment = center
        else:
            sev = df_out.iloc[r_idx - 2].get("severidad", "INFO")
            fill = excel_fill_for_sev(sev)
            for c in range(1, len(df_out.columns) + 1):
                cell = ws.cell(row=r_idx, column=c)
                cell.fill = fill
                cell.alignment = center

    widths = [12, 14, 22, 18, 18, 22, 12, 14, 80]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    # ==================================================
    # Hoja: Incidentes
    # ==================================================
    ws = wb.create_sheet("Incidentes")

    if df_incidents is None or df_incidents.empty:
        ws.append(["No se detectaron incidentes con los parámetros actuales."])
    else:
        inc = df_incidents.copy()

        # Formatear fechas
        for col in ("Inicio", "Fin"):
            if col in inc.columns:
                inc[col] = pd.to_datetime(inc[col], errors="coerce").dt.strftime("%d-%m-%Y %H:%M:%S")

        for r_idx, row in enumerate(dataframe_to_rows(inc, index=False, header=True), start=1):
            ws.append([safe_for_excel(x) for x in row])

            if r_idx == 1:
                for c in range(1, len(inc.columns) + 1):
                    cell = ws.cell(row=r_idx, column=c)
                    cell.font = header_font
                    cell.fill = FILL_HEADER
                    cell.alignment = center
            else:
                sev = inc.iloc[r_idx - 2].get("Severidad máx", "INFO")
                fill = excel_fill_for_sev(sev)
                for c in range(1, len(inc.columns) + 1):
                    cell = ws.cell(row=r_idx, column=c)
                    cell.fill = fill
                    cell.alignment = center

        for col in range(1, len(inc.columns) + 1):
            ws.column_dimensions[chr(64 + col)].width = 26

    # ==================================================
    # Export
    # ==================================================
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
