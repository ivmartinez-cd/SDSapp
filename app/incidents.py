# app/incidents.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional, Tuple, List

import pandas as pd


@dataclass
class ServicePolicy:
    """
    Política para decidir si un INCIDENTE amerita sugerir técnico.

    Regla principal:
    - SOLO evaluar incidentes dentro de las últimas recency_hours (default 72h),
      ancladas al último timestamp del log (max(fecha_dt)).
    """
    recency_hours: int = 72

    require_severities: Tuple[str, ...] = ("CRITICO", "ALTO")
    require_categories: Tuple[str, ...] = ("Firmware", "Storage/Formatter", "System")
    conditional_categories: Tuple[str, ...] = ("Jam/Paper", "Misprint/Paper", "Tray/Pickup", "ADF/Feeder")

    jam_min_events_to_require: int = 3
    repeat_window_hours: int = 48

    ignore_code_prefixes: Tuple[str, ...] = ("10.00.", "10.01.", "10.02.", "10.03.", "10.99.")
    force_require_code_prefixes: Tuple[str, ...] = ("10.23.", "49.", "98.", "33.", "42.")


def _to_dt(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce")


def _safe_int(x) -> Optional[int]:
    try:
        if pd.isna(x):
            return None
        return int(x)
    except Exception:
        return None


def _code_starts_with(code: str, prefixes: Tuple[str, ...]) -> bool:
    code = (code or "").strip()
    return any(code.startswith(p) for p in prefixes)


def build_incidents(df: pd.DataFrame, window_minutes: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Agrupa Warning/Error en incidentes según ventana temporal.
    Devuelve:
      - dfe: eventos con columna incidente_id
      - inc: tabla resumen por incidente
    """
    if df is None or df.empty:
        return (df.copy() if df is not None else pd.DataFrame()), pd.DataFrame()

    dfe = df.copy()

    dfe["fecha_dt"] = _to_dt(dfe.get("fecha_dt"))
    if "contador_num" in dfe.columns:
        dfe["contador_num"] = pd.to_numeric(dfe["contador_num"], errors="coerce")
    else:
        dfe["contador_num"] = pd.NA

    dfe["tipo"] = dfe.get("tipo", "").fillna("").astype(str)
    dfe["codigo"] = dfe.get("codigo", "").fillna("").astype(str)
    dfe["categoria"] = dfe.get("categoria", "").fillna("").astype(str)
    dfe["severidad"] = dfe.get("severidad", "").fillna("").astype(str)

    if "sev_rank" not in dfe.columns:
        sev_map = {"CRITICO": 3, "ALTO": 2, "MEDIO": 1, "INFO": 0}
        dfe["sev_rank"] = dfe["severidad"].map(sev_map).fillna(0).astype(int)

    dfe = dfe[dfe["fecha_dt"].notna()].sort_values("fecha_dt").reset_index(drop=True)

    is_incident_event = dfe["tipo"].str.lower().isin(["warning", "error"])
    dfe["incidente_id"] = pd.NA

    sub = dfe[is_incident_event].copy()
    if sub.empty:
        return dfe, pd.DataFrame()

    sub = sub.reset_index(names=["_orig_idx"])  # '_orig_idx' = índice original en dfe

    inc_id = 1
    sub.loc[0, "incidente_id"] = inc_id

    for i in range(1, len(sub)):
        dt_prev = sub.loc[i - 1, "fecha_dt"]
        dt_cur = sub.loc[i, "fecha_dt"]
        if (dt_cur - dt_prev) <= timedelta(minutes=window_minutes):
            sub.loc[i, "incidente_id"] = inc_id
        else:
            inc_id += 1
            sub.loc[i, "incidente_id"] = inc_id

    dfe.loc[sub["_orig_idx"].values, "incidente_id"] = sub["incidente_id"].values

    g = dfe[is_incident_event].groupby("incidente_id", dropna=True)

    inc = pd.DataFrame({
        "Incidente": g.size().index.astype(int),
        "Inicio": g["fecha_dt"].min().values,
        "Fin": g["fecha_dt"].max().values,
        "Eventos (Warn+Err)": g.size().values,
        "Errores": g.apply(lambda x: (x["tipo"].str.lower() == "error").sum()).values,
        "Warnings": g.apply(lambda x: (x["tipo"].str.lower() == "warning").sum()).values,
        "Severidad máx rank": g["sev_rank"].max().values,
        "Categoría principal": g["categoria"].agg(lambda s: s.value_counts().index[0] if len(s) else "").values,
        "Código top": g["codigo"].agg(lambda s: s.value_counts().index[0] if len(s) else "").values,
        "Contador inicio": g["contador_num"].min().values,
        "Contador fin": g["contador_num"].max().values,
    }).sort_values("Inicio").reset_index(drop=True)

    rev = {0: "INFO", 1: "MEDIO", 2: "ALTO", 3: "CRITICO"}
    inc["Severidad máx"] = inc["Severidad máx rank"].map(rev).fillna("INFO")

    inc["Impresiones desde incidente anterior"] = pd.NA
    prev_last = None
    for i in range(len(inc)):
        first_counter = inc.loc[i, "Contador inicio"]
        if pd.notna(first_counter) and prev_last is not None and pd.notna(prev_last):
            inc.loc[i, "Impresiones desde incidente anterior"] = _safe_int(first_counter - prev_last)
        prev_last = inc.loc[i, "Contador fin"]

    inc["Duración (min)"] = (
        (pd.to_datetime(inc["Fin"]) - pd.to_datetime(inc["Inicio"])) / pd.Timedelta(minutes=1)
    ).round(1)

    return dfe, inc


def decide_service_needed(
    df_events: pd.DataFrame,
    df_incidents: pd.DataFrame,
    policy: Optional[ServicePolicy | dict] = None
) -> pd.DataFrame:
    """
    Agrega a df_incidents:
      - 'Requiere técnico' (Sí/No)
      - 'Motivo'
      - 'Recencia' (Reciente/Histórico)

    Regla clave:
    - SOLO evalúa incidentes dentro de las últimas recency_hours horas,
      usando como ancla el último timestamp del log.
    """
    if df_incidents is None or df_incidents.empty:
        return df_incidents.copy() if df_incidents is not None else pd.DataFrame()

    # ----------------------------
    # Resolver recency_hours
    # ----------------------------
    if isinstance(policy, dict):
        recency_hours = int(policy.get("recency_hours", 72))
        policy = ServicePolicy(recency_hours=recency_hours)
    elif isinstance(policy, ServicePolicy):
        pass
    else:
        policy = ServicePolicy()

    inc = df_incidents.copy()
    inc["Requiere técnico"] = "No"
    inc["Motivo"] = ""
    inc["Recencia"] = "Histórico"


    anchor_dt = None
    if df_events is not None and not df_events.empty and "fecha_dt" in df_events.columns:
        anchor_dt = pd.to_datetime(df_events["fecha_dt"], errors="coerce").max()
        now_dt = pd.Timestamp.now()
        if pd.notna(anchor_dt) and anchor_dt > now_dt:
            anchor_dt = now_dt

    inc["Inicio_dt"] = pd.to_datetime(inc["Inicio"], errors="coerce")
    inc["Cat"] = inc["Categoría principal"].fillna("").astype(str)

    cutoff_dt = None
    if pd.notna(anchor_dt):
        cutoff_dt = anchor_dt - timedelta(hours=int(policy.recency_hours))

    window_repeat = timedelta(hours=policy.repeat_window_hours)


    for i in range(len(inc)):
        t0 = inc.loc[i, "Inicio_dt"]
        if pd.isna(t0):
            inc.loc[i, "Recencia"] = "Histórico"
            inc.loc[i, "Requiere técnico"] = "No"
            inc.loc[i, "Motivo"] = "Timestamp inválido"
            continue

        # ---- Gate recencia ----
        if cutoff_dt is not None and pd.notna(t0) and t0 < cutoff_dt:
            inc.loc[i, "Recencia"] = "Histórico"
            inc.loc[i, "Requiere técnico"] = "No"
            inc.loc[i, "Motivo"] = f"Fuera de recencia (>{policy.recency_hours}h)"
            continue

        inc.loc[i, "Recencia"] = "Reciente"

        sev = str(inc.loc[i, "Severidad máx"] or "").strip()
        cat = str(inc.loc[i, "Cat"] or "").strip()
        code_top = str(inc.loc[i, "Código top"] or "").strip()
        events_count = _safe_int(inc.loc[i, "Eventos (Warn+Err)"]) or 0

        reasons: List[str] = []

        if _code_starts_with(code_top, policy.force_require_code_prefixes):
            reasons.append(f"Código relevante ({code_top})")

        if sev in policy.require_severities:
            reasons.append(f"Severidad {sev}")

        if cat in policy.require_categories:
            reasons.append(f"Categoría {cat}")

        if cat in policy.conditional_categories:
            if cat == "Jam/Paper" and events_count >= policy.jam_min_events_to_require:
                reasons.append(f"Atasco repetido (>= {policy.jam_min_events_to_require} eventos)")

        if _code_starts_with(code_top, policy.ignore_code_prefixes) and not reasons:
            inc.loc[i, "Requiere técnico"] = "No"
            inc.loc[i, "Motivo"] = f"Consumible / rutinario ({code_top})"
            continue

        # Repetición SOLO contra incidentes recientes
        if pd.notna(t0) and cat:
            prev_same = inc.loc[: i - 1].copy()
            prev_same = prev_same[
                (prev_same["Cat"] == cat)
                & (prev_same["Inicio_dt"].notna())
                & (prev_same["Recencia"] == "Reciente")
            ]
            if not prev_same.empty:
                t_prev = prev_same["Inicio_dt"].max()
                if pd.notna(t_prev) and (t0 - t_prev) <= window_repeat:
                    reasons.append(f"Repetición de {cat} en {policy.repeat_window_hours}h")

        if reasons:
            inc.loc[i, "Requiere técnico"] = "Sí"
            inc.loc[i, "Motivo"] = " | ".join(reasons)
        else:
            inc.loc[i, "Requiere técnico"] = "No"
            inc.loc[i, "Motivo"] = "Sin señales fuertes (dentro de recencia)"

    inc = inc.drop(columns=["Inicio_dt", "Cat"], errors="ignore")
    return inc
