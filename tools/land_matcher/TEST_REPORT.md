# LAND MATCHER - TEST REPORT  (2026-12-06, Africa/Lagos time)

Tested on the user's PC (DESKTOP-MT5CJ22, Python 3.12.10) through `LAND MATCHER.bat`
(the real menu, input piped in: run number, Enter for the default $100,000, N, any key).
Data: `Desktop\LEE PROBATE\leads\2026-03-01_to_2026-03-31` (108 Lee March 2026 probate cases, ~2,560 PDFs;
27 of them had no lead.json / text cache, so the tool extracted their text itself).

| # | Test | Result |
|---|---|---|
| 1 | First run, no roll on the PC | FAIL then FIXED: the DOR listing came back wrapped in HTML through the fetch layer, so 0 files were found and the run stopped with a clear message (exit 3, no crash). Parser fixed. |
| 2 | Roll download + index on the PC | PASS after fix: Scrapling one-shot download was reset by the PC's connection (curl 56). Added a resumable download fallback. Lake (18 MB) and Lee (42 MB) downloaded from floridarevenue.com and indexed (215,805 + 563,025 parcels), ~16 min on this connection. |
| 3 | Live Lee parcel layer on the PC | FAIL then FIXED: same HTML-wrapped JSON; switched off after 5 failures and the run finished on the roll alone (graceful). Parser fixed; re-tested PASS. |
| 4 | Full .bat run, 108 March cases | PASS: exit 0, 222 s, 108 matched, 0 errors. 2 cases with vacant land $100K+ (both close-ready), 1 low-confidence row, 18 lead folders with any HIGH/MEDIUM parcel got PARCELS.md. |
| 5 | Re-run same run | PASS: 108 "unchanged - kept", 1 s, still 2 main rows (no duplicates), CASES sheet 125 rows = 108 + 17 loose leads (no duplicates). |
| 6 | LAND_MATCHES.xlsx locked (opened exclusively, like Excel) | PASS: saved as LAND_MATCHES_<time>.xlsx with a plain message; main file untouched. |
| 7 | Malformed record: corrupt PDF + broken lead.json | PASS: processed, "no vacant land match", exit 0, no traceback. (Test folder deleted afterwards.) |
| 8 | Bad input: --run to a missing folder | PASS: "That folder does not exist", exit 8. |
| 9 | Stale lock from a killed run | PASS: dead PID detected, run continued. |
| 10 | Menu scope | PASS: only Lee/Lake court-type runs listed (Brevard/Hernando/listing/Zillow runs hidden). |

Not tested: Ctrl+C mid-run on the PC (code path saves after every lead), OCR on scanned pages
(rapidocr is installed; the 27 no-text leads extracted via text layer), Lake lead folders (none exist yet),
two windows at once (lock code present, not exercised on the PC).
