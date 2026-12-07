@echo off
setlocal
rem ===========================================================================
rem  READYLAND BUYER PROBATE PULLER -- Lee County probate, status FILED.
rem
rem      double-click it and answer the two date prompts.
rem
rem  The look lives in PROBATE_UI.ps1 (same green banner + box as the
rem  Florida records puller). The work lives in lee_matrix_pull.py.
rem
rem  KEEP THIS FILE CRLF + PURE ASCII, NO BOM.
rem ===========================================================================
title READY LAND BUYERS  -  LEE COUNTY PROBATE
cd /d "%~dp0"

if not exist "%~dp0PROBATE_UI.ps1"     goto :NOUI
if not exist "%~dp0lee_matrix_pull.py" goto :NOENGINE
if not exist "%~dp0mx_creds.json"      goto :NOCREDS

rem -- preflight --------------------------------------------------------------
rem  python has to be on PATH and the engine has to import. Checked here, before
rem  the dates are typed, so a broken setup says so in one line instead of
rem  dumping a traceback over the UI half way in.
python -c "import sys" >nul 2>&1
if errorlevel 1 goto :NOPY
python "%~dp0lee_matrix_pull.py" --help >nul 2>&1
if errorlevel 1 goto :NOIMPORT

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0PROBATE_UI.ps1" %*
exit /b %errorlevel%

:NOUI
echo.
echo   ERROR: PROBATE_UI.ps1 is missing from:
echo     %~dp0
echo.
pause
exit /b 1

:NOENGINE
echo.
echo   ERROR: lee_matrix_pull.py is missing from:
echo     %~dp0
echo.
pause
exit /b 1

:NOCREDS
echo.
echo   ERROR: mx_creds.json is missing from:
echo     %~dp0
echo   It holds { "email": ..., "password": ..., "base": ... } for the portal.
echo.
pause
exit /b 1

:NOPY
echo.
echo   ERROR: "python" is not available on this PC (or is the Microsoft Store
echo   placeholder, which cannot run anything).
echo.
echo   Install Python 3 and tick "Add python.exe to PATH", then open a new
echo   window and check that this prints a version:
echo.
echo       python --version
echo.
pause
exit /b 1

:NOIMPORT
echo.
echo   ERROR: python is here but lee_matrix_pull.py cannot start.
echo.
echo   Run this in the folder above to see the exact error:
echo.
echo       python lee_matrix_pull.py --help
echo.
echo   A missing package is fixed with:
echo.
echo       python -m pip install zendriver pyfiglet
echo.
pause
exit /b 1
