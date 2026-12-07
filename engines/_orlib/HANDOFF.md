# OFFICIAL RECORDS engines - HANDOFF (2026-12-06 20:35 Africa/Lagos)

Shared platform library: `READYLAND\engines\_orlib\` (no manifest.json, so the menu ignores it).
Thin per-county engines are generated from `counties.json`:
`python engines\_orlib\gen_engines.py <county_id> ...`
That creates `engines\official_records_<id>\` with manifest.json, engine.py and `PULL <COUNTY> OFFICIAL RECORDS.bat`.
Box copy of the source: /workspace/or_engines/RL/engines/_orlib/

## Files
- `run.py`: runner, modes, the standalone menu (`--interactive`), PDF building/validation, checkpoints, emit_lead.
- `acclaim.py`: AcclaimWeb adapter (Brevard, Broward, Santa Rosa, Pinellas-like).
- `landmark.py`: LandmarkWeb/Pioneer adapter (Hernando, Lee, Martin, Citrus, St Johns, Escambia, Indian River, Okeechobee).
- `transport.py`: HttpT (core Scrapling FetcherSession via job.fetcher().http()) and BrowserT (core.fetch.zendriver_session with in-page fetch).
- `doctypes.py`: doc-type groups (LP, liens, Medicaid/AHCA, code, judgments, deeds, tax deeds...), subject picking, flags.
- `counties.json`: one line per county.
- `import_or_logins.py`: reads the portals xlsx OFFICIAL RECORDS tabs and writes `creds\official_records_<county>.json`. It never prints values.
- `gen_engines.py`

## TESTED and working (real runs on DESKTOP-MT5CJ22 via `python -m core.launch run`)
- **Brevard (Acclaim), range mode, Lis Pendens 12/01-12/02/2026:** 16 documents, 16 PDFs (28 pages), 0 problems (verify_run.py).
  Output is in LEADS\BREVARD\OFFICIAL_RECORDS\2026-12-01_to_2026-12-02\<NAME>__<inst>\ with LEAD_SUMMARY.md, lead.json and the PDF.
- **Hernando (LandmarkWeb http), range mode, Lis Pendens 11/02-11/03/2026:** 8 documents, 8 PDFs (12 pages), 0 problems.
  - Subject names are correct: names split on the nameSeperator div, and UNKNOWN/TENANT placeholders are skipped.
  - A run killed mid-way was re-run into the same folder with no duplicates.
- Zero results finish cleanly with exit 0 and "0 matching documents".

## KNOWN BUGS / UNTESTED
- **Brevard number (instrument) mode returns 0 for a known instrument (2026245107).**
  - The fix tried: BookTypesDisplay=OR and BookTypeInfoCheckBox=3 in acclaim.py. It did not help.
  - Next step: capture the real browser POST for search/SearchTypeInstrumentNumber. It may need the __RequestVerificationToken or a GET to the form page first (session search type) before the GridResults call.
  - Book/page mode was changed the same way and is untested.
- Hernando number mode: the one test ended "internet connection dropped" (exit 4) while the PC link was flaky. Retest.
- Untested in every engine:
  - name, party, case and legal modes
  - the standalone .bat double-click and the READYLAND COMMAND CENTER menu entry
  - Ctrl+C resume, two instances, xlsx open in Excel, missing packages
  - the T1-T16 suite in ENGINE_CONTRACT.md section 10
- No TEST_REPORT.md has been written yet.
- **Lee** (`official_records_lee`, browser transport, generated but NEVER run successfully):
  - or.leeclerk.org is behind Akamai: curl_cffi gets 403, and direct SetDisclaimer gets "Access Denied" or "Challenge Validation".
  - It needs a visible zendriver browser with human mouse moves and about 30s+ of waiting.
  - Treat it as blocked until proven otherwise.
- Not built:
  - `charlotte.py`: plan below.
  - `publicsearch.py`: TX Tarrant/Dallas/Collin/Denton/Bexar.
  - Counties not yet verified: Lake, Duval, Volusia, Pinellas, Seminole and the others.
  - The counties.json bases for martin/citrus/st_johns/escambia/indian_river/okeechobee/broward/santa_rosa have not been checked. Do not generate those engines until each passes a range test.

## Logins
- The user's portals sheet OFFICIAL RECORDS (FL) and (TX) tabs have **empty Username/Password columns for every row**. import_or_logins.py ran and wrote 0 files.
- run.py `sign_in()` loads `creds\official_records_<county>.json` via job.creds() when the file exists. If the adapter has no `login()`, it logs that the portal searches publicly.
- No adapter implements `login()` yet. None of the tested portals needs a login to search or download.
- To use logins later:
  1. Fill the sheet.
  2. Run `python engines\_orlib\import_or_logins.py <xlsx>`.
  3. Re-run gen_engines (the manifest picks up creds).
  4. Add `async def login(self, creds)` to the adapter.

## Run commands (PC, PowerShell, from C:\Users\Owner\Desktop\READYLAND)
- Menu, by double-click: `engines\official_records_brevard\PULL BREVARD OFFICIAL RECORDS.bat` (same for hernando).
- Scripted, where in.json is e.g. `{"types":["Lis Pendens (pre-foreclosure)"],"date_from":"11/02/2026","date_to":"11/03/2026"}`:
  `python -m core.launch run --engine official_records_hernando --mode range --inputs in.json`
- Check output: `python C:\Users\Owner\or_recon\verify_run.py <run folder>`. It checks the PDFs open, the naming, LEAD_SUMMARY.md and lead.json.

## Plans for unbuilt adapters (recon done)
- **Charlotte** (recording.charlotteclerk.com, Kendo plus reCAPTCHA v3, browser transport):
  - Get a token: `grecaptcha.execute($('#siteKey').data('message'),{action:'render/viewdocument'})`.
  - POST /Render/GetDocumentView with additionalParmDocumentView() fields plus inToken.
  - Docs:
    1. POST /AjaxHandler/ProcessRequest with Request=GetDocument, App=OR, DocumentId, StartPage=1, EndPage=N, TotalPages=N, inToken and __RequestVerificationToken. This returns returnPath.
    2. Then request=PrintDocument, which returns the PDF url.
  - Doc type ids come from /Search/GetDocumentTypesCodeDesc (LP=32, LN=31, JUD=30, D=24, TD=201, DC=25, AFF=4, PRO=65, MTG=44, SAT=71).
- **publicsearch.us** (Cloudflare, browser transport):
  - Results: `/results?department=RP&limit=&offset=&recordedDateRange=YYYYMMDD,YYYYMMDD&searchType=quickSearch&searchValue=`, parsing the DOM rows.
  - Docs: open /doc/<id>, step through the pages capturing the signed `/files/documents/<id>/images/*.png` URLs, fetch them in-page, and merge them to a PDF.
