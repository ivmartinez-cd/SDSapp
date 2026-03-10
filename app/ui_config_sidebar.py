# app/ui_config_sidebar.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json

import streamlit as st


# -------------------------
# Helpers IO + validación
# -------------------------

def _read_json(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_str(x: Any) -> str:
    return str(x or "").strip()


def _ensure_list(x: Any) -> List[Any]:
    return x if isinstance(x, list) else []


def _get_rules_list_codes(codes_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    rules = _ensure_list(codes_obj.get("rules"))
    out: List[Dict[str, Any]] = []
    for r in rules:
        if isinstance(r, dict) and _normalize_str(r.get("pattern")):
            out.append(r)
    return out


def _upsert_rule_by_pattern(rules: List[Dict[str, Any]], new_rule: Dict[str, Any]) -> List[Dict[str, Any]]:
    pat = _normalize_str(new_rule.get("pattern"))
    replaced = False
    out: List[Dict[str, Any]] = []
    for r in rules:
        if _normalize_str(r.get("pattern")) == pat:
            out.append(new_rule)
            replaced = True
        else:
            out.append(r)
    if not replaced:
        out.append(new_rule)

    # orden: exactos primero, después comodines; y más largo gana
    def score(rule: Dict[str, Any]) -> int:
        p = _normalize_str(rule.get("pattern"))
        wc = p.count("*") + p.count("?")
        exact = 1 if wc == 0 else 0
        return exact * 1000 + len(p) - wc * 10

    out.sort(key=score, reverse=True)
    return out


def _delete_rule_by_pattern(rules: List[Dict[str, Any]], pattern: str) -> List[Dict[str, Any]]:
    pat = _normalize_str(pattern)
    return [r for r in rules if _normalize_str(r.get("pattern")) != pat]


# -------------------------
# UI principal
# -------------------------

def render_sidebar_config(app_dir: Path) -> Tuple[bool, bool]:
    """
    Renderiza sidebar:
    - Gestor de códigos (codes.json) con formularios.
    - Editor simple de policy (recencia + ventana) sin mostrar JSON.

    Retorna:
      (codes_changed, policy_changed)
    """
    codes_path = app_dir / "codes.json"
    policy_path = app_dir / "policy.json"

    st.sidebar.title("⚙️ Configuración")

    # -------- Codes manager --------
    st.sidebar.subheader("🧩 Códigos de error")

    codes_default: Dict[str, Any] = {"rules": []}
    codes_obj = _read_json(codes_path, codes_default)
    rules = _get_rules_list_codes(codes_obj)

    # selector de regla
    patterns = ["(nuevo)"] + [str(r.get("pattern")) for r in rules]
    sel = st.sidebar.selectbox("Seleccionar código/patrón", patterns, index=0)

    # precarga
    current = None
    if sel != "(nuevo)":
        for r in rules:
            if _normalize_str(r.get("pattern")) == sel:
                current = r
                break

    with st.sidebar.expander("➕ Agregar / Editar", expanded=True):
        pattern = st.text_input("Código o patrón", value=_normalize_str((current or {}).get("pattern")))
        category = st.text_input("Categoría", value=_normalize_str((current or {}).get("category")))
        severity = st.selectbox(
            "Severidad",
            ["INFO", "MEDIO", "ALTO", "CRITICO"],
            index=["INFO", "MEDIO", "ALTO", "CRITICO"].index((_normalize_str((current or {}).get("severity")) or "INFO").upper())
            if (_normalize_str((current or {}).get("severity")) or "").upper() in ["INFO", "MEDIO", "ALTO", "CRITICO"]
            else 0
        )
        title = st.text_input("Título (descripción corta)", value=_normalize_str((current or {}).get("title")))

        # SDS (1 link simple para usuario normal)
        existing_links = _ensure_list((current or {}).get("sds_links"))
        first_link = existing_links[0] if existing_links and isinstance(existing_links[0], dict) else {}
        sds_label = st.text_input("Label SDS (opcional)", value=_normalize_str(first_link.get("label")))
        sds_url = st.text_input("Link SDS (opcional)", value=_normalize_str(first_link.get("url")))

        cols = st.columns(2)
        codes_changed = False

        with cols[0]:
            if st.button("✅ Agregar / Actualizar", width="stretch"):
                if not pattern.strip():
                    st.error("El campo 'Código o patrón' es obligatorio.")
                else:
                    new_rule: Dict[str, Any] = {
                        "pattern": pattern.strip(),
                        "category": category.strip() or "Other",
                        "severity": severity.strip(),
                        "title": title.strip(),
                        "sds_links": []
                    }
                    if sds_url.strip():
                        new_rule["sds_links"] = [{
                            "label": (sds_label.strip() or f"SDS {pattern.strip()}"),
                            "url": sds_url.strip()
                        }]

                    rules2 = _upsert_rule_by_pattern(rules, new_rule)
                    codes_obj["rules"] = rules2
                    _write_json(codes_path, codes_obj)
                    st.success("Guardado en codes.json")
                    codes_changed = True

        with cols[1]:
            if st.button("🗑️ Eliminar", width="stretch"):
                if sel == "(nuevo)":
                    st.warning("Seleccioná un patrón existente para eliminar.")
                else:
                    rules2 = _delete_rule_by_pattern(rules, sel)
                    codes_obj["rules"] = rules2
                    _write_json(codes_path, codes_obj)
                    st.success("Eliminado de codes.json")
                    codes_changed = True

    # Vista opcional JSON (para vos, no para usuario normal)
    with st.sidebar.expander("🧾 Ver JSON (avanzado)", expanded=False):
        st.code(json.dumps(codes_obj, ensure_ascii=False, indent=2), language="json")

    st.sidebar.divider()

    # -------- Policy simple --------
    st.sidebar.subheader("📜 Política (ticket)")

    policy_default: Dict[str, Any] = {
        "incidents": {"window_minutes_default": 15, "window_minutes_options": [10, 15, 30]},
        "ticket_policy": {}
    }
    policy_obj = _read_json(policy_path, policy_default)

    inc_cfg = policy_obj.get("incidents", {})
    win_default = int(inc_cfg.get("window_minutes_default", 15))
    win_options = inc_cfg.get("window_minutes_options", [10, 15, 30])
    if not isinstance(win_options, list) or not win_options:
        win_options = [10, 15, 30]

    with st.sidebar.expander("🛠️ Ajustes principales", expanded=True):
        window_new = st.select_slider(
            "Ventana de incidentes (min)",
            options=win_options,
            value=win_default,
        )

        # ✅ recencia en horas (lo que pediste: 72h)
        recency_hours = st.number_input(
            "Recencia (horas) para evaluar técnico",
            min_value=1,
            max_value=24 * 30,
            value=int(policy_obj.get("recency_hours", 72)),
            step=1,
        )

        if st.button("💾 Guardar política", width="stretch"):
            policy_obj.setdefault("incidents", {})
            policy_obj["incidents"]["window_minutes_default"] = int(window_new)
            policy_obj["recency_hours"] = int(recency_hours)

            _write_json(policy_path, policy_obj)
            st.success("policy.json guardado.")
            return (codes_changed, True)

    with st.sidebar.expander("🧾 Ver policy.json (avanzado)", expanded=False):
        st.code(json.dumps(policy_obj, ensure_ascii=False, indent=2), language="json")

    return (codes_changed, False)
