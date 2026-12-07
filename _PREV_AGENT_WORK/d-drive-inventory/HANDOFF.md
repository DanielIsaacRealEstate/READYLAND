# HANDOFF - READYLAND / D-drive inventory (2026-12-06, 8:40 PM Lagos)

Owner: Daniel (Ready Land Buyers LLC), mentor Stan Chima. PC: Windows, `C:\Users\Owner`, PowerShell (use `;` not `&&`). Rules that still apply: read-only on portals, never print/copy credentials (refer to "login on file"), no sends/posts, no texting-law content, no PropStream, open links the user sends via OpenCLI profile 4mnkknwz.

## 1. What I found
- Full detail: `INVENTORY.md` (box: `/workspace/d-drive-inventory/INVENTORY.md`; PC: `Desktop\READYLAND\INVENTORY.md`).
- **D:\READY LAND BUYERS LLC holds only an encrypted backup** (141.5 GB, 841 files): 714 `.enc` packs (130 GB, key stored separately, not opened), recovery tools, 40 readable `company-index-*.json` catalogs, and restored copies of the CRM DBs. **No readable Zillow/Realtor script is on D:.**
- His **Zillow scraper exists**: server `/home/stanley/zillow_recon` (55 .py). A code copy is on the PC: `C:\Users\Owner\Documents\Codex\2026-08-26\diah\offsite_transfer\zillow-recon-code-20260830.tar.gz`. No Realtor.com / Redfin / LandWatch scrapers exist (Redfin probe returned a stub).
- His method works from this PC today (tested): curl_cffi/Scrapling Chrome fingerprint on Zillow's `async-create-search-page-state` endpoint; fallback Camoufox in-page fetch. Zillow rate-limits the IP (403) after ~120 fast calls (~25 min cool-down).
- Top assets (see INVENTORY section 4): server `fl_refresh` (NAL/tax/death/entity data), `WAF_KEY/county_portals.json` (36 FL counties logins), CURATIVE TITLE FACTORY brains/agents/skills, cockpit CRM DBs, lead evidence folders, buyer lists (BUYERS LIST.xlsx, DRH Buy Box, auction skiptrace files), SMS_BRAIN/VOICE_AGENT, heir_closer, sunbiz_entity_filter.

## 2. What is wrapped as an engine (and tested)
`C:\Users\Owner\Desktop\READYLAND\engines\zillow_land\` (box copy: `/workspace/zl/`)
- `manifest.json`, `engine.py` (Scrapling fetch layer, per-record error logging, checkpoints, atomic writes), `2023_Gaz_counties_national.txt` (his county table), `ORIGINALS\` (7 of his scripts, copied, originals untouched), `TEST_REPORT.md`.
- Modes: **listings** (for-sale land: stale / price cut / FSBO, agent name+phone+MLS# from listing page, folder per motivated listing, rows into MASTER_LEADS, `ZILLOW_LAND_<COUNTY>.xlsx/.csv` - the CSV matches the `listings_stale` "import" mode) and **sold** (comps with $/acre medians by acreage band and zip).
- Tested: T1, T2, T5, T6 (simulated), T8 (simulated), T10, unknown county, sold mode. **Not yet tested**: real double-click through the .bat menu, Ctrl+C + Resume, full-county run, malformed-record hook, Excel-open, missing-package install. See TEST_REPORT.md.
- It appears in the menu automatically (registry reads manifests). Menu group request is in `core\REQUESTS.md`.
- It is `module: other`, so no `.bat` of its own: the command center `.bat` is the launcher.

## 3. What is left
1. Double-click `READYLAND COMMAND CENTER.bat`, run zillow_land listings (Lee, min_acres 1, max_details 5) and sold; confirm menu inputs, summary screen and the master xlsx.
2. Finish T9 (Ctrl+C then RESUME), T4 (all of Lee in one run; expect 6k+ rows and ~150 calls, about 20 min), T16 (real broken record), T13 (missing package).
3. Add Lake and other counties in the same run; combine with `listings_stale` (LandWatch + owner match + flood) by importing `ZILLOW_LAND_<COUNTY>.csv`.
4. Realtor.com / Redfin: nothing exists. Redfin stub = blocked; a Camoufox in-page approach like Zillow's is the likely path. Not started.
5. Wrap the other server assets that make money fastest (INVENTORY #2, #3, #7): `fl_refresh` NAL/tax roll puller, county_portals into READYLAND creds, buyer list import. Server access is by SSH key from the PC (`stanley@5.78.191.172`); I never used it.
6. Open and verify the `index`-only assets in INVENTORY section 4 before relying on them.

## 4. Notes for the next agent
- Contract: `READYLAND\core\ENGINE_CONTRACT.md` (sections 8 Scrapling, 9 never-break, 10 testing). Launch headless test: `python -m core.launch run --engine zillow_land --mode listings --inputs file.json` from `Desktop\READYLAND`.
- Env overrides for pacing: RL_GAP (default 5 s), RL_JITTER (2.5), RL_PAUSE (25), RL_COOL (600). Test hooks: RL_TEST=block|drop|slow|badrecord:<zpid>.
- Zillow quirks: lotAreaUnit "acres" is sometimes square feet (fixed in code); ~820 results cap per query (engine tiles the county and splits tiles >800); no owner name on Zillow.
- Secrets: two of his scripts (`land_motiv_harvest.py`, `land_q_harvest.py`, plus `robust_resume.py`) embed a Propwire site API key; I removed those from the engine folder and from the box. Never copy them.
- Scratch to clean on the PC when done: `C:\Users\Owner\READYLAND_INV_STAGE\` (my staging: copies of the company index, recovery zip, tarball copy, test inputs, a 21 MB file-name scan). I did not delete it because it may be needed; safe to delete.
- Earlier first test run left `runs\zillow_land\20261206-200942-listings` (3,365 raw rows, partial) and test lead folders under `LEADS\LEE\ZILLOW_LAND\`; test rows (83 ZILLOW_LAND) are in MASTER_LEADS.xlsx. They are real listings, but delete the test runs if you want a clean sheet.
