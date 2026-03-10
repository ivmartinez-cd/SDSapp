# app/classification.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import fnmatch


@dataclass(frozen=True)
class Rule:
    # existentes (no romper)
    category: str
    severity: str

    # nuevos (opcionales)
    title: str = ""
    sds_links: Tuple[Dict[str, str], ...] = ()


# ---------------------------
# Base rules (fallback)
# ---------------------------

def _fallback_classification(code: str) -> Rule:
    code = (code or "").strip()

    if code.startswith("10."):
        return Rule(category="Supplies/Consumables", severity="MEDIO")
    if code.startswith("13."):
        return Rule(category="Jam/Paper", severity="ALTO")
    if code.startswith("41."):
        return Rule(category="Misprint/Paper", severity="MEDIO")
    if code.startswith("60."):
        return Rule(category="Tray/Pickup", severity="ALTO")
    if code.startswith("31."):
        return Rule(category="ADF/Feeder", severity="ALTO")
    if code.startswith("98."):
        return Rule(category="Firmware/System", severity="CRITICO")
    if code.startswith("49."):
        return Rule(category="Firmware", severity="CRITICO")
    if code.startswith(("32.", "40.", "34.")):
        return Rule(category="Info/Startup/USB", severity="INFO")

    return Rule(category="Other", severity="INFO")


# ---------------------------
# codes.json loader
# ---------------------------

_CODES_CACHE: Optional[List[Dict[str, Any]]] = None

def reload_codes() -> None:
    """
    Fuerza la recarga de codes.json (limpia cache).
    Llamar desde la UI después de guardar.
    """
    global _CODES_CACHE
    _CODES_CACHE = None



def _codes_path() -> Path:
    # app/codes.json al lado de este archivo
    return Path(__file__).resolve().parent / "codes.json"


def _load_codes_rules() -> List[Dict[str, Any]]:
    global _CODES_CACHE
    if _CODES_CACHE is not None:
        return _CODES_CACHE

    p = _codes_path()
    if not p.exists():
        _CODES_CACHE = []
        return _CODES_CACHE

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        rules = data.get("rules", [])
        if not isinstance(rules, list):
            rules = []
    except Exception:
        rules = []

    # normalizar y ordenar por “especificidad” (exacto > wildcard, patrón más largo gana)
    norm: List[Dict[str, Any]] = []
    for r in rules:
        if not isinstance(r, dict):
            continue
        pattern = str(r.get("pattern", "")).strip()
        if not pattern:
            continue

        wc = pattern.count("*") + pattern.count("?")
        exact = (wc == 0)

        norm.append({
            "pattern": pattern,
            "category": str(r.get("category", "")).strip(),
            "severity": str(r.get("severity", "")).strip(),
            "title": str(r.get("title", "")).strip(),
            "sds_links": r.get("sds_links", []),
            "_score": (1000 if exact else 0) + len(pattern) - wc * 10,
        })

    norm.sort(key=lambda x: x["_score"], reverse=True)
    _CODES_CACHE = norm
    return _CODES_CACHE


def _match_code_rule(code: str) -> Optional[Rule]:
    code = (code or "").strip()
    if not code:
        return None

    rules = _load_codes_rules()
    for r in rules:
        pat = r["pattern"]
        if fnmatch.fnmatchcase(code, pat):
            cat = r.get("category") or "Other"
            sev = (r.get("severity") or "INFO").upper() or "INFO"

            links = r.get("sds_links", [])
            # asegurar tuple de dicts {label,url}
            out_links: List[Dict[str, str]] = []
            if isinstance(links, list):
                for item in links:
                    if isinstance(item, dict):
                        label = str(item.get("label", "")).strip()
                        url = str(item.get("url", "")).strip()
                        if url:
                            out_links.append({"label": label or url, "url": url})

            return Rule(
                category=str(cat),
                severity=str(sev),
                title=str(r.get("title", "") or ""),
                sds_links=tuple(out_links),
            )

    return None


# ---------------------------
# Public API
# ---------------------------

def classify_event(code: str, tipo: str) -> Rule:
    """
    Clasifica un evento por código.

    Prioridad:
    1) match en app/codes.json
    2) fallback por familias (10.*, 13.*, etc.)
    """
    code = (code or "").strip()

    hit = _match_code_rule(code)
    if hit is not None:
        return hit

    return _fallback_classification(code)
