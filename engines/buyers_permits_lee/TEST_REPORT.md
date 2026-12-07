# TEST_REPORT: buyers_permits_lee / buyers_permits_lake (2026-12-06, WAT)
Test runner: `python tests\run_tests.py <work_dir> [quick]`. It runs engine.py the same way the launcher does (`--job job.json`).

## PC: DESKTOP-MT5CJ22 (Windows, Python 3.12, Scrapling 0.5), Lee engine
Run 1 (quick, about 20:15): 6/6 PASS.

Run 2 (full, 20:37-20:43): 12/13 PASS. Details were turned off (RL_TEST_DETAILS=0) because Accela LEECO was returning HTTP 429 to the PC after an earlier test pulled about 65 detail pages.

| test | result |
|---|---|
| bad date / from>to / deed_days=abc | PASS (exit 1, plain BAD INPUT message, no traceback) |
| missing package (openpyxl) | PASS (exit 1, "MISSING PYTHON PACKAGES ... pip install") |
| zero results (1995 window) | Run 1 PASS (exit 0). Run 2 FAIL: exit 2, because LEECO was rate-limiting (429) at that moment. That exit is correct for a block, not a code bug. Re-check once LEECO cools down. |
| network down (dead proxy) | PASS (exit 4 "NETWORK/PORTAL UNREACHABLE ... Resume", about 60 s) |
| real run 11/16-11/30/2026 | PASS (exit 0: 205 SFR permits, 27 buyers, 22 small/mid) |
| re-run, no duplicates | PASS (189 files before and after; 0 duplicate master rows) |
| user call_status/notes kept in BUYERS_MASTER | PASS |
| network drop mid-run + corrupted cache files | PASS (exit 4, no crash) |
| Resume after drop | PASS (exit 0, all 205 permits back) |
| BUYERS_LEE.xlsx locked (open in Excel) | PASS (saved as BUYERS_LEE_NEW_204310.xlsx) |
| BUYERS_MASTER.xlsx locked | PASS (warns, exit 0) |

Earlier detail-page run on the PC: 63 of 153 detail pages fetched before LEECO returned 429. This led to a fix: after 3 blocked detail pages the engine stops fetching details, leaves the rest for Resume, and exits 4 instead of grinding on.

## Box (Linux): Lee + Lake
- Lee quick: 6/6 PASS.
- Lee real run (Nov 2026): 485 permits, 1,273 deeds over 90 days, 405 buyers, 157 small/mid.
- Ctrl+C (SIGINT) mid-run: exit 4 "Resume"; Resume then completed with exit 0.
- Lake quick: 6/6 PASS, after fixing zero results (the empty report has no download).
- Lake full: real run, re-run without duplicates and master edit preservation all PASS.
- Lake real run (Jun-Nov 2026): 695 permits (matches the portal count), 647 deeds, 166 buyers, 32 small/mid. Cloudflare was passed with Scrapling StealthyFetcher.

## Not tested
- A real double-click of the .bat through the menu. The menu group has been requested in core\REQUESTS.md.
- A full Lake run on the PC (only the quick pass was run there).- A real-console Ctrl+C on Windows (the PC test kills the process instead; SIGINT was tested on the box).
- Sunbiz from the PC (it returns 403 from the box).

## PC: Lake engine quick pass (20:47-20:53 WAT): 6/6 PASS
bad date / from>to / deed_days=abc / missing package / zero results (live Lake portal through Cloudflare via Scrapling, plus DOR deeds; exit 0, 193 s) / network down (exit 4). A full Lake run on the PC is still untested; on the box it was re-verified after the zero-results fix (695 permits, exit 0).


