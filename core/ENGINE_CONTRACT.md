# READYLAND ENGINE CONTRACT  (v1, 2026-12-06)

Every puller ("engine") plugs into `READYLAND COMMAND CENTER.bat` by dropping a
folder into `C:\Users\Owner\Desktop\READYLAND\engines\<engine_id>\`.
No launcher code changes are needed. Rules below are binding for all workers.

## 1. Folder layout (on the PC)

```
C:\Users\Owner\Desktop\READYLAND\
  READYLAND COMMAND CENTER.bat      <- the only thing the user double-clicks
  config.json                       <- leads_root, proxy per engine, defaults
  core\                             <- shared library (python package "core")
    ENGINE_CONTRACT.md  creds.py  profiles.py  master.py  leads.py
    names.py  job.py  summary.py  calllist.py  registry.py  ui.py
  creds\                            <- LOCAL ONLY. <name>.json per portal, or
    _paths.json                        _paths.json {"<name>": "C:\\path\\to\\existing.json"}
  engines\<engine_id>\
    manifest.json                   <- required
    engine.py (or any entry)        <- required
  runs\<engine_id>\<job_id>\        <- job.json, events.jsonl, leads.jsonl, run.log
  LEADS\
    MASTER_LEADS.xlsx               <- ONE index for every engine (hyperlink per folder)
    CALL_LIST.xlsx                  <- generated from the master
    <COUNTY>\<SOURCE>\<RUN>\<SUBJECT_NAME>__<record#>\
        <record#>__NN_<DOC_TYPE_IN_CAPS>.pdf   (or .tif/.jpg when the portal serves images)
        LEAD_SUMMARY.md   CONTACTS.csv   lead.json
```
`<RUN>` = `YYYY-MM-DD_to_YYYY-MM-DD` for date-range searches, otherwise a search label
(`NAME_SMITH_JOHN_A`, `NUMBER_26-CP-001234`). The existing
`Desktop\LEE PROBATE\leads\...` folders stay where they are and are only indexed.

## 0. DOCUMENTS ARE MANDATORY (user requirement)
Every engine MUST download the actual documents (PDF / images) for every lead it
reports - not just index rows. List-only output is a failed engine. No scattered
files: everything for a subject lives in its subject folder. MASTER_LEADS.xlsx is
only an index pointing (hyperlink) at the folders. If a document cannot be
fetched, record it in lead.json `missing_docs` and exit 4 so Resume retries it.

## 2. manifest.json

```json
{
  "id": "lee_probate",                 // == folder name, [a-z0-9_]
  "name": "Lee County - Probate / Court cases",
  "module": "probate",                 // one of: probate | official_records |
                                       //  tax_delinquent | tax_deed | skip_trace | other
  "county": "Lee", "state": "FL",
  "source": "PROBATE",                 // short tag used in folder names + dedupe
  "portal": "https://matrix.leeclerk.org",
  "entry": ["python", "engine.py"],    // run with cwd = engine folder; launcher appends --job <path>
  "creds": "lee_matrix",               // name looked up in creds\ (null if none)
  "creds_fields": ["email", "password"],
  "browser_profile": "lee_probate",    // dir name under %LOCALAPPDATA%\READYLAND\profiles\ (null = none)
  "requires": ["zendriver", "pdfplumber"],   // pip names; launcher offers to install
  "modes": [
    {"id": "name", "label": "Party name (auto variations)",
     "inputs": [{"key": "name", "label": "Name (LAST FIRST M or First Last)", "type": "name"},
                {"key": "date_from", "type": "date", "optional": true},
                {"key": "date_to",   "type": "date", "optional": true}]},
    {"id": "number", "label": "Case / doc number",
     "inputs": [{"key": "numbers", "label": "One or more, comma separated", "type": "list"}]},
    {"id": "range", "label": "Case/doc type + date range",
     "inputs": [{"key": "types", "type": "multi", "choices": ["Probate", "Summary Administration"],
                 "default": ["Probate"]},
                {"key": "date_from", "type": "date"}, {"key": "date_to", "type": "date"}]}
  ]
}
```
Input types: `text`, `name`, `date` (launcher normalises to mm/dd/yyyy), `list`
(comma separated -> JSON list), `multi` (choices -> JSON list), `int`, `bool`.

## 3. How the launcher calls an engine

`python engine.py --job "C:\...\READYLAND\runs\<engine_id>\<job_id>\job.json"`

job.json:
```json
{
  "job_id": "20261206-191500-name",  "engine": "lee_probate", "mode": "name",
  "inputs": {"name": "SMITH JOHN A", "date_from": "", "date_to": ""},
  "name_variants": ["SMITH JOHN A", "SMITH JOHN", "JOHN A SMITH", "SMITH J"],   // only for type=name
  "run_dir": "...\\runs\\lee_probate\\<job_id>",
  "leads_root": "C:\\Users\\Owner\\Desktop\\READYLAND\\LEADS",
  "run_label": "2026-11-01_to_2026-11-30",
  "lead_base": "C:\\Users\\Owner\\Desktop\\READYLAND\\LEADS\\LEE\\PROBATE\\2026-11-01_to_2026-11-30",
  "master_path": "C:\\Users\\Owner\\Desktop\\READYLAND\\LEADS\\MASTER_LEADS.xlsx",
  "creds_name": "lee_matrix", "profile_dir": "%LOCALAPPDATA%\\READYLAND\\profiles\\lee_probate",
  "proxy": null,  "show_browser": false,  "limit": 0,  "resume": true,
  "readyland_root": "C:\\Users\\Owner\\Desktop\\READYLAND"
}
```
A re-run with the same job_id (launcher "Resume last run") MUST skip finished work
(keep your own state file in run_dir or in the lead folders).

## 4. What an engine writes

Python engines: `sys.path.insert(0, readyland_root)` then `from core.job import Job`.
```python
job = Job.from_argv()                 # parses --job
creds = job.creds()                   # dict; NEVER print/log it
job.progress(done, total, "msg")      # progress bar in the launcher
job.log("text")                       # run.log + live view
folder = job.lead_folder("SMITH JOHN A", "26-CP-001234")   # -> lead_base\SMITH_JOHN_A__26-CP-001234
job.doc_path(folder, "26-CP-001234", 1, "Petition for Administration")  # -> ...\26-CP-001234__01_PETITION_FOR_ADMINISTRATION.pdf
job.emit_lead({...row...})            # appends to leads.jsonl AND upserts MASTER_LEADS.xlsx
job.finish(code, "summary text")      # writes result.json, returns code for sys.exit
```
Non-python engines just write the same files themselves:
- `run_dir\events.jsonl` one JSON per line: `{"t":"progress","done":3,"total":10,"msg":"..."}`
  or `{"t":"log","msg":"..."}`.
- `run_dir\leads.jsonl` one lead row per line (fields below). The launcher
  ingests it into the master after the engine exits (dedupe makes it idempotent).
- `run_dir\result.json` `{"code":0,"leads":N,"pdfs":M,"summary":"..."}`.

## 5. Lead row fields (master columns)  - all strings, "" if unknown

| key | meaning |
|---|---|
| county, state, source | e.g. "Lee","FL","PROBATE" / "OFFICIAL_RECORDS" / "TAX_DELINQUENT" / "TAX_DEED" / "SKIP_TRACE" |
| record_number | case #, instrument/doc #, parcel/account # (dedupe key part) |
| record_type | case type or doc type (Probate, Summary Administration, Lis Pendens, Deed...) |
| filed_date | mm/dd/yyyy |
| subject_name | decedent / owner / grantor |
| date_of_death | |
| petitioner_name, petitioner_address | PR / petitioner / grantee / contact |
| attorney, attorney_phone | |
| heirs | "; " separated "NAME (relationship) - address" |
| property | parcel id / legal / situs, "; " separated |
| phones, emails | "; " separated, found in filings or skip trace |
| amount | tax due, judgment, opening bid, etc. |
| flags | "; " separated, e.g. LONG_PAYER_STOPPED, LAND, OUT_OF_STATE_HEIR |
| status | portal status (FILED, OPEN...) - the user edits workflow status in the sheet |
| folder_path | subject folder (master shows it as a hyperlink) |
| docs | number of documents saved in the folder |
| url | portal link if one exists |
| engine | engine id |
| extra | JSON string for anything else |

Dedupe key = `county|source|normalised record_number` (uppercase, no spaces/dashes).
On upsert, non-empty new values fill empty cells; user-edited columns
(`call_status`, `notes`, `assigned_to`) are never overwritten.

## 6. Exit codes (rendered by the launcher)
`0` complete - `1` crashed/never started - `8` bad input - `2` sign-in refused / bot wall (cooldown, retry later)
- `3` search page not usable - `4` partial, re-run (Resume) to finish - `5` geo-blocked: set a
US proxy in config.json - `6` creds missing/incomplete (launcher tells user which file to fill).

## 7. Hard rules
- Read-only on every portal: only login + search + view/download. No other form submits.
- Never print, log, copy or upload credentials. Load them only via `job.creds()`.
- Never touch the user's own Chrome profile; use `job.profile_dir` only, and kill only
  browser processes you started.
- Proxy: honour `job.proxy` (e.g. `http://user:pass@host:port`); never hardcode.
- Space requests out; back off on 403/429/Akamai pages. Resume instead of restarting.
- Documents: `<record_number>__NN_<DOC_TYPE_IN_CAPS>.pdf` inside the subject folder.
- Each subject folder gets `lead.json` (the row), `LEAD_SUMMARY.md` and `CONTACTS.csv`
  (name,role,phone,email,address,source_doc). `job.emit_lead(row)` writes all three via
  core.summary (it also runs PDF text extraction to fill empty fields), so python engines
  get this for free; non-python engines write them or let the launcher's
  "Build Lead Summary" step do it after the run.

## 8. FETCH LAYER - Scrapling is the default for every engine (user requirement)
Use `core.fetch.Fetch` for every HTTP page, search and document unless the portal
needs a logged-in real browser. Do not write your own requests/urllib code.
```python
fx = job.fetcher()                      # Fetch(job): proxy, profile, log wired in
page = fx.get(url)                      # tier 1 Scrapling Fetcher (curl_cffi Chrome TLS)
                                        # -> tier 2 Scrapling StealthyFetcher/StealthySession
                                        # -> tier 3 Camoufox, escalated automatically on blocks
page = fx.post(url, data={...})         # form search POSTs (read-only searches only)
rows = fx.pick(page, "results_rows", ["table#grid tbody tr", "table.results tr", "//table//tr[td]"])
fx.download(doc_url, job.doc_path(folder, num, n, doctype))   # refuses HTML saved as .pdf
```
- `pick()` = fallback selector chain + Scrapling adaptive matching (elements are
  auto-saved per engine in %LOCALAPPDATA%\READYLAND\adaptive\<engine>.db and relocated after a
  redesign). When nothing matches it raises `SiteChanged("<what>")` -> the user sees
  "the county changed its page layout" instead of a traceback.
- Logged-in / Akamai portals (e.g. Lee Matrix): drive a real Chrome with
  `core.fetch.zendriver_session(job.profile(), show, job.proxy)` (tier 4) and still parse
  every page through `fx.parse(html)` / `fx.pick(html, ...)` so selectors stay adaptive.
- Every network call has a timeout; blocks (403/429/503, Akamai, Cloudflare, captcha
  text) back off and escalate; geo refusals raise `GeoBlocked` (exit 5).
- The .bat preflight installs `scrapling[fetchers]` and runs `scrapling install` on first run.

## 9. NEVER BREAK (user requirement)
- Wrap `main` with `sys.exit(Job.from_argv().run(main))` - it turns any exception into a
  plain-English reason + next step + exit code, and writes `crash.txt` in the run folder.
- Per-record try/except: one bad record -> `job.record_error(record, stage, exc)` (errors.csv
  in the run folder) and continue. Never let one record end the run.
- Checkpoint after EVERY record: `job.checkpoint.set(key, complete=True, folder=...)`,
  skip `job.checkpoint.done(key)` on start. Resume = same job.json, nothing re-downloaded.
- Retries with backoff on network errors/timeouts: `core.safety.retry(...)` decorator,
  or Fetch (built in). Hung pages: `await core.safety.watchdog(coro, seconds, "what")` /
  `run_with_timeout(fn, seconds)`.
- Downloads are written to `<file>.part` then renamed (no half files with real names).
- MASTER_LEADS.xlsx: written only through core.master (cross-process lock, temp file +
  atomic replace, backup copy in LEADS\_backups\ before every save, daily snapshot; if Excel
  has it open, rows go to LEADS\_pending_master.jsonl and are merged on the next save).
- The launcher validates every input before an engine starts; engines must still
  re-check and exit 8 with a plain message on bad input.
- The console window never closes on an error; the verdict screen shows the reason and the
  next step.
- Exit code 8 = bad input (added to the list in section 6).

## 10. TESTING - required before any engine is called done (user requirement)
Run on the user's PC through `READYLAND COMMAND CENTER.bat` (the real menu), not only
python calls. Write `engines\<id>\TEST_REPORT.md` with: date, each test, command/menu path,
PASS/FAIL, counts (rows, folders, PDFs), fixes made, and anything still failing.
Re-run the full suite after every fix until it is clean.

| # | Test | Pass when |
|---|---|---|
| T1 | each search mode: name (+variations), case/doc #, type + date range | rows + PDFs land |
| T2 | zero results | "0 matching" message, exit 0, no empty folders |
| T3 | exactly one result | one folder, docs named `<num>__NN_<TYPE>.pdf` |
| T4 | big date range (portal cap / pagination / split) | count matches the portal |
| T5 | bad date, from > to, empty input | menu re-asks or explains; engine never starts on bad input |
| T6 | site block / cooldown / captcha | backs off, exit 2 with plain advice, Resume works |
| T7 | login expired mid-run | re-login automatically, continues |
| T8 | network drop mid-run | retries; if it cannot, exit 4, Resume finishes |
| T9 | Ctrl+C mid-run then RESUME | no duplicates, continues where it stopped |
| T10 | re-run the same search | no duplicate master rows, no duplicate files |
| T11 | names with suffix (JR), apostrophe (O'BRIEN), hyphen (SMITH-JONES) | variants valid for the portal |
| T12 | second COMMAND CENTER window at the same time | "already running" message |
| T13 | first run with a package missing | .bat installs it or explains in one line |
| T14 | documents open (valid PDF/TIFF) and sit in the right subject folder | spot-check 3 |
| T15 | MASTER_LEADS.xlsx row values + OPEN FOLDER hyperlinks correct; Excel open during run -> pending + merge | |
| T16 | one malformed record (missing field / broken doc) | logged to errors.csv, run continues |

## 11. KEEP IT SIMPLE (user direction, t98u)
An engine does three things only: (1) pull the documents + the record data from the
portal, (2) file them into the named per-lead folder (section 1), (3) add/update the index
row in MASTER_LEADS.xlsx (via `job.emit_lead`). No analysis, scoring, dashboards, Miro or
other extras inside engines - a separate tool builds Miro case boards from the folders.
`LEAD_SUMMARY.md` / `CONTACTS.csv` are produced by core (plain facts read from the
filings) so engines do not write their own. Keep manifest modes to the three standard ones
(name + variations, record/case number, type + date range) unless the portal needs another.
The menu stays short: modules 1-5, Resume, Recent, Master, Leads folder, Logs, Setup, Quit.
Robustness (section 9), Scrapling (section 8) and testing (section 10) still apply.

## 12. ALREADY-PULLED MEMORY + NEW SINCE LAST RUN (t99u)
- Before downloading a record call `job.already_pulled(record_number)`; if it returns a
  folder, skip it (log "pulled in an earlier run"). After a record is complete call
  `job.mark_pulled(record_number, folder, complete=True)`. The memory lives in
  `READYLAND\runs\_seen\<engine>.json` keyed on county + record #, across all runs.
- "NEW SINCE LAST RUN" (menu key N) runs your `range` mode from the end date of your last
  successful (exit 0) range run to today, reusing that run's other inputs. Engines need no
  code for it - just keep a mode with id `range` and inputs `date_from` / `date_to`.
- Menu key T launches READYLAND\tools\land_matcher\ (separate tool, not an engine).
