# Resumen narrativo automático
# app/summary.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import pandas as pd


@dataclass
class SummaryConfig:
    """
    Config del resumen narrativo.
    """
    window_minutes: int = 15
    now: Optional[datetime] = None  # si no se pasa, usa datetime.now()


def _fmt_dt(dt: Optional[pd.Timestamp]) -> str:
    if dt is None or pd.isna(dt):
        return "—"
    try:
        return pd.to_datetime(dt).strftime("%d-%m-%Y %H:%M:%S")
    except Exception:
        return str(dt)


def _safe_int(x):
    try:
        if pd.isna(x):
            return None
        return int(x)
    except Exception:
        return None


def build_narrative_summary(
    df_events: pd.DataFrame,
    df_incidents: pd.DataFrame,
    window_minutes: int,
) -> str:
    """
    Resumen textual para mostrar en Streamlit.

    Requiere que df_events tenga:
      - fecha_dt (datetime)
      - tipo (str)
      - codigo (str)
      - contador_num (num)
      - categoria (str)
      - severidad (str)

    df_incidents puede tener:
      - 'Requiere técnico' (Sí/No)
      - 'Motivo'
    """
    if df_events is None or df_events.empty:
        return "No hay datos para analizar."

    df = df_events.copy()
    df["fecha_dt"] = pd.to_datetime(df["fecha_dt"], errors="coerce")
    df = df[df["fecha_dt"].notna()].sort_values("fecha_dt")

    first_event_dt = df["fecha_dt"].min()
    last_event_dt = df["fecha_dt"].max()

    ew = df[df["tipo"].str.lower().isin(["error", "warning"])].copy()
    infos = df[df["tipo"].str.lower().eq("info")].copy()

    last_ew_dt = ew["fecha_dt"].max() if not ew.empty else None
    last_ew_code = None
    last_ew_cat = None
    last_ew_sev = None

    if not ew.empty:
        last_ew_row = ew.sort_values("fecha_dt").iloc[-1]
        last_ew_code = (last_ew_row.get("codigo") or "").strip()
        last_ew_cat = (last_ew_row.get("categoria") or "").strip()
        last_ew_sev = (last_ew_row.get("severidad") or "").strip()

    # Contador: impresiones posteriores al último W/E (si hay datos posteriores)
    delta_prints = None
    if last_ew_dt is not None:
        after = df[df["fecha_dt"] > last_ew_dt].copy()
        if not after.empty:
            c0 = pd.to_numeric(ew.sort_values("fecha_dt").iloc[-1].get("contador_num"), errors="coerce")
            c1 = pd.to_numeric(after["contador_num"].max(), errors="coerce")
            if pd.notna(c0) and pd.notna(c1):
                delta_prints = int(c1 - c0)

    # ¿Hubo Info después del último W/E?
    info_after = 0
    if last_ew_dt is not None and not infos.empty:
        info_after = int((infos["fecha_dt"] > last_ew_dt).sum())

    # ¿Cuántos eventos totales?
    total = len(df)
    err = int((df["tipo"].str.lower() == "error").sum())
    warn = int((df["tipo"].str.lower() == "warning").sum())
    info = int((df["tipo"].str.lower() == "info").sum())

    # Severidades
    sev_counts = df.get("severidad", pd.Series([], dtype=str)).fillna("").value_counts()

    # Incidentes
    inc_count = int(len(df_incidents)) if df_incidents is not None and not df_incidents.empty else 0

    # Tickets sugeridos (si existe la columna)
    require_count = None
    if df_incidents is not None and not df_incidents.empty and "Requiere técnico" in df_incidents.columns:
        require_count = int((df_incidents["Requiere técnico"].astype(str).str.strip().str.lower() == "sí").sum())

    lines = []
    lines.append(f"Ventana de incidente: {window_minutes} min.")
    lines.append(f"Rango del log: {_fmt_dt(first_event_dt)} → {_fmt_dt(last_event_dt)}.")
    lines.append("")
    lines.append("Resumen de volumen:")
    lines.append(f"- Total eventos: {total}")
    lines.append(f"- Error: {err} | Warning: {warn} | Info: {info}")

    # severidad (si existe)
    if not sev_counts.empty:
        lines.append("")
        lines.append("Severidad (conteo):")
        for k in ["CRITICO", "ALTO", "MEDIO", "INFO"]:
            if k in sev_counts.index:
                lines.append(f"- {k}: {int(sev_counts[k])}")

    lines.append("")
    if ew.empty:
        lines.append("✅ No se detectaron eventos Warning/Error en todo el rango del log.")
    else:
        lines.append(
            f"Último Warning/Error: {_fmt_dt(last_ew_dt)} | Código {last_ew_code} | Categoría {last_ew_cat} | Severidad {last_ew_sev}"
        )
        lines.append(f"Incidentes detectados (Warn+Err): {inc_count}")

        # ¿hubo más warning/error luego del último?
        if last_ew_dt is not None and last_ew_dt < last_event_dt:
            lines.append("✅ No hubo nuevos Warning/Error luego del último incidente dentro del rango del log.")
        else:
            lines.append("⚠️ El último Warning/Error coincide con el último evento del log (podría faltar data posterior).")

        # continuidad del registro
        if info_after > 0:
            lines.append(f"✅ Continuidad: hubo {info_after} eventos Info posteriores al último Warning/Error.")
        else:
            lines.append("⚠️ Continuidad: no hay eventos Info posteriores al último Warning/Error (posible corte del export o equipo offline).")

        # delta impresiones
        if delta_prints is not None:
            if delta_prints >= 0:
                lines.append(f"📈 Estabilidad: ~{delta_prints} impresiones posteriores al último Warning/Error sin nuevas fallas detectadas.")
            else:
                lines.append("⚠️ El contador parece haber retrocedido (posible reset/cambio de equipo o dato inconsistente).")
        else:
            lines.append("ℹ️ No se pudo calcular 'impresiones desde la última falla' (faltan contadores válidos después del último W/E).")

        # tickets sugeridos
        if require_count is not None:
            lines.append("")
            lines.append("Acción sugerida (asistencia técnica):")
            if require_count == 0:
                lines.append("✅ Ningún incidente cumple criterios fuertes para técnico (según política actual).")
            else:
                lines.append(f"⚠️ {require_count} incidente(s) cumplen criterios para abrir ticket a técnico (según política actual).")
                # mostrar el último que requiere técnico (si lo hay)
                req = df_incidents[df_incidents["Requiere técnico"].astype(str).str.lower().eq("sí")].copy()
                if not req.empty:
                    last_req = req.sort_values("Inicio").iloc[-1]
                    motivo = (last_req.get("Motivo") or "").strip()
                    lines.append(f"- Último incidente con técnico sugerido: #{_safe_int(last_req.get('Incidente'))} | Motivo: {motivo or '—'}")

    lines.append("")
    lines.append("Puntos de atención:")
    lines.append("- Si el log fue exportado hoy, el 'Último evento' debería estar cerca del momento de exportación.")
    lines.append("- Si no hay actividad Info después del último Error/Warning, validar si el equipo quedó apagado o si el export quedó incompleto.")
    lines.append("- Si el contador sube después del último incidente, es una señal fuerte de estabilidad operativa.")
    lines.append("- Ajustaremos la política de 'Requiere técnico' para que refleje tu operación real (esto impacta el ticket automático).")

    return "\n".join(lines)
