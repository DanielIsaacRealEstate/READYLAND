@echo off
setlocal EnableExtensions
title READYLAND - Skip trace from court documents
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || set "PY=py -3.12"
set "DEFAULT_ROOT=%USERPROFILE%\Desktop\LEE PROBATE\leads"

:menu
cls
echo  =====================================================================
echo    READYLAND  ^|  SKIP TRACE FROM COURT DOCUMENTS   (no paid tools)
echo  =====================================================================
echo    Reads every PDF in each lead folder (scans are OCR'd), pulls out
echo    phones, emails, heirs + their addresses, with file and page.
echo    Writes CONTACTS.csv + SKIPTRACE.md in each lead folder and
echo    updates MASTER_LEADS.xlsx.
echo  ---------------------------------------------------------------------
echo    1. Scan LEE PROBATE leads   (%DEFAULT_ROOT%)
echo    2. Scan READYLAND LEADS     (everything the pullers downloaded)
echo    3. Scan a folder I paste
echo    4. Scan + online lookups    (obituary, Sunbiz, people-search sites)
echo    5. Load Florida voter file  (adds voter-file phones to heirs)
echo    6. Re-scan from scratch     (ignore saved results)
echo    7. Open last results (SKIPTRACE_RESULTS.csv)
echo    0. Exit
echo  ---------------------------------------------------------------------
set "CH="
set /p "CH=  Pick a number: "
if "%CH%"=="1" set "ROOT=%DEFAULT_ROOT%" & set "EXTRA=" & goto run
if "%CH%"=="2" set "ROOT=%~dp0..\..\LEADS" & set "EXTRA=" & goto run
if "%CH%"=="3" goto ask
if "%CH%"=="4" goto online
if "%CH%"=="5" goto voters
if "%CH%"=="6" set "ROOT=%DEFAULT_ROOT%" & set "EXTRA=--force" & goto askforce
if "%CH%"=="7" goto open
if "%CH%"=="0" exit /b 0
goto menu

:ask
set "ROOT="
set /p "ROOT=  Paste the folder path: "
if not defined ROOT goto menu
set "ROOT=%ROOT:"=%"
set "EXTRA="
goto run

:askforce
set "R2="
set /p "R2=  Folder to re-scan (Enter = LEE PROBATE leads): "
if not "%R2%"=="" set "ROOT=%R2:"=%"
goto run

:online
set "ROOT="
set /p "ROOT=  Folder (Enter = LEE PROBATE leads): "
if not defined ROOT set "ROOT=%DEFAULT_ROOT%"
set "ROOT=%ROOT:"=%"
set "EXTRA=--online --people"
goto run

:voters
echo.
echo   Point me at the voter file: the Voter_Registration_YYYYMMDD.zip from the
echo   Florida Division of Elections, the folder of county .txt files, or a
echo   fl_voters_*_slim.tsv.gz file.
set "VP="
set /p "VP=  Path: "
if not defined VP goto menu
set "VP=%VP:"=%"
if not exist "%VP%" ( echo   Not found: %VP% & pause & goto menu )
%PY% engine.py --load-voters "%VP%"
echo.
pause
goto menu

:run
if not exist "%ROOT%" ( echo. & echo   Folder not found: %ROOT% & pause & goto menu )
echo.
echo   Scanning "%ROOT%"   (Ctrl+C stops safely; run again to resume)
echo.
%PY% engine.py --root "%ROOT%" %EXTRA%
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" echo   DONE. Open any lead folder -^> SKIPTRACE.md / CONTACTS.csv
if "%RC%"=="4" echo   PARTIAL - some leads were skipped or you stopped it. Run the same option again to finish.
if "%RC%"=="3" echo   Folder problem - check the path.
if "%RC%"=="1" echo   Something crashed - the message above says where. Run again; finished leads are kept.
set "LAST=%ROOT%"
pause
goto menu

:open
if not defined LAST set "LAST=%DEFAULT_ROOT%"
if exist "%LAST%\SKIPTRACE_RESULTS.csv" ( start "" "%LAST%\SKIPTRACE_RESULTS.csv" ) else ( echo   No results yet in %LAST% & pause )
goto menu
