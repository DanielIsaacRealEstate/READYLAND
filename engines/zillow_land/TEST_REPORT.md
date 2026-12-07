# zillow_land - TEST REPORT (2026-12-06, run on the user's PC through `python -m core.launch run`, the same call the command-center menu makes)

Engine: `engines\zillow_land` (modes: `listings`, `sold`). Fetch layer: core.fetch.Fetch -> Scrapling `FetcherSession` (curl_cffi Chrome fingerprint), his Camoufox in-page fetch kept as fallback.
**NOT YET TESTED through a real double-click of `READYLAND COMMAND CENTER.bat`** (menu is interactive PowerShell; I could not drive it from here). Do that first.

| # | Test | Result | Evidence |
|---|---|---|---|
| T1 | listings mode, Lee, >=5 acres, 3 listing pages | PASS | exit 0; 117 raw rows; 83 motivated folders; 3 agent phones; xlsx+csv written; 83 MASTER_LEADS rows source=ZILLOW_LAND |
| T1b | folder content | PASS | `<zpid>__01_ZILLOW_LISTING.json`, `__02_ZILLOW_DETAIL.json`, lead.json, LEAD_SUMMARY.md, CONTACTS.csv |
| T1c | sold mode, Lee, 30 days, >=1 ac | PASS | exit 0; 10 comps; xlsx (Sold comps + Stats tabs) |
| T2 | zero results (min 5000 acres) | PASS (after fix) | "0 matching", exit 0, no folders. Fix: Zillow labels some sqft as "acres" (10,000 "acres"); values >1000 labelled acres now treated as sqft |
| T5 | empty counties / state "FLORIDA" / min_acres "abc" | PASS | exit 8, "Nothing was searched", no run started |
| T6 | bot wall (simulated, RL_TEST=block) | PASS | exit 2, plain advice. Real wall seen once (HTTP 403 after ~120 fast calls): engine waits 10 min cool-down once, then exit 2 with partial results kept |
| T8 | network drop (simulated, RL_TEST=drop) | PASS | exit 4, "check internet, RESUME" |
| T10 | re-run same search | PASS | master stayed at 83 ZILLOW_LAND rows (dedupe by zpid); folders overwritten, no duplicates |
| T11 | unknown county ("Narnia") | PASS | logged to errors.csv, run continues, exit 0 |
| T16 | one malformed record | **NOT VERIFIED** - the hook used zpid 0 which does not exist; per-record try/except is in the code (row-parse, listing-page, folder stages -> errors.csv) |
| T9 | Ctrl+C then RESUME | **NOT TESTED** - per-tile and per-listing checkpoints exist (state.json); resume path not exercised |
| T4 | big county (Lee all, ~6k+ listings) | **NOT COMPLETED** - first attempt (1.3 s gap) collected 3,365 rows over 15 tiles then Zillow returned 403 and the run was stopped by me; pacing raised to 5 s + 25 s pause every 30 calls (RL_GAP, RL_JITTER, RL_PAUSE, RL_COOL env vars override). Use min_acres/min_price to keep runs small |
| T12, T13, T14, T15 | second window / missing package / PDFs / Excel locked | NOT TESTED (no PDFs: documents are JSON; summary shows "Documents (0)" because it counts PDFs only) |

Known issues
- Zillow throttles by IP after ~100+ calls in minutes; wait ~25 min.
- Agent phone comes from the listing page; only the top N motivated listings (max_details) are opened.
- Zillow has no owner name. Match owners via the appraiser roll / `listings_stale` engine.
- LEAD_SUMMARY.md labels agent as "Petitioner / PR" (generic template).
- Test hooks: env RL_TEST=block|drop|slow|badrecord:<zpid>.
