
## 2026-12-06 - buyers_permits_lee / buyers_permits_lake (buyer puller engines)
- Please add a menu group **"BUYERS (who buys lots)"** listing every engine whose manifest has `"source": "BUYERS"` (auto-discovered via registry; no launcher code needed if groups are by module - module is `other`).
- These engines write `LEADS\<COUNTY>\BUYERS\<RUN>\BUYERS_<COUNTY>.xlsx`, one folder per buyer, and `LEADS\BUYERS_MASTER.xlsx`.
  They deliberately do NOT write `leads.jsonl` / MASTER_LEADS (buyers are not seller leads). They write `run_dir\buyers.jsonl` instead.
  Request: launcher should not expect leads.jsonl for source=BUYERS, and could add a "Open BUYERS_MASTER.xlsx" menu item.
- Documents: Accela permit detail pages are saved as `.html` (`<permit>__NN_PERMIT_DETAIL.html`), Cape Coral feed rows as `.json`, Lake report blocks as `.html`, Sunbiz detail as `.html`. If core gets an HTML->PDF helper, these engines can switch to PDF.
- requires: Lee = curl_cffi, pandas, openpyxl. Lake = + camoufox (first run: `python -m camoufox fetch`, ~1.3 GB) because the Lake County permit report sits behind Cloudflare.
- No creds. Read-only GET/search only.

## 2026-12-06 - listings_stale (stale/expired land listings, FL)
- Please add a menu entry (e.g. module 6 'STALE LAND LISTINGS') for engines with module 'other' + source LISTINGS_STALE; today module 'other' is not reachable from the menu.
- Multi-county engine: it files leads under LEADS\<COUNTY>\LISTINGS_STALE\<RUN>\ per listing county (launcher banner shows manifest county Lee only - cosmetic).
- Writes LEADS\<COUNTY>\LISTINGS_STALE\LISTINGS_STALE_<COUNTY>.xlsx (Listings + Agents). Docs are .html/.json (listing page, FL DOR cadastral owner, FEMA flood).
- Note: core.fetch StealthySession uses solve_cloudflare=True; standing rule is no captcha solving - please review.


## 2026-12-06 - zillow_land (Zillow land listings + sold comps)
- Engine `engines\zillow_land` (module `other`, source `ZILLOW_LAND`). Please show it under a menu group **"LISTINGS (stale / price cut / comps)"** next to `listings_stale`.
- Two modes: `listings` (writes MASTER_LEADS rows, one folder per motivated listing, ZILLOW_LAND_<COUNTY>.xlsx/.csv) and `sold` (comps xlsx only, no master rows).
- Inputs include `counties` (type list), `state`, `min_acres` (text), `min_price`, `max_price`, `max_details` (ints). Launcher fills empty optionals with "" - engine treats "" as default.
- Runs are slow on purpose (5 s between Zillow calls; a full county takes ~20 min). If Zillow blocks, exit code 2 with partial results; RESUME continues.
- requires: scrapling, curl_cffi, openpyxl (already installed on this PC).

