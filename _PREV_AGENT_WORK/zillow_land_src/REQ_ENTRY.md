
## 2026-12-06 - zillow_land (Zillow land listings + sold comps)
- Engine `engines\zillow_land` (module `other`, source `ZILLOW_LAND`). Please show it under a menu group **"LISTINGS (stale / price cut / comps)"** next to `listings_stale`.
- Two modes: `listings` (writes MASTER_LEADS rows, one folder per motivated listing, ZILLOW_LAND_<COUNTY>.xlsx/.csv) and `sold` (comps xlsx only, no master rows).
- Inputs include `counties` (type list), `state`, `min_acres` (text), `min_price`, `max_price`, `max_details` (ints). Launcher fills empty optionals with "" - engine treats "" as default.
- Runs are slow on purpose (5 s between Zillow calls; a full county takes ~20 min). If Zillow blocks, exit code 2 with partial results; RESUME continues.
- requires: scrapling, curl_cffi, openpyxl (already installed on this PC).
