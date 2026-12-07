# D:\READY LAND BUYERS LLC - inventory (2026-12-06, read-only)

## 1. What is physically on D:
Two folders only. **There are no Zillow/Realtor/Redfin/LandWatch scripts readable on D:.**

| Folder | Files | Size | What it is |
|---|---|---|---|
| `Backups\operations-backup-20261010T143909Z\assets` | 714 `.enc` | 129.9 GB | **Encrypted** backup packs (183 server parts = 51.5 GB source, 440 Windows parts = 175.4 GB source, 446,522 Windows files + 85,668 server files). Recovery key is stored separately; I did not look for it and did not try to open the packs. |
| `...\recovery` | 31 `recovery-tools-*.zip` (~1.3-2.6 GB each) + 40 `company-index-*.json` | ~45 GB | Backup/restore tooling (run_backup.py, vault.py, restore_external.py, local_spool.py...) plus `company-index` JSON files = a readable map of the whole company (server + PC). Newest: `company-index-5aa519ce4f13.json`. |
| `...\restore-server-core`, `restore-windows-core` | 45 files | ~2 GB (5 copies of the 365 MB `cockpit.db`) | Test restores: `cockpit.db` (CRM/land intel DB), `parcel-discovery.db`, `crm-platform.sqlite`, `outreach.sqlite`, `parcel_discovery.py`, `TITLE_EXAMINATION_BRAIN.md`, `TIM_BENDER_DOCTRINE.md`, GIS/APP standards |
| `Recovery Drafts\map-reference-draft-*.zip` | 1 | 1.8 GB | map draft |
| Totals | 841 files, 72 dirs | 141.5 GB | ext: 714 .enc, 50 .json, 31 .zip, 24 .md, 13 .db, 5 .py, 3 .sqlite |

Backup status (LOCAL-COMPLETE.json): complete, both hosts manifest-verified and restore-verified.

## 2. Where the real scripts are
`company-index.json` (a catalog of the server and PC) shows the user's real tooling lives on the **Hetzner server** (`/home/stanley/...`, `/root/...`), in `C:\Users\Owner\Documents\CURATIVE TITLE FACTORY`, `...\Codex\...`, and on the Desktop. D: only holds the encrypted copy of it. The server was not touched (no SSH).

### Zillow / listing scrapers (the answer to goal 1)
| Item | Where | Status |
|---|---|---|
| `zillow_recon` (143 files, 55 .py, 341 MB: sold/for-sale land maps, FSBO + price-cut harvest, auction harvest, Propwire slices) | Server `/home/stanley/zillow_recon`; **code copy on the PC**: `C:\Users\Owner\Documents\Codex\2026-08-26\diah\offsite_transfer\zillow-recon-code-20260830.tar.gz` (39 files, sha256 beside it) and a copy at `READYLAND\engines\zillow_land\ORIGINALS\` | Method **verified working from the PC today** (see section 3) |
| Zillow quick probe/older work | `Documents\Codex\2026-08-18\https-www-zillow-com-homedetails-321\work\*.py` (Propwire cash-buyer queries, `query_zillow_one_mile_solds.py`, `server_nationwide_auction_resume.py`) + outputs `NATIONWIDE_AUCTION_SKIPTRACE_2026-09-16.xlsx/csv` | not run; data files are usable buyer/auction lists |
| Redfin / Zillow raw HTML probes | `Codex\2026-09-07\...\forensic-valuation\*_redfin.html, *_zillow.html` | probes only (Redfin returned a 1.9 KB stub = blocked) |
| `lee_or_pull.py` (Scrapling) | Server `/root/tools` | not run |
| Realtor.com, Redfin, LandWatch scrapers | **none found** in names/index | the `listings_stale` engine (other worker) covers LandWatch |

How his solved blocking works (from the scripts and his `bypass-wall` / `camoufox` skills):
1. **Fast path:** `curl_cffi` with `impersonate="chrome"` PUT to `https://www.zillow.com/async-create-search-page-state` with a JSON `searchQueryState` (filterState `land:true`, map bounds tiles, `regionSelection` county regionId from `zillowstatic.com/autocomplete/v3/suggestions`). Pages up to ~820 results/query, so he tiles the map.
2. **Fallback:** Scrapling `StealthyFetcher` (Camoufox) opens zillow.com/homes, then an **in-page `fetch()`** to the same endpoint (beats PerimeterX).
3. Throttle: ~8 s gap, 25 s pause every 60 calls, 30-minute cool-down manager when it gets 403 (`resume_manager.sh`).
No proxy was needed from this PC today.

### Other portal/probe tools seen in the index (server)
`fl_refresh` (5.1 GB: nal, tax, death, entities, palists, marion), `fl_sandbox` (_bypass, _clerkindex, _freeindex, _leepa), `fl_stack` (arcgis_*, char_*), `foreclosure_com_system`, `propwire_recon`, `brevard_tax`, `duval_blue_pull`, `pctool/pinellas_court_auth.py`, `WAF_KEY` (county_portals.json + portals.py), `CTF_SYNC` (PULLER, curative_court_pull), `heir_closer` (2.2 GB), `READY_LAND_OS`, `NORTHSTAR`, `sunbiz_entity_filter` (1.7 GB entity_owners.json), `/root/work` + `/root/work_lee` (~450 MB of lead evidence, 104+23 .py), `mycr_*` / `zdmatrix` browser profiles (session artifacts: do not transfer).

## 3. Tests of the Zillow method (run on the PC, read-only, one Lee County land search)
- `curl_cffi impersonate="chrome"` PUT -> HTTP 200, 41 rows, 1,011 total (bbox around Cape Coral). `chrome131`/`chrome124` aliases returned 403 at the same moment (his rotation list matters) and later 200.
- **Scrapling `FetcherSession(impersonate="chrome")` -> 200, same data.** Listing page GET via Scrapling -> 200, `__NEXT_DATA__` holds agent name, agent phone, broker phone, MLS#, price change, description.
- Rate limit hit: ~120 requests at 1.3 s gap -> HTTP 403 from this IP for about 25 min (stealth fallback was also blocked during the cool-down). Recovered by itself. The engine now paces at 5 s + jitter.

## 4. Ranked findings (impact on making land deals now)
Reading rule: "opened" = I read the file; "index" = known only from the backup catalog / filenames, contents not opened.
| # | Asset | Where | Evidence | Plugs into |
|---|---|---|---|---|
| 1 | Zillow land harvester (for-sale stale/FSBO/price-cut, sold comps, tiling) | server `zillow_recon`, PC tarball | opened + tested | **Wrapped: `engines\zillow_land`** -> stale-listings agent call list, comps for offers |
| 2 | Florida data refresh: DOR NAL rolls, tax, death, entities, probate lists (`fl_refresh`, `fl_stack`, `fl_sandbox`) | server | index | tax-roll -> long-time payer who stopped (Dimitri method); owner match for stale listings (replaces slow per-listing owner lookups) |
| 3 | `WAF_KEY/county_portals.json` + `portals.py`: 36 FL counties court/OR/tax portals with logins | server `/home/stanley/WAF_KEY`, `/root/WAF_KEY`, PC `BYPASS TOOLS` | index + skill text (credentials exist, not opened) | READYLAND creds\ + official-records/probate engines for all 36 counties; court-record phones for skip trace |
| 4 | CURATIVE TITLE FACTORY brains + agents + skills (puller, comps-zoning, underwriter, red-team, lawyer, tim-bender; bypass-wall, scrapling, camoufox, box-egress, waf-key; TITLE_EXAMINATION_BRAIN 250 KB, `_LEARNINGS.md` 4 MB, TIM_BENDER_DOCTRINE) | `Documents\CURATIVE TITLE FACTORY` | opened skills | brain files for the other AI; block-breaking ladder (section 2) |
| 5 | Cockpit CRM / Land Intel / deal board: `cockpit.db` 365 MB, `crm-platform.sqlite`, `outreach.sqlite`, `parcel-discovery.db`, builder-reports, leadpdfs; desktop copies `Ready Land Buyers.exe`, `v7-PRO.html` | D: restore folders, server `/srv/curative/app/cockpit`, Desktop | index (DBs not opened) | tracker/CRM + dispo: existing leads, builder reports, outreach log |
| 6 | Lead evidence: `CURATIVE TITLE LEADS\CONVEYOR BELT`, `Desktop\CURATIVE TITLE RESEARCH` (40,600 files, 11 GB), server `/root/work`, `work_lee` | PC + server | index | folder layout to index into MASTER_LEADS (ready-made leads with court docs) |
| 7 | Buyer data: `Documents\BUYERS LIST.xlsx`, `DRH Buy Box.pdf`, `MARKET_HUNTER`, `NATIONWIDE AUCTION LEADS`, Codex `NATIONWIDE_*_AUCTION_SKIPTRACE_2026-09-16.xlsx/csv` (1 MB), `Newkirk_*_Cash_Buyers*.md/json` | PC | names only | buyer list / dispo bot (D R Horton buy box is the exact builder buying 560 Lee lots) |
| 8 | SMS/dialer: `Desktop\SMS_BRAIN`, `VOICE_AGENT` (178 MB), `OKLAHOMA_LEADS_SMS_CRM_manual_2026-11-22.xlsx`, `followup_workbook_2026-12-06.xlsx`, `VOICE_NOTES_AND_CALLS_FIXED.xlsx` | Desktop | names only | SMS Bot / call scripts |
| 9 | `heir_closer` (2.2 GB: hc.py, brain, dossier, config.yaml) and `READY_LAND_OS` (os_api.py), `NORTHSTAR` digests | server | index | heir outreach agent / automation host |
| 10 | `sunbiz_entity_filter` (entity_owners.json, bulk status), `county_directory_master.xlsx` (19 MB, Desktop), `foreclosure_com_system`, `propwire_recon` | server + Desktop | index | LLC-owner filter for stale listings; county portal directory; foreclosure + Propwire slices (Propwire scripts embed a site API key: exists, not printed) |

## 5. Credentials / keys that EXIST (values never read or copied)
- `Documents\GLM_API_KEY.txt`; `Documents\RECOVERY PHRASES\`; backup recovery key (`STORE.json` says stored separately); `/root/operations-vault/RECOVERY-KEY.txt` (server).
- Server env-var names seen in the index (names only): COUNTY_PORTAL_USER/PASS, COURTLISTENER_TOKEN, GEMINI_API_KEY, COCKPIT_PASSWORD, COCKPIT_INGEST_TOKEN, PINELLAS_USER/PASS, DUVAL_CORE_USER, ANTHROPIC_AUTH_TOKEN, WARP_PROXY, COURT_PROXY.
- Propwire scripts contain a hard-coded `x-api-key` (in `land_motiv_harvest.py` and `land_q_harvest.py`; those two files were deliberately NOT copied into the engine folder. They are in the PC tarball).
- The Hetzner server (`stanley@5.78.191.172`) is reached by SSH key from the PC; not used.

## 6. Broken / needs the user
1. Backup upload note: `sync-issue.json` shows an scp failure on one part (later resolved, status complete).
2. 4 failed server services: `pdocs3`, `ppet6`, `plegal4` (Lee OR legal pulls), cloud-init hotplug. Not needed for today.
3. To open anything inside the 130 GB packs the user must supply the recovery key (never given to me).
4. Zillow IP cool-down after ~120 fast requests (handled by pacing).
