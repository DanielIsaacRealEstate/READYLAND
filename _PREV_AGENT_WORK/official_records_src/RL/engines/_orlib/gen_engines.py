"""(Re)generate engines\\official_records_<county>\\ folders from counties.json.

    python engines\\_orlib\\gen_engines.py            -> every county in counties.json
    python engines\\_orlib\\gen_engines.py lee brevard
Adding a county on a known platform = add one line to counties.json, run this.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.dirname(HERE)
ROOT_RL = os.path.dirname(ENG)
sys.path.insert(0, ENG)
from _orlib.run import modes  # noqa: E402

ENGINE_PY = '''"""READYLAND official records engine - {county} County, {state} ({platform}). All logic: engines\\\\_orlib."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))                    # engines\\\\  (for _orlib)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))   # READYLAND\\\\ (for core)
from _orlib.run import main
if __name__ == "__main__":
    sys.exit(main("{cid}", HERE))
'''

BAT = r'''@echo off
setlocal
rem ==========================================================================
rem  READY LAND BUYERS - {COUNTY} COUNTY OFFICIAL RECORDS PULLER (standalone)
rem  Double-click. Pick a search, answer the questions. Documents land in
rem  READYLAND\LEADS\{COUNTYU}\OFFICIAL_RECORDS\<search>\<NAME>__<instrument>\
rem  The same engine also shows up inside READYLAND COMMAND CENTER.bat.
rem  KEEP THIS FILE CRLF + PURE ASCII.
rem ==========================================================================
title READY LAND BUYERS  -  {COUNTYU} OFFICIAL RECORDS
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
echo   Finished (code %errorlevel%). Leads: READYLAND\LEADS\{COUNTYU}\OFFICIAL_RECORDS
echo   ------------------------------------------------------------
choice /c YN /m "  Run another {COUNTY} search"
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
'''


def build(cid, c):
    eid = "official_records_" + cid
    d = os.path.join(ENG, eid)
    os.makedirs(d, exist_ok=True)
    req = ["scrapling", "pillow", "pypdf", "openpyxl"] + (["zendriver"] if c.get("transport") == "browser" else [])
    man = {
        "id": eid, "name": "%s County %s - Official Records (liens, LP, deeds, judgments, Medicaid...)" % (c["county"], c["state"]),
        "module": "official_records", "county": c["county"], "state": c["state"], "source": "OFFICIAL_RECORDS",
        "portal": c["base"], "platform": c["platform"], "entry": ["python", "engine.py"],
        "creds": ("official_records_" + cid) if os.path.exists(os.path.join(ROOT_RL, "creds", "official_records_" + cid + ".json")) else None, "creds_fields": ["username", "password"], "browser_profile": ("OR_" + cid.upper()) if c.get("transport") == "browser" else None,
        "requires": req, "show_browser_default": bool(c.get("show_browser")), "modes": modes(),
    }
    if c["platform"] == "publicsearch":
        man["modes"] = [m for m in man["modes"] if m["id"] != "case"]
    json.dump(man, open(os.path.join(d, "manifest.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(d, "engine.py"), "w", encoding="utf-8").write(
        ENGINE_PY.format(county=c["county"], state=c["state"], platform=c["platform"], cid=cid))
    bat = BAT.format(COUNTY=c["county"].upper(), COUNTYU=c["county"].upper().replace(" ", " "))
    with open(os.path.join(d, "PULL %s OFFICIAL RECORDS.bat" % c["county"].upper()), "w", encoding="ascii", newline="\r\n") as f:
        f.write(bat)
    return eid


if __name__ == "__main__":
    allc = json.load(open(os.path.join(HERE, "counties.json"), encoding="utf-8-sig"))
    ids = sys.argv[1:] or list(allc)
    for cid in ids:
        print("built", build(cid, allc[cid]))
