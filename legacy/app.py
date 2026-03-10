import io
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from typing import Optional, List, Dict, Tuple

import pandas as pd
import streamlit as st
from dateutil import parser as dtparser

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils.dataframe import dataframe_to_rows


# =========================
# Config
# =========================
INCIDENT_WINDOWS_MIN = [10, 15, 30]

SEVERITY_ORDER = {"CRITICO": 3, "ALTO": 2, "MEDIO": 1, "INFO": 0}

# Colores (Excel + tabla)
FILL_RED = PatternFill("solid", fgColor="FFF2CC")  # suave: podés ajustar
FILL_CRIT = PatternFill("solid", fgColor="FFC7CE")  # rojo suave
FILL_HIGH = PatternFill("solid", fgColor="FFEB9C")  # naranja suave
FILL_MED  = PatternFill("solid", fgColor="C6EFCE")  # verde suave (para medio lo dejamos verdoso claro)
FILL_INFO = PatternFill("solid", fgColor="D9E1F2")  # azul gris

# Para streamlit dataframe styler (CSS)
CSS_CRIT = "background-color: #ffc7ce;"
CSS_HIGH = "background-color: #ffeb9c;"
CSS_MED  = "background-color: #c6efce;"
CSS_INFO = "background-color: #d9e1f2;"


@dataclass
class Rule:
    category: str
    severity: str


def month_map_es(s: str) -> str:
    """
    Convierte '03-feb-2026 23:03:59' a '03-Feb-2026 23:03:59' (o a numero)
    Soporta: ene, feb, mar, abr, may, jun, jul, ago, sep, oct, nov, dic
    """
    m = {
        "ene": "jan", "feb": "feb", "mar": "mar", "abr": "apr", "may": "may", "jun": "jun",
        "jul": "jul", "ago": "aug", "sep": "sep", "oct": "oct", "nov": "nov", "dic": "dec",
    }
    # reemplaza -ene- por -jan-
    def repl(match):
        mon = match.group(1).lower()
        return "-" + m.get(mon, mon) + "-"
    return re.sub(r"-(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)-", repl, s, flags=re.IGNORECASE)


def parse_datetime_es(dt_str: str) -> Optional[datetime]:
    dt_str = (dt_str or "").strip()
    if not dt_str:
        return None
    dt_str2 = month_map_es(dt_str)
    # dayfirst=True por formato 03-feb-2026
    try:
        return dtparser.parse(dt_str2, dayfirst=True)
    except Exception:
        return None


def classify_event(code: str, event_type: str) -> Rule:
    """
    Regla base por familia de código + tipo de evento.
    Ajustable.
    """
    code = (code or "").strip()

    # default
    category = "Other"
    severity = "INFO" if (event_type or "").strip().lower() == "info" else "MEDIO"

    # familias críticas
    if re.match(r"^(49)\.", code):
        category, severity = "Firmware", "CRITICO"
    elif re.match(r"^(98)\.", code):
        category, severity = "Firmware", "CRITICO"
    elif re.match(r"^(33)\.", code):
        category, severity = "Storage/Formatter", "CRITICO"
    elif re.match(r"^(10)\.", code):
        category, severity = "Fuser", "CRITICO"
    elif re.match(r"^(13)\.", code):
        category, severity = "Jam/Paper", "ALTO"
    elif re.match(r"^(60)\.", code):
        category, severity = "Tray/Pickup", "ALTO"
    elif re.match(r"^(41)\.", code):
        category, severity = "Misprint/Paper", "MEDIO"
    elif re.match(r"^(42)\.", code):
        category, severity = "System", "MEDIO"
    elif re.match(r"^(31)\.", code):
        category, severity = "ADF/Feeder", "ALTO"
    elif re.match(r"^(99)\.", code):
        category, severity = "Firmware/Upgrade", "MEDIO"
    elif re.match(r"^(40)\.", code):
        category, severity = "USB/Accessory", "INFO"
    elif re.match(r"^(34)\.", code):
        category, severity = "Heartbeat/Info", "INFO"
    else:
        # si es Warning/Error pero no matchea, marcamos como MEDIO por defecto
        if (event_type or "").strip().lower() in ("warning", "error"):
            category, severity = "Other", "MEDIO"

    # Si el tipo es Error y venía INFO, subimos a MEDIO mínimo
    if (event_type or "").strip().lower() == "error" and severity == "INFO":
        severity = "MEDIO"

    return Rule(category=category, severity=severity)


def parse_pasted_table(text: str) -> pd.DataFrame:
    """
    Espera texto tabulado con encabezados:
    Tipo de evento | Código de evento | Fecha de evento | N.º total de impresiones | Versión del firmware | Ayuda
    """
    text = (text or "").strip()
    if not text:
        return pd.DataFrame()

    # pandas read_csv con separador TAB
    df = pd.read_csv(io.StringIO(text), sep="\t", dtype=str)
    df.columns = [c.strip() for c in df.columns]

    # Normalizar nombres esperados (si cambian mínimamente)
    col_map = {
        "Tipo de evento": "tipo",
        "Código de evento": "codigo",
        "Fecha de evento": "fecha",
        "N.º total de impresiones": "contador",
        "Versión del firmware": "firmware",
        "Ayuda": "ayuda",
    }
    # aplicar mapping por match exacto
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    # columnas mínimas
    for c in ["tipo", "codigo", "fecha", "contador", "firmware", "ayuda"]:
        if c not in df.columns:
            df[c] = ""

    # parse fecha + contador
    df["fecha_dt"] = df["fecha"].apply(parse_datetime_es)
    df["contador_num"] = pd.to_numeric(df["contador"], errors="coerce")

    # limpieza
    df["tipo"] = df["tipo"].fillna("").str.strip()
    df["codigo"] = df["codigo"].fillna("").str.strip()
    df["firmware"] = df["firmware"].fillna("").str.strip()
    df["ayuda"] = df["ayuda"].fillna("").astype(str).str.strip()

    # descartar filas sin fecha (si hubiera basura)
    df = df[df["fecha_dt"].notna()].copy()
    df = df.sort_values("fecha_dt").reset_index(drop=True)

    # clasificar
    rules = df.apply(lambda r: classify_event(r["codigo"], r["tipo"]), axis=1)
    df["categoria"] = [x.category for x in rules]
    df["severidad"] = [x.severity for x in rules]
    df["sev_rank"] = df["severidad"].map(SEVERITY_ORDER).fillna(0).astype(int)

    return df


def build_incidents(df: pd.DataFrame, window_minutes: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Incidentes se forman con filas tipo Warning/Error.
    Regla: si entre un Warning/Error y el siguiente Warning/Error pasan <= window_minutes, mismo incidente.
    """
    if df.empty:
        return df.copy(), pd.DataFrame()

    dfe = df.copy()

    is_incident_event = dfe["tipo"].str.lower().isin(["warning", "error"])
    dfe["incidente_id"] = pd.NA

    sub = dfe[is_incident_event].copy()
    if sub.empty:
        # No hay incidentes: devolvemos sin incidentes
        return dfe, pd.DataFrame()

    sub = sub.sort_values("fecha_dt").reset_index()

    inc_id = 1
    sub.loc[0, "incidente_id"] = inc_id
    for i in range(1, len(sub)):
        dt_prev = sub.loc[i - 1, "fecha_dt"]
        dt_cur = sub.loc[i, "fecha_dt"]
        if dt_cur - dt_prev <= timedelta(minutes=window_minutes):
            sub.loc[i, "incidente_id"] = inc_id
        else:
            inc_id += 1
            sub.loc[i, "incidente_id"] = inc_id

    # asignar al df original
    dfe.loc[sub["index"].values, "incidente_id"] = sub["incidente_id"].values

    # resumen incidentes
    g = dfe[is_incident_event].groupby("incidente_id", dropna=True)

    inc = pd.DataFrame({
        "Incidente": g.size().index.astype(int),
        "Inicio": g["fecha_dt"].min().values,
        "Fin": g["fecha_dt"].max().values,
        "Eventos (Warn+Err)": g.size().values,
        "Errores": g.apply(lambda x: (x["tipo"].str.lower() == "error").sum()).values,
        "Warnings": g.apply(lambda x: (x["tipo"].str.lower() == "warning").sum()).values,
        "Severidad máx": g["sev_rank"].max().values,
        "Categoría principal": g["categoria"].agg(lambda s: s.value_counts().index[0]).values,
        "Código top": g["codigo"].agg(lambda s: s.value_counts().index[0]).values,
        "Contador inicio": g["contador_num"].min().values,
        "Contador fin": g["contador_num"].max().values,
    })

    # mapear severidad máx rank -> label
    rev = {v: k for k, v in SEVERITY_ORDER.items()}
    inc["Severidad máx"] = inc["Severidad máx"].map(rev).fillna("INFO")

    # Impresiones desde el incidente anterior (usa contador fin previo)
    inc = inc.sort_values("Inicio").reset_index(drop=True)
    inc["Impresiones desde incidente anterior"] = None
    prev_last = None
    for i in range(len(inc)):
        first_counter = inc.loc[i, "Contador inicio"]
        if pd.notna(first_counter) and prev_last is not None and pd.notna(prev_last):
            inc.loc[i, "Impresiones desde incidente anterior"] = int(first_counter - prev_last)
        prev_last = inc.loc[i, "Contador fin"]

    # duración
    inc["Duración (min)"] = ((inc["Fin"] - inc["Inicio"]) / pd.Timedelta(minutes=1)).round(1)

    return dfe, inc


def style_rows_by_sev(row) -> List[str]:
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


def excel_fill_for_sev(sev: str) -> PatternFill:
    if sev == "CRITICO":
        return FILL_CRIT
    if sev == "ALTO":
        return FILL_HIGH
    if sev == "MEDIO":
        return FILL_MED
    return FILL_INFO

def safe_for_excel(v):
    """
    Convierte valores pandas (pd.NA / NaT) a None para que openpyxl no explote.
    También convierte numpy scalars a Python nativos.
    """
    try:
        # pd.isna cubre pd.NA, NaN, NaT
        if pd.isna(v):
            return None
    except Exception:
        pass

    # convertir numpy -> python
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



def make_excel_report(df_events: pd.DataFrame, df_inc: pd.DataFrame) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)

    header_font = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="BDD7EE")
    center = Alignment(vertical="top", wrap_text=True)

    # -----------------
    # Hoja Resumen
    # -----------------
    ws = wb.create_sheet("Resumen")

    total = len(df_events)
    err = (df_events["tipo"].str.lower() == "error").sum()
    warn = (df_events["tipo"].str.lower() == "warning").sum()
    info = (df_events["tipo"].str.lower() == "info").sum()

    crit = (df_events["severidad"] == "CRITICO").sum()
    high = (df_events["severidad"] == "ALTO").sum()
    med = (df_events["severidad"] == "MEDIO").sum()
    infsev = (df_events["severidad"] == "INFO").sum()

    rows = [
        ["Métrica", "Valor"],
        ["Total eventos", int(total)],
        ["Errores", int(err)],
        ["Warnings", int(warn)],
        ["Info", int(info)],
        ["CRITICO", int(crit)],
        ["ALTO", int(high)],
        ["MEDIO", int(med)],
        ["INFO", int(infsev)],
        ["Incidentes (Warn+Err)", int(len(df_inc)) if not df_inc.empty else 0],
    ]

    for r in rows:
        ws.append(r)

    # formato header
    ws["A1"].font = header_font
    ws["B1"].font = header_font
    ws["A1"].fill = header_fill
    ws["B1"].fill = header_fill
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 28

    # Top códigos
    ws.append([])
    ws.append(["Top códigos (Error+Warning)", "Cantidad"])
    ws["A13"].font = header_font
    ws["B13"].font = header_font
    ws["A13"].fill = header_fill
    ws["B13"].fill = header_fill

    top = df_events[df_events["tipo"].str.lower().isin(["error", "warning"])] \
        .groupby("codigo").size().sort_values(ascending=False).head(10)

    for code, cnt in top.items():
        ws.append([code, int(cnt)])

    # -----------------
    # Hoja Eventos
    # -----------------
    ws = wb.create_sheet("Eventos")

    show_cols = [
        "tipo", "codigo", "fecha", "contador", "firmware", "categoria", "severidad", "incidente_id", "ayuda"
    ]
    df_out = df_events.copy()
    df_out["incidente_id"] = pd.to_numeric(df_out["incidente_id"], errors="coerce").astype("Int64")
    df_out = df_out[show_cols].copy()

    for r_idx, row in enumerate(dataframe_to_rows(df_out, index=False, header=True), start=1):
        ws.append([safe_for_excel(x) for x in row])
        if r_idx == 1:
            for c in range(1, len(show_cols) + 1):
                cell = ws.cell(row=r_idx, column=c)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = center
        else:
            sev = df_out.iloc[r_idx - 2]["severidad"]
            fill = excel_fill_for_sev(sev)
            for c in range(1, len(show_cols) + 1):
                cell = ws.cell(row=r_idx, column=c)
                cell.fill = fill
                cell.alignment = center

    widths = [14, 12, 22, 18, 18, 18, 12, 12, 70]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    # -----------------
    # Hoja Incidentes
    # -----------------
    ws = wb.create_sheet("Incidentes")
    if df_inc.empty:
        ws.append(["No se detectaron incidentes con los parámetros actuales."])
    else:
        inc = df_inc.copy()
        # Formateo de datetime
        inc["Inicio"] = pd.to_datetime(inc["Inicio"]).dt.strftime("%d-%m-%Y %H:%M:%S")
        inc["Fin"] = pd.to_datetime(inc["Fin"]).dt.strftime("%d-%m-%Y %H:%M:%S")

        for r_idx, row in enumerate(dataframe_to_rows(inc, index=False, header=True), start=1):
            ws.append([safe_for_excel(x) for x in row])
            if r_idx == 1:
                for c in range(1, len(inc.columns) + 1):
                    cell = ws.cell(row=r_idx, column=c)
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = center
            else:
                sev = inc.iloc[r_idx - 2]["Severidad máx"]
                fill = excel_fill_for_sev(sev)
                for c in range(1, len(inc.columns) + 1):
                    cell = ws.cell(row=r_idx, column=c)
                    cell.fill = fill
                    cell.alignment = center

        for col in range(1, len(inc.columns) + 1):
            ws.column_dimensions[chr(64 + col)].width = 24

    # export bytes
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
def build_narrative_summary(df_events: pd.DataFrame, df_inc: pd.DataFrame, window_minutes: int) -> str:
    if df_events.empty:
        return "No hay datos para analizar."

    last_event_dt = df_events["fecha_dt"].max()
    first_event_dt = df_events["fecha_dt"].min()

    ew = df_events[df_events["tipo"].str.lower().isin(["error", "warning"])].copy()
    infos = df_events[df_events["tipo"].str.lower().eq("info")].copy()

    last_ew_dt = ew["fecha_dt"].max() if not ew.empty else None
    last_ew_code = None
    if not ew.empty:
        last_ew_row = ew.sort_values("fecha_dt").iloc[-1]
        last_ew_code = last_ew_row["codigo"]

    # Contador: evolución después del último error/warning
    delta_prints = None
    if last_ew_dt is not None:
        after = df_events[df_events["fecha_dt"] > last_ew_dt].copy()
        if not after.empty:
            c0 = pd.to_numeric(ew.sort_values("fecha_dt").iloc[-1]["contador_num"], errors="coerce")
            c1 = pd.to_numeric(after["contador_num"].max(), errors="coerce")
            if pd.notna(c0) and pd.notna(c1):
                delta_prints = int(c1 - c0)

    # ¿Hubo actividad Info después del último E/W?
    info_after = 0
    if last_ew_dt is not None:
        info_after = int((infos["fecha_dt"] > last_ew_dt).sum())

    lines = []
    lines.append(f"Ventana de incidente: {window_minutes} min.")
    lines.append(
        f"Rango del log: {first_event_dt.strftime('%d-%m-%Y %H:%M:%S')} → {last_event_dt.strftime('%d-%m-%Y %H:%M:%S')}."
    )

    if ew.empty:
        lines.append("✅ No se detectaron eventos Warning/Error en todo el rango del log.")
    else:
        lines.append(f"Último Warning/Error: {last_ew_dt.strftime('%d-%m-%Y %H:%M:%S')} (código {last_ew_code}).")
        lines.append(f"Incidentes detectados (Warn+Err): {len(df_inc) if not df_inc.empty else 0}.")

        if last_ew_dt < last_event_dt:
            lines.append("✅ No hubo nuevos Warning/Error luego del último incidente dentro del rango del log.")
        else:
            lines.append("⚠️ El último Warning/Error coincide con el último evento del log (podría faltar data posterior).")

        if info_after > 0:
            lines.append(
                f"Se registraron {info_after} eventos Info posteriores al último Warning/Error (continuidad de registro probable)."
            )
        else:
            lines.append("⚠️ No hay eventos Info posteriores al último Warning/Error (posible corte del log/export o equipo offline).")

        if delta_prints is not None:
            if delta_prints >= 0:
                lines.append(
                    f"Contador: ~{delta_prints} impresiones posteriores al último Warning/Error sin nuevas fallas detectadas."
                )
            else:
                lines.append("⚠️ El contador parece haber retrocedido (posible reset/cambio de equipo o dato inconsistente).")
        else:
            lines.append("ℹ️ No se pudo calcular 'impresiones desde la última falla' (faltan contadores válidos después del último E/W).")

    lines.append("")
    lines.append("Puntos de atención:")
    lines.append("- Si el log fue exportado hoy, el 'Último evento' debería estar cerca del momento de exportación.")
    lines.append("- Si no hay actividad Info después del último Error/Warning, validar si el equipo quedó apagado o si el export quedó incompleto.")
    lines.append("- Si el contador sube después del último incidente, es señal fuerte de estabilidad operativa.")

    return "\n".join(lines)


# =========================
# UI
# =========================
st.set_page_config(page_title="Analizador de fallas de impresora", layout="wide")

st.title("Analizador de fallas de impresora (logs)")

with st.expander("Pegá el texto aquí (tal cual lo copia el botón)"):
    sample = "Tipo de evento\tCódigo de evento\tFecha de evento\tN.º total de impresiones\tVersión del firmware\tAyuda\n" \
             "Error\t10.23.15\t20-ene-2026 15:47:06\t44101\t2509087_000074\tThe fuser is either not installed...\n"
    text = st.text_area("Texto pegado (TAB)", height=260, value="", placeholder=sample)

colA, colB, colC = st.columns([1, 1, 2])
with colA:
    window = st.select_slider(
        "Ventana para agrupar incidentes (min)",
        options=INCIDENT_WINDOWS_MIN,
        value=15
    )
with colB:
    st.caption("Se agrupan Warning+Error si la separación entre eventos es <= ventana.")
with colC:
    run = st.button("Analizar", type="primary", use_container_width=True)

if run:
    df = parse_pasted_table(text)

    if df.empty:
        st.error("No pude parsear la tabla. Verificá que esté pegada con TAB y con encabezados.")
        st.stop()

    df2, incidents = build_incidents(df, window_minutes=window)
    summary = build_narrative_summary(df2, incidents, window_minutes=window)
    st.subheader("Resumen automático")
    st.text(summary)
    st.divider()


    # KPIs
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Eventos", len(df2))
    c2.metric("Errores", int((df2["tipo"].str.lower() == "error").sum()))
    c3.metric("Warnings", int((df2["tipo"].str.lower() == "warning").sum()))
    c4.metric("Incidentes", int(len(incidents)) if not incidents.empty else 0)
    if not incidents.empty and incidents["Impresiones desde incidente anterior"].notna().any():
        # mostramos promedio de impresiones entre incidentes (ignorando NaN)
        avg_delta = incidents["Impresiones desde incidente anterior"].dropna().astype(float).mean()
        c5.metric("Prom. impresiones entre incidentes", f"{avg_delta:,.0f}".replace(",", "."))
    else:
        c5.metric("Prom. impresiones entre incidentes", "—")

    st.divider()

    # Gráficos
    left, right = st.columns([1, 1])

    # barras por categoría (Error+Warning)
    ew = df2[df2["tipo"].str.lower().isin(["error", "warning"])].copy()
    cat_counts = ew.groupby("categoria").size().sort_values(ascending=False).reset_index(name="cantidad")
    with left:
        st.subheader("Errores+Warnings por categoría")
        st.bar_chart(cat_counts.set_index("categoria")["cantidad"])

    # timeline por día (Error+Warning)
    with right:
        st.subheader("Timeline de incidentes / eventos (por día)")
        tmp = ew.copy()
        tmp["dia"] = pd.to_datetime(tmp["fecha_dt"]).dt.date
        day_counts = tmp.groupby("dia").size().reset_index(name="cantidad").sort_values("dia")
        st.line_chart(day_counts.set_index("dia")["cantidad"])

    st.divider()

    # Tabla eventos coloreada
    st.subheader("Eventos (coloreados por severidad)")

    show_cols = ["tipo", "codigo", "fecha", "contador", "firmware", "categoria", "severidad", "incidente_id", "ayuda"]
    view = df2.copy()
    view["incidente_id"] = view["incidente_id"].astype("Int64")
    view = view[show_cols].copy()

    st.dataframe(
        view.style.apply(style_rows_by_sev, axis=1),
        use_container_width=True,
        height=520
    )

    # Tabla incidentes
    st.subheader("Incidentes detectados (Warning+Error)")
    if incidents.empty:
        st.info("No se detectaron incidentes con esta configuración.")
    else:
        inc_view = incidents.copy()
        inc_view["Inicio"] = pd.to_datetime(inc_view["Inicio"]).dt.strftime("%d-%m-%Y %H:%M:%S")
        inc_view["Fin"] = pd.to_datetime(inc_view["Fin"]).dt.strftime("%d-%m-%Y %H:%M:%S")
        st.dataframe(inc_view, use_container_width=True, height=360)

    # Export Excel
    st.divider()
    today_str = date.today().isoformat()
    filename = f"reporte_fallas_{today_str}.xlsx"
    xls_bytes = make_excel_report(df2, incidents)

    st.download_button(
        label=f"Descargar Excel ({filename})",
        data=xls_bytes,
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True
    )

    
