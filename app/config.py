# app/config.py
"""
Configuración central:
- Severidades
- Colores
- Política editable (policy.json)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from openpyxl.styles import PatternFill

# =========================
# Paths
# =========================
BASE_DIR = Path(__file__).resolve().parent
POLICY_PATH = BASE_DIR / "policy.json"

# =========================
# Severidad
# =========================
SEVERITY_ORDER = {
    "CRITICO": 3,
    "ALTO": 2,
    "MEDIO": 1,
    "INFO": 0,
}

# =========================
# Colores Excel
# =========================
FILL_HEADER = PatternFill("solid", fgColor="BDD7EE")
FILL_CRIT   = PatternFill("solid", fgColor="FFC7CE")
FILL_HIGH   = PatternFill("solid", fgColor="FFEB9C")
FILL_MED    = PatternFill("solid", fgColor="C6EFCE")
FILL_INFO   = PatternFill("solid", fgColor="D9E1F2")

# =========================
# Colores Streamlit (CSS)
# =========================
CSS_CRIT = "background-color: #ffc7ce;"
CSS_HIGH = "background-color: #ffeb9c;"
CSS_MED  = "background-color: #c6efce;"
CSS_INFO = "background-color: #d9e1f2;"

# =========================
# Defaults de política
# =========================
DEFAULT_POLICY: Dict[str, Any] = {
    "incidents": {
        "window_minutes_default": 15,
        "window_minutes_options": [10, 15, 30],
    },
    "ticket_policy": {
        "jam_paper": {
            "errors_threshold": 3,
            "within_hours": 48,
        },
        "system_98": {
            "reboot_threshold": 2,
            "within_hours": 72,
            "reboot_follow_minutes": 10,
        },
        "firmware_49": {
            "any_single_suggests_ticket": True,
            "repeat_threshold": 2,
            "within_hours": 168,
        },
    },
}

# =========================
# Helpers
# =========================
def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


_POLICY_CACHE: Dict[str, Any] | None = None


def load_policy(force_reload: bool = False) -> Dict[str, Any]:
    """
    Carga policy.json si existe.
    Si no existe o falla, usa DEFAULT_POLICY.
    """
    global _POLICY_CACHE

    if _POLICY_CACHE is not None and not force_reload:
        return _POLICY_CACHE

    if not POLICY_PATH.exists():
        _POLICY_CACHE = dict(DEFAULT_POLICY)
        return _POLICY_CACHE

    try:
        raw = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("policy.json debe ser un objeto JSON")

        merged = _deep_merge(DEFAULT_POLICY, raw)
        _POLICY_CACHE = merged
        return merged

    except Exception:
        _POLICY_CACHE = dict(DEFAULT_POLICY)
        return _POLICY_CACHE
