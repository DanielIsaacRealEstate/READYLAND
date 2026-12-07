@echo off
setlocal
rem ===========================================================================
rem  READYLAND COMMAND CENTER -- every Ready Land Buyers lead puller, one menu.
rem
rem      double-click it, pick a module, a county, a search mode, go.
rem
rem  The menu lives in core\COMMAND_CENTER.ps1, the shared work in core\,
rem  each county/portal puller in engines\<id>\ (manifest.json + engine).
rem  KEEP THIS FILE CRLF + PURE ASCII, NO BOM.
rem ===========================================================================
title READY LAND BUYERS  -  COMMAND CENTER
cd /d "%~dp0"
mode con: cols=130 lines=48 >nul 2>&1

if not exist "%~dp0core\COMMAND_CENTER.ps1" goto :NOUI
if not exist "%~dp0core\launch.py"          goto :NOCORE

rem -- preflight --------------------------------------------------------------
python -c "import sys" >nul 2>&1
if errorlevel 1 goto :NOPY

python -c "import openpyxl, pdfplumber, pyfiglet, zendriver, scrapling.fetchers, curl_cffi" >nul 2>&1
if errorlevel 1 call :DEPS
python -c "import openpyxl, pdfplumber, pyfiglet, zendriver, scrapling.fetchers, curl_cffi" >nul 2>&1
if errorlevel 1 goto :NOIMPORT
python -c "import rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 (
  echo   installing the OCR reader for scanned court filings ^(one time^)...
  python -m pip install -q rapidocr-onnxruntime >nul 2>&1
)
rem  Scrapling's stealth browsers: downloaded once, then a marker file skips this.
if not exist "%LOCALAPPDATA%\READYLAND\scrapling_browsers.ok" call :SCRAPLINGBROWSERS
python -m core.launch --help >nul 2>&1
if errorlevel 1 goto :NOIMPORT

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0core\COMMAND_CENTER.ps1" %*
set RC=%errorlevel%
if not "%RC%"=="0" (
  echo.
  echo   The command center closed with code %RC%. Read the message above.
  pause
)
exit /b %RC%

:DEPS
echo.
echo   Installing the Python packages the pullers need (one time, needs internet)...
python -m pip install -q openpyxl pdfplumber pyfiglet zendriver "scrapling[fetchers]" curl_cffi rapidocr-onnxruntime
exit /b 0

:SCRAPLINGBROWSERS
echo   setting up Scrapling stealth browsers (one time, a few minutes)...
if not exist "%LOCALAPPDATA%\READYLAND" mkdir "%LOCALAPPDATA%\READYLAND"
scrapling install >nul 2>&1
if errorlevel 1 python -m scrapling install >nul 2>&1
if errorlevel 1 (
  echo   Scrapling browser setup did not finish - the fast fetcher still works; it retries next time.
  exit /b 0
)
echo ok> "%LOCALAPPDATA%\READYLAND\scrapling_browsers.ok"
exit /b 0

:NOUI
echo.
echo   ERROR: core\COMMAND_CENTER.ps1 is missing from:
echo     %~dp0
echo.
pause
exit /b 1

:NOCORE
echo.
echo   ERROR: core\launch.py is missing from:
echo     %~dp0
echo.
pause
exit /b 1

:NOPY
echo.
echo   ERROR: "python" is not available on this PC.
echo   Install Python 3 and tick "Add python.exe to PATH", then try again.
echo.
pause
exit /b 1

:NOIMPORT
echo.
echo   ERROR: python is here but the READYLAND core cannot start.
echo   Run this in the READYLAND folder to see the exact error:
echo.
echo       python -m core.launch --help
echo.
echo   A missing package is fixed with:
echo.
echo       python -m pip install openpyxl pdfplumber pyfiglet zendriver "scrapling[fetchers]" rapidocr-onnxruntime
echo.
pause
exit /b 1
