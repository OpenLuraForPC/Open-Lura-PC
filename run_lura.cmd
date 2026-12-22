@echo off
chcp 65001 >nul
title Lura 3.0
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo Python: %PY%
echo Папка:   %CD%
echo.
"%PY%" lura-1_1.py
set "CODE=%errorlevel%"
echo.
echo ------------------------------------------------------------
echo Код виходу: %CODE%
echo.
if not "%CODE%"=="0" (
  echo Програма впала. Запусти діагностику:
  echo     "%PY%" diag_startup.py
  echo.
  echo або встав сюди весь вивід — розберемось.
)
echo.
pause
