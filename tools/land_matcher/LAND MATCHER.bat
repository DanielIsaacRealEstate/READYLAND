@echo off
setlocal
rem ===========================================================================
rem  READYLAND LAND MATCHER -- probate/court lead folders  ->  vacant land the
rem  estate owns in Lee + Lake (state tax roll + Lee live parcel layer).
rem
rem      double-click it, pick a lead run (or A = all), press Enter.
rem
rem  The work lives in land_matcher.py. KEEP THIS FILE CRLF + PURE ASCII, NO BOM.
rem ===========================================================================
title READY LAND BUYERS  -  LAND MATCHER
cd /d "%~dp0"
if not exist "%~dp0land_matcher.py" goto :NOENGINE
python -c "import sys" >nul 2>&1
if errorlevel 1 goto :NOPY
rem -- preflight: install what is missing (one time) --------------------------
python -c "import openpyxl, pypdf, scrapling" >nul 2>&1
if errorlevel 1 (
  echo   Installing the parts LAND MATCHER needs, one time only...
  python -m pip install --quiet --disable-pip-version-check openpyxl pypdf pdfminer.six "scrapling[fetchers]"
)
python -c "import openpyxl, pypdf" >nul 2>&1
if errorlevel 1 goto :NOPKG
python "%~dp0land_matcher.py" %*
set RC=%errorlevel%
echo.
pause
exit /b %RC%
:NOENGINE
echo.
echo   ERROR: land_matcher.py is missing from %~dp0
pause
exit /b 1
:NOPY
echo.
echo   ERROR: Python is not on PATH. Install Python 3.12 from python.org and tick "Add to PATH".
pause
exit /b 1
:NOPKG
echo.
echo   ERROR: could not install openpyxl/pypdf. Check the internet connection and run again.
pause
exit /b 1
