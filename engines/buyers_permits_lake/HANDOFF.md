# HANDOFF: buyer puller engines (buyers_permits_lee, buyers_permits_lake)

Written 2026-12-06, about 20:30 WAT. Both folders hold the same engine.py, buyers_lib.py and rl_fetch.py. The county comes from manifest.json.

## What it does
For one county and a date range, the engine:
1. pulls real new single-family permits from the county's permit portal;
2. pulls vacant-lot deeds to LLC, corporate and builder buyers;
3. joins each permit parcel to its earlier vacant-lot sale (lot price, date, lot size);
4. groups everything by buyer entity (owner-to-builder aliasing) and assigns a tier: NATIONAL, LANDBANK/BTR, LARGE LOCAL (>50/yr), SMALL/MID - CALL FIRST (5-50/yr), or MICRO;
5. writes the outputs below.

Outputs:
- `LEADS\<COUNTY>\BUYERS\<RUN>\BUYERS_<COUNTY>.xlsx`, with tabs CALL_FIRST_SMALL_MID, ALL_BUYERS, NATIONAL_LARGE, PERMITS_RAW, DEEDS_RAW, BUYER_QUESTIONS and SOURCES.
- One folder per buyer, containing PERMITS.csv, DEEDS.csv, permit detail HTML/JSON, BUYER_SUMMARY.md, CONTACTS.csv and buyer.json.
- `LEADS\BUYERS_MASTER.xlsx`, an upsert that keeps the user columns call_status, notes, assigned_to and last_called.
- Buyers are not seller leads, so the engine does NOT write leads.jsonl or MASTER_LEADS. It writes run_dir\buyers.jsonl instead.

Sources:
- **Lee**
  - Permits: LEECO Accela (weekly CSV export, then a detail page per permit for contractor, license, phone, email, parcel and subdivision) and the Cape Coral EnerGov ArcGIS feed.
  - Deeds and lot prices: Lee County GIS ParcelAddress layer (S_1..S_3 sales, VI='V').
- **Lake**
  - Permits: Lake County Building Services "Permits Issued by Type" report (SF+SA), using its CSV export. The site is behind Cloudflare.
  - Deeds and lot prices: FL DOR SDF+NAL 2026F roll. It lags, with sales only through 09/2026.

## Fetch layer (Scrapling, user requirement t90u)
- `rl_fetch.py`:
  - normal HTTP goes through Scrapling `FetcherSession` (curl_cffi with Chrome impersonation);
  - protected portals go through `StealthyFetcher` (solve_cloudflare), or `DynamicFetcher` on Scrapling builds that ship it;
  - camoufox is the last fallback.
- Scrapling 0.5.x has no DynamicFetcher, so StealthyFetcher is used.
- rl_fetch automatically uses `core.fetch` if a shared module with `http_session()`/`browser_run()` appears in READYLAND\core. **No shared core\fetch.py exists yet** (ENGINE_CONTRACT.md has no Scrapling or TESTING section). Proposal: copy rl_fetch.py to core\fetch.py.
- Behaviour on errors:
  - 403/429/503: back off, then raise `Blocked` (exit 2).
  - Network errors: 2 retries, then the source is marked partial (exit 4).

## Run commands (PC)
- From the menu: `READYLAND COMMAND CENTER.bat` and pick the engine. The menu group has been requested in core\REQUESTS.md.
- Direct: `cd READYLAND\engines\buyers_permits_lee` then `python engine.py --job <run_dir>\job.json` (job.json format is in ENGINE_CONTRACT.md section 3).
- Inputs:
  - date_from and date_to (mm/dd/yyyy);
  - deed_days (default 90);
  - sources (multi);
  - details (bool; Lee detail pages take about 2 s per permit);
  - sunbiz (bool);
  - top_buyers (int).
- Tests: `python tests\run_tests.py <work_dir> [quick]`. The quick mode covers bad input, missing package, zero results and network down. The full mode adds a real run, re-run without duplicates, master edit preservation, network drop then resume, and an xlsx locked in Excel (Windows only).
- First time on a new PC: `scrapling install` (the .bat already does this). For Lake, camoufox is the fallback only.

## Exit codes
- 0: done; zero results also exit 0, with a message.
- 1: bad input or missing package, with a plain message.
- 2: bot wall.
- 3: portal page not usable.
- 4: partial or network down. Resume finishes it; all exports and details are cached in run_dir\cache and written atomically.
- Ctrl+C: exit 4 with a "Resume" message.
- Per-record errors are logged to run_dir\record_errors.log and skipped; they are never fatal.
- If BUYERS_<C>.xlsx is open in Excel, the run is saved as BUYERS_<C>_NEW_HHMMSS.xlsx instead. If BUYERS_MASTER is open, the engine warns and continues.

## Tested
See TEST_REPORT.md for details.
- **Box (Linux)**
  - Lee: all 6 quick tests pass. Real runs: Nov 2026 gave 485 permits, 1,273 deeds, 405 buyers and 157 small/mid. Ctrl+C (SIGINT) followed by Resume worked.
  - Lake: all 6 quick tests pass. Real run Jun-Nov 2026 gave 695 permits (matching the portal count), 647 deeds, 166 buyers and 32 small/mid. Re-run produced no duplicates (1,361 files before and after), master edits were preserved, and stale master rows were removed.
- **PC (Windows, Python 3.12, Scrapling 0.5)**: Lee full test 12/13 PASS (real run, re-run without duplicates, drop then resume, Excel locks). The one fail was zero results while LEECO was rate-limiting the PC (429), which is a real block, not a code bug.

## Not tested / gaps
- Not tested on the PC:
  - a real double-click of the .bat through the menu;
  - the Lake engine;
  - Ctrl+C from a real console (the PC test kills the process instead).
- Sunbiz returns 403 from the box. It is untested from the PC; the engine skips it after 3 blocks.
- Lake: the 31-day chunks depend on the report page's HTML ids (listPermitType, rblSearchBy_0, txtStartDate, btnSearch, lbExcelExport). Its CSV does not quote commas; read_lake_csv() repairs those rows.
- Lake deeds lag (DOR 09/2026). The Lake Property Appraiser and Clerk sites are behind Cloudflare and were not built in.
- Lee covers only LEECO and Cape Coral. Fort Myers, Bonita, Estero, FMB and Sanibel are not pulled.

## Not built (next steps)
1. Scope is Lee and Lake only (per the user). Next: Lee city portals (Fort Myers, Bonita, Estero) and Lake cities (Clermont, Groveland, Minneola), plus a faster Lake deed source than DOR.
2. Move rl_fetch.py to core\fetch.py and add a TESTING section to ENGINE_CONTRACT.md.
3. HTML-to-PDF for the permit detail pages, because the contract prefers PDF.
4. Phone and email skip-trace for buyers that have no permit contact (deed-only LLCs).
