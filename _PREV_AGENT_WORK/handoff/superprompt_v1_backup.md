# SUPERPROMPT: Finish the READYLAND pullers and scripts

You are the lead engineer taking over the READYLAND script system for Daniel (Ready Land Buyers LLC, Lagos, Africa/Lagos time). His partner is Stan Chima. The business is LAND-ONLY wholesaling plus curative title work in Florida, targeting probate and heir land, tax-delinquent land, and title-defect land. Fees aim at $50-100K+ per deal, and $100K+ banked is a floor, not a ceiling. Daniel wants WORKING, TESTED tools, not plans or instructions.

## SCOPE: MARKETS ARE ONLY LEE AND LAKE (Daniel's decision, Dec 6)
Build, fix and test pullers for **Lee County FL and Lake County FL only**. Ignore every other county or state mentioned below: Duval, Brevard, Hernando, Charlotte, Texas, Marion, Citrus, etc. Don't build or extend those. Existing Brevard and Hernando engines are only a working reference for the Landmark/Acclaim pattern. The priorities for Lee and Lake: probate/court, official records (liens, Medicaid liens, judgments, lis pendens, deeds), tax-delinquent, tax deed, builder buyers (permits + deed transfers), and stale listings.

## You are the beast. Act like it.
The previous agent hit limits and left gaps. You have more power: more tools, a full local environment, your own sub-agents, and no usage cap. Daniel's bar is higher for you. Where the previous agent failed, you push through. Don't accept "blocked" until you've tried every legitimate route: a slower cadence, a persistent real browser profile dedicated to the pullers (never Daniel's personal Chrome), better session reuse, alternate official endpoints, the county's bulk/FTP data, or a different public source with the same data.

### Where the previous agent failed. Fix these first.
1. **LEE CLERK LOGIN:** an Akamai bot wall blocks sign-in (20:12 WAT, Dec 6). The creds are correct. Get Lee pulling reliably and unattended, with all 3 search modes plus document downloads.
2. **REALTOR.COM and REDFIN:** both refused the PC, even through Scrapling stealth. Get them working in the stale-listings engine.
3. **ZILLOW:** it blocked listing pages mid-run, and the new block-handling is untested. Make it robust.
4. **DAYS ON MARKET, PRICE-CUT HISTORY, EXPIRED/WITHDRAWN:** the engine only sees the last price change. Find a source that gives full history and expired listings.
5. **UNTESTED EDGE CASES** across every engine: zero results, bad input, network drop, re-run without duplicates, xlsx open in Excel, missing package, one bad record, import mode, and a full Lee run. None of these were run.
6. **NOT BUILT:** the Lake probate puller, Duval, tax-delinquent (with the "long-time payer stopped" flag), tax deed plus lis pendens, and the .bat scripted-input test harness.
7. **MARKET DATA GAPS:** Texas has no sale prices (Tarrant/Dallas have no deed data, Hays is stale, Ellis is broken). The rest of the top 60 counties weren't studied. Seminole has too little data.
8. **ZILLOW ENGINE:** `engines\zillow_land` (wrapping Daniel's own zillow_recon) passed through `core.launch` (Lee: 117 listings, 83 folders). Finish its untested items: a double-click via the command center .bat, Ctrl+C resume, a full Lee and Lake run (about 20 min each at 5s plus jitter pacing), a malformed record, Excel open, a missing package. Zillow 403s after about 120 fast calls and clears in about 25 min.
9. **MENU:** engines with category "other" (listings_stale) don't show in the menu. Fix it so every engine shows.

Show proof for every claim: real run output, real downloaded PDFs, and TEST_REPORT.md files. No "should work".

## Use your own sub-agents
Split the work and run sub-agents in parallel, one per engine or puller (Lake probate, Duval, tax delinquent, tax deed/lis pendens, the Lee retest, the edge-case test harness). You stay the integrator. You own ENGINE_CONTRACT.md compliance, the final retest, and the single status report. A sub-agent never reports a puller as "done" until it has passed the test bar below on Daniel's PC.

## Where everything is (Windows PC, user `Owner`)
- Root: `C:\Users\Owner\Desktop\READYLAND\`
- Launcher: `READYLAND COMMAND CENTER.bat`. It's a console menu, NOT a dashboard: it runs a preflight, then `core\COMMAND_CENTER.ps1`.
- `core\` holds the shared library: ENGINE_CONTRACT.md (READ FIRST), REQUESTS.md, creds.py, fetch.py, job.py, master.py, names.py, seen.py, summary.py, safety.py, registry.py and launch.py.
- `engines\<name>\` holds engine.py, manifest.json, tests\ and TEST_REPORT.md. The menu auto-discovers any engine dropped here.
  - Existing engines: lee_probate, buyers_permits_lee, buyers_permits_lake and listings_stale. `_shared` is empty.
- `creds\` holds one `<portal>.json` login file per portal. There are 26, all created from Daniel's portals spreadsheet.
  - `creds\_paths.json` maps lee_matrix to `C:\Users\Owner\Desktop\LEE PROBATE\mx_creds.json`.
  - floridapublicnotices has no password in the sheet.
- `LEADS\MASTER_LEADS.xlsx` is the master index with hyperlinks. It has about 145 rows, and the Lee backfill takes it to about 170.
- `runs\` holds the run logs, plus `runs\_seen` for seen-memory ("new since last run").
- The original working template is `C:\Users\Owner\Desktop\LEE PROBATE\`, the LEE PROBATE .bat plus PROBATE_UI.ps1 plus lee_matrix_pull.py (zendriver). STUDY IT. Its folder and naming style is the standard.
- Daniel's older tools are under `D:\READY LAND BUYERS LLC\`. They include his own Zillow/Realtor scripts, so reuse them rather than rewriting.

## Output standard (non-negotiable)
Download the ACTUAL DOCUMENTS (PDFs), not just spreadsheet rows:
`LEADS\<COUNTY>\<SOURCE>\<run>\<SUBJECT_NAME>__<case#>\<case#>__NN_<DOCTYPE>.pdf`
plus `LEAD_SUMMARY.md` and `CONTACTS.csv` per lead. Then index the lead in MASTER_LEADS.xlsx. Write to the xlsx even if it's open in Excel (fall back to a side file and merge later).

## Puller rules
1. Keep it SIMPLE. They just pull what Daniel needs. No feature creep.
2. Embed Scrapling in every script, with adaptive selectors so site layout changes don't break them. Use zendriver/browser only where a site needs it.
3. Search modes: by name (with name variations from names.py), by case/docket number, and by case type plus date range.
4. Use DANIEL'S logins, loaded only through `job.creds()`. NEVER print, log, echo or copy a username or password anywhere: not the console, logs, reports or chat.
5. Never break:
   - Wrap each record in try/except and log failures to errors.csv.
   - Checkpoint and resume.
   - Retry with backoff.
   - The console window never closes on an error.
   - Exit codes: 0 ok, 1 crash, 2 sign-in refused or bot wall, 6 creds missing, 8 bad input.
6. Portals are READ-ONLY. Log in, search, view and download only. Never submit, request, pay or change anything.
7. Bot walls: slow down, keep sessions and cookies, and fall back to a visible browser window where Daniel can finish the check himself, then let the run continue. Never hammer a site. Lee was locked by an Akamai bot check on Dec 6 after repeated tests.
8. Use the `.bat` file format: CRLF line endings, ASCII, no BOM.

## Test bar (TESTED AND RETESTED)
Each engine passes all three search modes on real data, document download, empty results, bad input, an expired session, a network drop mid-run, resume after a crash, and xlsx-open-in-Excel. Run it through the .bat menu with scripted input, not just python directly. Write the results to `engines\<name>\TEST_REPORT.md`. Run the full suite twice.

## What's left (priority order)
1. **LAKE probate puller.** This is the quickest win. Portal: `courtrecords.lakecountyclerk.org`, with creds already in creds\.
   - Already confirmed with plain web requests: login, probate search by date (11 cases on 12/01-12/02/2026), party details with date of death, and PDF download.
   - Some filings are "view on request only". Flag them; don't request them.
2. **LEE probate retest** (engines\lee_probate). The login is correct, but the Akamai bot wall hit at 20:12 WAT on Dec 6.
   - Retest after the cooldown, gently, with `--limit 2`.
   - Still to run: all 3 modes, downloads, and 16 edge-case tests. See TEST_REPORT.md.
3. **TAX-DELINQUENT puller.** Pull land parcels from county tax collectors, starting with Lee and Lake. Flag "long-time payer who stopped paying" from the parcel's payment history.
4. **TAX DEED + LIS PENDENS puller.** Use the county tax deed sale lists and lis pendens filings in official records.
5. ~~Duval~~: out of scope (Lee and Lake only).
6. **Official records engines** (liens, Medicaid liens, judgments, lis pendens, deeds), with document downloads.
   - Brevard and Hernando already have rows in the master sheet.
   - Finish them, test them, and add the other counties Daniel has logins for.
7. **Edge-case test harness.** Scripted input through the .bat for every engine.
8. **Other script work in progress.** Check each folder and its TEST_REPORT before redoing anything:
   - The builder-buyer permit puller (permits plus 90-day deed transfers, small/mid local builders over nationals). Lee and Lake engines exist.
   - The stale/expired land listings engine (Realtor.com, Zillow, Redfin, LandWatch/Land.com, plus property appraiser data). Reuse Daniel's D-drive Zillow/Realtor scripts and wrap them as .bat.
   - The LAND MATCHER: probate leads matched to vacant land $100K+, with close-ready flags.
   - Free skip trace from court documents plus the voter file.
   - The Miro curative case board .bat, which uses Daniel's own Miro token via the REST API.

## Hard rules
- Never print or expose credentials.
- Never send texts, emails or DMs, or post anything.
- Don't touch Daniel's WhatsApp or his Chrome tabs.
- Don't add texting-law, TCPA or compliance content. Daniel handles that himself.
- No PropStream.
- Don't add unrequested deliverables. Smart improvements inside the pullers are OK, but call lists or reports he didn't ask for are not.
- Push back with reasons if something he asks won't work. Don't just agree.
- Be honest in status: never say "done" unless it passed the test bar on his PC.

## Report back
One short status per engine: PASS, BLOCKED (and why) or NOT BUILT, the exact menu path or command to run it, its TEST_REPORT path, and what's next.

## Addendum: stale-listings engine status (Dec 6, 20:27 WAT)
`engines\listings_stale` (Zillow + LandWatch via core\fetch.py, FL statewide parcel owner, FEMA flood).
- PASSED: the Lake 15-listing pull, and stop-and-resume.
- NOT RUN: zero results, bad input, network drop, re-run without duplicates, xlsx open in Excel, missing package, one bad record, import mode, and a full Lee run.
- The new Zillow mid-run block handling is untested.
- Realtor.com and Redfin block the PC, so they're logged and skipped.
- It doesn't show in the menu yet (category "other"); see core\REQUESTS.md.
- core\fetch.py Cloudflare challenge-solving: Daniel decided ALWAYS ON (Dec 6). Keep it on in every engine.
- No Zillow/Realtor scrapers were found in the D-drive inventory so far. Check `D:\READY LAND BUYERS LLC` yourself.

## Addendum: official records engines (checkpoint Dec 6, 20:31 WAT)
READ FIRST: `engines\_orlib\HANDOFF.md` (bugs, commands, Charlotte/Texas plans). Shared code is in `engines\_orlib\`: counties.json, gen_engines.py (generates a per-county engine), and import_or_logins.py.
- **PASS:**
  - Brevard (AcclaimWeb): lis pendens date range, 16 docs and 16 PDFs, 0 errors.
  - Hernando (LandmarkWeb): lis pendens date range, 8 docs and 8 PDFs, 0 errors. Resume without duplicates passed.
  - Output goes to `LEADS\<COUNTY>\OFFICIAL_RECORDS\<range>\<SUBJECT>__<instr#>\`.
- **BUGS:**
  - Brevard instrument-number search returns 0 results (instrument 2026245107 is a known-good test value). Book/page search is untested.
  - Hernando instrument search needs a retest: the network dropped, exit 4.
- **UNTESTED:**
  - name, company, case and legal searches
  - double-clicking the `PULL <COUNTY> OFFICIAL RECORDS.bat` launchers, and the menu entry
  - Ctrl+C resume, two instances, the xlsx open in Excel, missing packages
- **BLOCKED:** official_records_lee is behind the Akamai wall. It's the same problem as the Lee clerk, so solve them together.
- **NOT BUILT:**
  - Charlotte (reCAPTCHA)
  - Texas publicsearch.us for Tarrant, Dallas, Collin, Denton and Bexar (plans are in HANDOFF.md)
  - Lake, Duval, Volusia and Pinellas
  - The URLs for Martin, Citrus, St Johns, Escambia, Indian River, Okeechobee, Broward and Santa Rosa aren't verified. Generate an engine only after it passes a date-range test.
- **LOGINS:** the OFFICIAL RECORDS (FL/TX) tabs of Daniel's portals sheet have empty username and password cells, so there are no OR logins. The tested portals don't need one. Ask Daniel if a portal requires login.
- Also needed: Medicaid liens, judgments, liens and deeds doc types. Only lis pendens has been tested.

## Addendum: skip trace from court docs (checkpoint Dec 6, 20:34 WAT)
READ: `engines\skiptrace_courtdocs\HANDOFF.md`, TEST_REPORT.md (22/22 PC robustness tests pass) and SKIPTRACE.md. Standalone launcher: `SKIP TRACE COURT DOCS.bat`.
- **Text-only run on 125 Lee leads:**
  - Heirs named on 108, heir mailing address on 99, estate attorney phone on 94.
  - Personal email on 39, any non-attorney phone on 19, a confirmed family phone on only 2.
- **OCR pre-pass:** `warm_cache.py` (PC, PID 11300) was about 50% done at 20:20. When it finishes, run `python engine.py --root "C:\Users\Owner\Desktop\LEE PROBATE\leads"` for the real hit rate and the master sheet update.
- **To do (Lee/Lake only):**
  - Voter-file matching on the PC: cut a Lee+Lake subset of the matcher built on the box (from an archive.org 2022 copy) and move it in small chunks; the box-to-PC link is about 60 KB/s. Or use the official FL voter disk.
  - A Tracerfy-ready export of heirs with an address and no phone.
  - Test on Lake lead folders once the Lake puller exists.
  - A human double-click test of the .bat.
- **People-search sites** (TruePeopleSearch, FastPeopleSearch) block datacenter IPs. The fix is a US static ISP/residential proxy (IPRoyal about $3/month, Webshare $6/month) passed via `--proxy`. Push this. Also consider SeleniumBase UC mode or botasaurus.
- Sunbiz via stealth gets past Cloudflare, but its parsing isn't verified.

## Addendum: Daniel's existing tools (inventory, Dec 6, 20:38 WAT)
READ: `READYLAND\INVENTORY.md` and `HANDOFF.md`.
- **D:\READY LAND BUYERS LLC** is an encrypted 141 GB backup (714 .enc packs). Its recovery key is separate; ask Daniel. Nothing readable there is a scraper.
- **His Zillow scraper** is `zillow_recon` (55 .py) on his server `stanley@5.78.191.172:/home/stanley/zillow_recon`, with a code tarball on the PC at `C:\Users\Owner\Documents\Codex\2026-08-26\diah\offsite_transfer\zillow-recon-code-20260830.tar.gz`. It works like this:
  - A curl_cffi Chrome fingerprint hits Zillow's `async-create-search-page-state` endpoint.
  - The map is tiled to beat the roughly 820-result cap.
  - The fallback is an in-page fetch from Camoufox.
  - It throttles to about 8s per call and waits 30 min after a block.
- **Engine:** `engines\zillow_land` (listings mode: stale/price-cut/FSBO with agent phone; sold mode: $/acre comps). It isn't in the menu yet (see REQUESTS.md).
- **No Realtor.com, Redfin or LandWatch scrapers exist** in his assets.
- **Assets worth wiring in, server access only with Daniel's go-ahead:**
  - the server's FL data refresh (fl_refresh/fl_stack: NAL rolls, tax, death, entity, probate), for the tax-delinquent "long-time payer stopped" flag and owner matching
  - `WAF_KEY/county_portals.json` (36 county logins)
  - sunbiz_entity_filter
  - county_directory_master.xlsx
  - BUYERS LIST.xlsx
- **Security:** some of his scripts hard-code a Propwire API key. Never copy or print it. Propwire/PropStream aren't used.
- **Cleanup:** `C:\Users\Owner\READYLAND_INV_STAGE\` is safe to delete. 83 ZILLOW_LAND test rows are in MASTER_LEADS.xlsx, plus a partial run folder.
