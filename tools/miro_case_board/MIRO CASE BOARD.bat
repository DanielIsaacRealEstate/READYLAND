@echo off
setlocal
rem ===========================================================================
rem  MIRO CASE BOARD -- builds one deal's investigation-board frame on Miro.
rem
rem      double-click it and pick a lead folder from the list
rem      or drag a lead folder onto this file.
rem
rem  Spreadsheet = pipeline.  Miro = the case file.  This tool reads a lead
rem  folder (LEAD_SUMMARY.md, CONTACTS.csv, the document filenames) and draws
rem  that deal on your Miro board. Running it again updates the same frame -
rem  it never makes a second copy.
rem
rem  First time: open README.txt (6 steps, about 3 minutes, to get your token).
rem
rem  KEEP THIS FILE CRLF + PURE ASCII, NO BOM.
rem ===========================================================================
title READY LAND BUYERS  -  MIRO CASE BOARD
cd /d "%~dp0"
chcp 65001 >nul 2>&1

if not exist "%~dp0case_board.py" goto :NOENGINE
if not exist "%~dp0cb_common.py"  goto :NOENGINE
if not exist "%~dp0cb_model.py"   goto :NOENGINE
if not exist "%~dp0cb_layout.py"  goto :NOENGINE
if not exist "%~dp0cb_miro.py"    goto :NOENGINE
if not exist "%~dp0cb_master.py"  goto :NOENGINE

rem -- preflight --------------------------------------------------------------
python -c "import sys" >nul 2>&1
if errorlevel 1 goto :NOPY

python -c "import openpyxl" >nul 2>&1
if errorlevel 1 (
    echo.
    echo   First run: installing the spreadsheet library ^(openpyxl^), one moment ...
    python -m pip install --disable-pip-version-check --quiet openpyxl
    python -c "import openpyxl" >nul 2>&1
    if errorlevel 1 goto :NOOPENPYXL
)
python -c "import pyfiglet" >nul 2>&1
if errorlevel 1 python -m pip install --disable-pip-version-check --quiet pyfiglet >nul 2>&1

python -c "import cb_common, cb_model, cb_layout, cb_miro, cb_master" >nul 2>&1
if errorlevel 1 goto :NOIMPORT

python "%~dp0case_board.py" %*
set RC=%errorlevel%
if not "%~1"=="" (
    echo.
    pause
)
exit /b %RC%

:NOENGINE
echo.
echo   ERROR: part of the tool is missing from:
echo     %~dp0
echo   It needs case_board.py and the cb_*.py files next to this .bat.
echo.
pause
exit /b 1

:NOPY
echo.
echo   ERROR: "python" is not available on this PC ^(or is the Microsoft Store
echo   placeholder, which cannot run anything^).
echo.
echo   Install Python 3 and tick "Add python.exe to PATH", then open a new
echo   window and check that this prints a version:
echo.
echo       python --version
echo.
pause
exit /b 1

:NOOPENPYXL
echo.
echo   ERROR: the spreadsheet library ^(openpyxl^) could not be installed.
echo.
echo   Run this once in a Command Prompt, then open this file again:
echo.
echo       python -m pip install openpyxl
echo.
pause
exit /b 1

:NOIMPORT
echo.
echo   ERROR: python is here but the tool cannot start.
echo.
echo   Run this in the folder above to see the exact error:
echo.
echo       python -c "import cb_common, cb_model, cb_layout, cb_miro, cb_master"
echo.
pause
exit /b 1
