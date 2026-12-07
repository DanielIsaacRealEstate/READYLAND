@echo off
setlocal
rem ==========================================================================
rem  READY LAND BUYERS - Lake COUNTY TAX DELINQUENT PULLER (standalone)
rem  Double-click. Cloudflare is solved in a real browser window the first time.
rem  Leads land in READYLAND\LEADS\LAKE\TAX_DELINQUENT\<search>\<OWNER>__<PARCEL>\
rem  The same engine also shows up inside READYLAND COMMAND CENTER.bat under
rem  [3] TAX DELINQUENT.  KEEP THIS FILE CRLF + PURE ASCII.
rem ==========================================================================
title READY LAND BUYERS  -  Lake TAX DELINQUENT
cd /d "%~dp0..\.."
python -c "import sys" >/dev/null 2>&1
if errorlevel 1 goto :NOPY
echo.
echo   [1] Delinquent sweep - vacant land from the tax roll (biggest value first)
echo   [2] Check a list of parcel numbers
echo.
set /p CH=  Pick 1 or 2:
if "%CH%"=="2" goto :LIST
echo.
set /p HOWMANY=  How many parcels to check [50]:
if "%HOWMANY%"=="" set HOWMANY=50
python -c "import json;json.dump({'max_parcels':int('%HOWMANY%'),'min_value':0},open(r'%~dp0sweep_inputs.json','w'))"
python -m core.launch run --engine tax_delinquent_lake --mode sweep --inputs "%~dp0sweep_inputs.json"
goto :DONE
:LIST
echo.
set /p IDS=  Parcel numbers, comma separated:
python -c "import json,sys;json.dump({'parcel_ids':sys.argv[1]},open(r'%~dp0list_inputs.json','w'))" "%IDS%"
python -m core.launch run --engine tax_delinquent_lake --mode list --inputs "%~dp0list_inputs.json"
:DONE
echo.
echo   ------------------------------------------------------------
echo   Finished. Leads: READYLAND\LEADS\LAKE\TAX_DELINQUENT
echo   ------------------------------------------------------------
pause
exit /b 0
:NOPY
echo.
echo   Python is not installed or not on PATH. Install Python 3.12 from python.org,
echo   tick "Add python.exe to PATH", then double-click this file again.
pause
exit /b 8
