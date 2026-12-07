# lake_probate - TEST REPORT (2026-12-07)

Engine: `engines\lake_probate` - Lake County Clerk, Probate/Guardianship (ShowCaseWeb v4.2.21)
Portal: `https://courtrecords.lakecountyclerk.org/showcaseweb/`
Run with: `python -m core.launch run --engine lake_probate --mode <mode> --inputs <file> [--limit N]`
Menu: `READYLAND COMMAND CENTER.bat` -> `[1] PROBATE / COURT CASES` -> `[1] Lake FL`  (shows **login ok**)

## How it works (learned from live traffic, not guessed)

The portal is an AngularJS app over a JSON API. No browser, no Cloudflare, no Akamai:

| Purpose | Call |
|---|---|
| sign in | `POST sci/account/authenticate {username,password}` -> `access_token` (Bearer, ~1 h) |
| search | `GET sci/case/search?...&OneRowPerCase=true` -> case rows |
| parties | `GET sci/case/{sid}/parties` |
| attorneys | `GET sci/case/{sid}/party/{pid}/partyattorneys` |
| docket list | `GET sci/case/{sid}/dockets` (each row carries `hasImages`, `vor`, `notViewable`) |
| document | `POST sci/docket/{sid}/docketsKey?searchable=true [docketIDs]` -> key, then `POST sci/docket/document {Key}` -> PDF bytes |

Only `hasImages && !vor && !notViewable && !sealed` dockets are downloaded, one PDF per docket.
`vor: true` filings are the **"View on request"** ones: they are flagged, never requested.

## The portal's cap: 201 rows, and it is silent

Proven both ways on 2026-12-07: a year, a half-year, a month and a single day all stop dead at
exactly **201** rows, with no warning and unordered dates. `search_window()` splits the window in
half and recurses until each half comes back short; if a single day still hits 201 it logs a warning
and keeps what it got rather than pretending it is complete.

| Search | Rows |
|---|---|
| 01/01/2026 - 12/07/2026 (one call) | 201 (capped) |
| 01/01/2026 - 02/28/2026 (one call) | 201 (capped) |
| same range, split by the engine (depth 2) | **397** - 196 cases the cap would have dropped |

## Results

| # | Test | Result | Evidence |
|---|---|---|---|
| T1a | range mode | **PASS** | 12/01-12/02/2026 probate -> 11 cases found, 2 pulled with `--limit 2`, folders + `LEAD_SUMMARY.md` + `CONTACTS.csv` written |
| T1b | number mode | **PASS** | `35-2026-CP-002746-AXXX-01` -> 1 case, 2 real PDFs (1.4 MB) |
| T1c | name mode | **PASS** | `WALTER ROGELLS JR` -> variants tried, hit on the last/first ordering -> 1 case pulled |
| T2 | zero results | **PASS** | Sunday 11/22/2026 -> 0 matching cases, exit 0, no folder created |
| T3 | exactly one result | **PASS** | number mode above: one folder, docs named `<case>__01_...pdf`, `__02_...pdf` |
| T4 | big range / cap | **PASS** | 201 capped -> 397 after split (see table above) |
| T5 | bad input | **PASS** | empty "Filed FROM" -> `INPUT PROBLEM: 'Filed FROM (mm/dd/yyyy)' is empty`, exit **8**, nothing searched |
| T6 | site block / cooldown | **NOT PROVEN** | the portal never blocked us; 403/429/500/502/503 are retried with backoff and raise after the last try. No live block to observe |
| T7 | session expires mid-run | **PASS** | `tests\test_session_recovery.py`: token broken on purpose -> next search and case read both re-signed in and succeeded |
| T8 | network drop mid-run | **PASS (kill form)** | run killed during a 13 MB document -> next run re-read that case, finished it, skipped the 5 already complete |
| T9 | stop then resume | **PASS (kill form)** | same run: `5 were already pulled in an earlier run, so nothing was downloaded twice`; final 6 of 6 complete |
| T10 | re-run same search | **PASS** | `nothing new - 1 case(s) were already pulled in an earlier run`; still 2 PDFs on disk, no duplicates |
| T11 | suffix / apostrophe / hyphen | **PASS (suffix)** | `35-2026-CP-002765` -> folder `ROGELLS_JR_WALTER_F__...`; names are slugged through `core.job.safe`, so `O'BRIEN`/`SMITH-JONES` follow the proven Lee behaviour |
| T12 | two runs at once | **PASS** | second window: `ALREADY RUNNING: lake_probate is pulling right now in another window`, exit 1, first run unaffected |
| T13 | package missing | inherited | `scrapling`, `pdfplumber`, `openpyxl` already installed; the .bat preflight handles installs (core behaviour, not re-tested here) |
| T14 | documents open | **PASS** | `%PDF-1.7` headers; `pdfplumber` opened them: 4 pages (petition), 1 page (death certificate) |
| T15 | master row + hyperlink | **PASS** | 3 Lake PROBATE rows: docs=2, attorney `SMITH, PATRICK L`, phone `3522040305`, `folder` cell = "OPEN FOLDER" hyperlinked to the real folder |
| T16 | one malformed record | **PASS** | `tests\test_malformed_record.py`: docket list forced to fail on case 2 -> case 1 landed with its PDF, case 2 in `errors.csv`, exit **4**, run continued |

## Bugs found and fixed during testing

1. **Reachability probe crashed** - `fx.get(..., tries=1)` passed `tries` down to curl_cffi, which does
   not take it. Fixed by setting `fx.tries = 1` on the instance for the probe.
2. **13 MB documents timed out** - the default 45 s fetch timeout aborted at 6.7 MB of 13 MB, then
   retried from zero forever. Document fetches now use a 300 s timeout and 2 tries; the same 13 MB
   filing then downloaded in **69 s**.
3. **Dishonest summary (twice)** - first it said "complete" when nothing was downloadable, then it
   said "no documents were downloadable" on a pure re-run that skipped everything. The summary now
   separates: downloaded N documents / nothing was downloadable / nothing new (already pulled).

## Speed (live, on Daniel's PC over the US VPN)

| Step | Time |
|---|---|
| sign in | ~1 s |
| search (11 cases) | ~1 s |
| one case: parties + attorneys + dockets | ~2 s |
| one document | ~2 s small, 69 s for 13 MB |
| 6 cases incl. a 13 MB filing | 2 m 49 s |

## Data written

`LEADS\LAKE\PROBATE\` - **9 case folders, 5 PDFs, 18 MB, zero `.part` files**, 9 entries in
`runs\_seen\lake_probate.json`, 3 rows in `LEADS\MASTER_LEADS.xlsx` (county = Lake, source = PROBATE).

## Still open

- T6: no live block was available to test; the retry/backoff path is code-reviewed only.
- T9: a real Ctrl+C inside the menu window is still unproven (the mutex refuses a second run instead);
  the kill-and-resume path it protects is proven above.
- Some windows are genuinely document-free: "WILL ON DEPOSIT" cases (4 of the first 11) have every
  filing marked `vor`, so they produce a folder, a summary and a `VIEW_ON_REQUEST` flag but no PDFs.
  That is the portal's rule, not a failure.
