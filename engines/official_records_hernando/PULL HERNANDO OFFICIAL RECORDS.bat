@echo off
setlocal
rem ==========================================================================
rem  READY LAND BUYERS - HERNANDO COUNTY OFFICIAL RECORDS PULLER (standalone)
rem  Double-click. Pick a search, answer the questions. Documents land in
rem  READYLAND\LEADS\HERNANDO\OFFICIAL_RECORDS\<search>\<NAME>__<instrument>\
rem  The same engine also shows up inside READYLAND COMMAND CENTER.bat.
rem  KEEP THIS FILE CRLF + PURE ASCII.
rem ==========================================================================
title READY LAND BUYERS  -  HERNANDO OFFICIAL RECORDS
cd /d "%~dp0"
python -c "import sys" >nul 2>&1
if errorlevel 1 goto :NOPY
python engine.py --help >nul 2>&1
if errorlevel 1 (
  echo   Installing the packages this puller needs - one time...
  python -m pip install --quiet "scrapling[fetchers]" zendriver pillow pypdf openpyxl pdfplumber
  python engine.py --help >nul 2>&1
  if errorlevel 1 goto :NOIMPORT
)
:AGAIN
python engine.py --interactive
echo.
echo   ------------------------------------------------------------
echo   Finished (code %errorlevel%). Leads: READYLAND\LEADS\HERNANDO\OFFICIAL_RECORDS
echo   ------------------------------------------------------------
choice /c YN /m "  Run another HERNANDO search"
if errorlevel 2 goto :END
goto :AGAIN
:NOPY
echo.
echo   ERROR: python is not installed or not on PATH. Install Python 3 and tick
echo   "Add python.exe to PATH", then double-click this file again.
goto :END
:NOIMPORT
echo.
echo   ERROR: the puller cannot start. Run this in this folder to see why:
echo       python engine.py --help
:END
echo.
pause
