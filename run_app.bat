@echo off
cd /d "%~dp0"

echo =====================================
echo Iniciando Analizador de Fallas...
echo =====================================

python -m streamlit run app/app.py

pause
