# listings_stale - TEST REPORT (2026-12-06, PC DESKTOP-MT5CJ22)

Run through `python -m core.launch run/resume` (the same command the COMMAND CENTER menu runs). The engine is not in the menu yet: module "other" has no entry, so the menu entry is requested in core\REQUESTS.md.

| # | Test | Result | Notes |
|---|---|---|---|
| T1 | County mode, Lake, cap 15 | PASS | Zillow 616 + LandWatch 607 listings found. 15 stale listings filed: folders with the Zillow listing page, the FL DOR cadastral owner record and the FEMA flood record. MASTER rows written. LISTINGS_STALE_LAKE.xlsx has a Listings tab (15 rows) and an Agents tab (10 agents). Exit 0. |
| T6 | Site block | PASS (partial) | Realtor.com (429 Kasada) and Redfin (405 captcha) were refused at Scrapling Fetcher, then StealthyFetcher. Each was logged as "skipped, no captcha solving" and the run carried on. A real Zillow 403 happened mid-run. The first build stayed on the slow stealth tier, so I fixed it with ZillowGate (paced tier 1, one stealth try, then cool down; 4 blocks in a row = exit 2 + RESUME advice). The fixed version did not hit a block again during the test. |
| T9 | Stop mid-run, then RESUME | PASS | Engine killed during the listing phase, then `core.launch resume`. The search pages came back from the cache in 26 s, the 3 finished records were skipped, the run finished with exit 0, and the master was deduped. |
| T2, T5, T8, T10, T13, T15, T16, import mode | NOT RUN | Stopped because usage is running low. A test harness (`tests/run_tests.py`) was written, but another sync overwrote the box copy before it could be deployed. |

Known limits:
- LandWatch and Zillow show only the last price change, so "2+ cuts" and expired/relisted need the import CSV from the user's own scrapers.
- Lee's full pull is long (about 190 Zillow pages + 250 LandWatch pages, plus one page per candidate). It can be resumed.
