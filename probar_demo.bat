@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No se encontro el entorno virtual .venv. Ejecuta primero la instalacion.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" bot.py --demo
pause
