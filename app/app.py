# Streamlit UI (orquestación)
# app/app.py

import streamlit as st
import pandas as pd
from datetime import date

from config import load_policy
from parsing import parse_pasted_table
from classification import classify_event, reload_codes
from incidents import build_incidents, decide_service_needed
from summary import build_narrative_summary
from styling import style_rows_by_sev
from excel_report import make_excel_report

# =========================
# Policy (config editable)
# =========================
POLICY = load_policy()
INCIDENT_WINDOWS_MIN = POLICY["incidents"]["window_minutes_options"]
DEFAULT_WINDOW = POLICY["incidents"]["window_minutes_default"]

# =========================
# Page config
# =========================
st.set_page_config(
    page_title="Analizador de fallas de impresora",
    layout="wide",
)

st.title("🖨️ Analizador de fallas de impresora (logs)")

from pathlib import Path
from ui_config_sidebar import render_sidebar_config
from classification import reload_codes  # si ya lo agregaste

APP_DIR = Path(__file__).resolve().parent

codes_changed, policy_changed = render_sidebar_config(APP_DIR)
if codes_changed:
    reload_codes()
if policy_changed:
    st.info("Política actualizada. Podés volver a ejecutar el análisis.")




# =========================
# SIDEBAR: editors JSON (codes + policy)
# =========================


# =========================
# Input
# =========================
with st.expander("📋 Pegá el texto aquí (tal cual lo copia el botón)", expanded=True):
    sample = (
        "Tipo de evento\tCódigo de evento\tFecha de evento\tN.º total de impresiones\tVersión del firmware\tAyuda\n"
        "Warning\t10.00.58\t16-ene-2026 23:21:01\t211336\t2502087_007707\tErrors in the 10.* family...\n"
    )
    text = st.text_area(
        "Texto pegado (TAB)",
        height=260,
        value="",
        placeholder=sample,
    )

colA, colB, colC = st.columns([1, 1, 2])
with colA:
    window = st.select_slider(
        "Ventana para agrupar incidentes (min)",
        options=INCIDENT_WINDOWS_MIN,
        value=DEFAULT_WINDOW,
    )

with colB:
    st.caption("Warning/Error cercanos en el tiempo se agrupan en un mismo incidente.")

with colC:
    run = st.button("▶ Analizar", type="primary", width="stretch")

# =========================
# Processing
# =========================
if run:
    # -------- Parse --------
    df = parse_pasted_table(text)
    if df.empty:
        st.error("No se pudo parsear la tabla.")
        st.stop()

    # -------- Classification (con SDS) --------
    rules = df.apply(lambda r: classify_event(r["codigo"], r["tipo"]), axis=1)

    df["categoria"] = [r.category for r in rules]
    df["severidad"] = [r.severity for r in rules]
    df["titulo"] = [r.title for r in rules]
    df["sds_url"] = [
        (r.sds_links[0]["url"] if r.sds_links else "")
        for r in rules
    ]

    sev_rank_map = {"CRITICO": 3, "ALTO": 2, "MEDIO": 1, "INFO": 0}
    df["sev_rank"] = df["severidad"].map(sev_rank_map).fillna(0).astype(int)

    # -------- Incidents --------
    df2, incidents = build_incidents(df, window_minutes=window)

    # -------- Decide service --------
    if not incidents.empty:
        incidents = decide_service_needed(df2, incidents, policy=POLICY)

    # -------- Summary --------
    summary = build_narrative_summary(df2, incidents, window_minutes=window)
    st.subheader("🧠 Resumen automático")
    st.text(summary)
    st.divider()

    # =========================
    # KPIs
    # =========================
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Eventos", len(df2))
    c2.metric("Errores", int((df2["tipo"].str.lower() == "error").sum()))
    c3.metric("Warnings", int((df2["tipo"].str.lower() == "warning").sum()))
    c4.metric("Incidentes", int(len(incidents)) if not incidents.empty else 0)

    st.divider()

    # =========================
    # Tables
    # =========================
    st.subheader("📄 Eventos (con contexto técnico)")

    show_cols = [
        "tipo",
        "codigo",
        "titulo",
        "categoria",
        "severidad",
        "fecha",
        "contador",
        "incidente_id",
        "ayuda",
    ]

    view = df2.copy()
    if "incidente_id" in view.columns:
        view["incidente_id"] = view["incidente_id"].astype("Int64")

    view = view[[c for c in show_cols if c in view.columns]]

    st.dataframe(
        view.style.apply(style_rows_by_sev, axis=1),
        use_container_width=True,
        height=520,
    )

    # =========================
    # SDS Links
    # =========================
    sds_rows = df2[df2["sds_url"].astype(bool)][["codigo", "titulo", "sds_url"]].drop_duplicates()

    if not sds_rows.empty:
        with st.expander("📘 Documentación técnica (SDS / Procedimientos)", expanded=False):
            for _, r in sds_rows.iterrows():
                label = f"{r['codigo']} – {r['titulo']}"
                st.markdown(f"- **[{label}]({r['sds_url']})**")


    # =========================
    # Incidents table
    # =========================
    st.subheader("📦 Incidentes detectados")
    if incidents.empty:
        st.info("No se detectaron incidentes.")
    else:
        inc_view = incidents.copy()
        for col in ("Inicio", "Fin"):
            if col in inc_view.columns:
                inc_view[col] = pd.to_datetime(inc_view[col]).dt.strftime("%d-%m-%Y %H:%M:%S")

        st.dataframe(inc_view, use_container_width=True, height=360)

    # =========================
    # Export Excel
    # =========================
    st.divider()
    filename = f"reporte_fallas_{date.today().isoformat()}.xlsx"
    xls_bytes = make_excel_report(df2, incidents)

    st.download_button(
        label=f"⬇️ Descargar Excel ({filename})",
        data=xls_bytes,
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )
