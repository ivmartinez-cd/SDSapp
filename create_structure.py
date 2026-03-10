# create_structure.py
from pathlib import Path

root = Path("app")
root.mkdir(parents=True, exist_ok=True)

files = [
    "app.py",
    "config.py",
    "parsing.py",
    "classification.py",
    "incidents.py",
    "summary.py",
    "excel_report.py",
    "styling.py",
]

headers = {
    "app.py": "# Streamlit UI (orquestación)\n",
    "config.py": "# Constantes / configuración\n",
    "parsing.py": "# Parseo de tabla pegada + fechas\n",
    "classification.py": "# Reglas de clasificación (código -> categoría/severidad)\n",
    "incidents.py": "# Construcción de incidentes (agrupación por ventana)\n",
    "summary.py": "# Resumen narrativo automático\n",
    "excel_report.py": "# Exportador Excel (openpyxl)\n",
    "styling.py": "# Estilos (Streamlit + Excel)\n",
}

for f in files:
    p = root / f
    if not p.exists():
        p.write_text("", encoding="utf-8")
    if p.read_text(encoding="utf-8").strip() == "":
        p.write_text(headers[f], encoding="utf-8")

print(f"OK -> Estructura creada en ./{root}")
