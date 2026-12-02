@echo off
chcp 65001 >nul
setlocal
title Normaliza - Crear acceso directo con icono
color 0B

cd /d "%~dp0"

set "TARGET_BAT=%~dp0Normaliza.bat"
set "ICON_PATH=%~dp0assets\normaliza.ico"
set "SHORTCUT_PATH=%~dp0Normaliza.lnk"

if not exist "%TARGET_BAT%" (
    echo [ERROR] No se encuentra "%TARGET_BAT%".
    exit /b 1
)

if not exist "%ICON_PATH%" (
    echo [ERROR] No se encuentra el icono "%ICON_PATH%".
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$sc = $ws.CreateShortcut('%SHORTCUT_PATH%'); " ^
  "$sc.TargetPath = '%TARGET_BAT%'; " ^
  "$sc.WorkingDirectory = '%~dp0'; " ^
  "$sc.IconLocation = '%ICON_PATH%,0'; " ^
  "$sc.Description = 'Normaliza - Normalizacion de audio para video'; " ^
  "$sc.Save()"

if errorlevel 1 (
    echo [ERROR] No se pudo crear el acceso directo Normaliza.lnk.
    if /i not "%~1"=="/nopause" pause
    exit /b 1
)

echo [OK] Acceso directo creado con icono diferenciador: "%SHORTCUT_PATH%"
if /i not "%~1"=="/nopause" pause
exit /b 0
