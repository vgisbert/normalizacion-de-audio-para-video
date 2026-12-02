@echo off
chcp 65001 >nul
setlocal
title Normaliza - Normalizador de Audio para Video
color 0B

cd /d "%~dp0"

echo ==============================================================
echo   Iniciando Normaliza...
echo ==============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creando entorno virtual e instalando dependencias...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual .venv.
        pause
        exit /b 1
    )
    if exist "requirements-lock.txt" (
        ".venv\Scripts\python.exe" -m pip install -r requirements-lock.txt
    ) else (
        ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    )
    if errorlevel 1 (
        echo [ERROR] No se pudieron instalar las dependencias.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" "%~dp0Normaliza.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [Normaliza] El proceso finalizo con codigo %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
