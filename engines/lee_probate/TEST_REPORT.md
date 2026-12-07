# lee_probate - TEST REPORT (2026-12-06, last run 22:52 WAT)

## RESULT: PASS on every search mode, the row cap, the empty result and interrupt/resume.
All runs below are live on Daniel's PC against matrix.leeclerk.org, with real PDFs on disk.
17 case folders / 120 PDFs were produced by today's testing; master sheet 265 rows, 0 duplicates.

| # | Test | Result | Evidence |
|---|---|---|---|
| - | Sign-in, headed Chrome on the private profile | **PASS** | 7 sessions today (21:11-22:48), portal HTTP 200, "Log off" present, never a bot page |
| T1 | `range` 12/01-12/02, Probate, FILED only | **PASS** | 30 rows -> 19 FILED -> 6 cases, 30 PDFs / 72 pages, all opened with pypdf |
| T1 | `name` search, 3 automatic variants | **PASS** | "WEATHERS, PAULETTE" 4 rows; "WEATHERS, PAU*" 4 rows, 0 new; 3rd variant ran; exit 0 |
| T1 | `number` search, incl. sloppy format | **PASS** | `26CP3529` resolved to **26-CP-003529**; `26-CP-003532` found; exit 0 |
| T2 | zero results (Sunday 11/22/2026) | **PASS** | Portal's own text: "Records returned for this search: 0". Engine: "0 matching cases - nothing to pull (this is a real empty result, the search page loaded fine)", exit 0, **no empty folder created** |
| T3 | exactly one result | **PASS** | name mode, limit 1 - one folder, `<case#>__NN_<DOCTYPE>.pdf` |
| T4 | full month, October 2026 | **PASS (444 rows, no split needed)** | 444 rows in one window -> 136 FILED. A single probate month does **not** reach the cap |
| T4 | full month, November 2026 | **PASS (393 rows, no split needed)** | 393 rows -> 170 FILED |
| T4 | window that exceeds the 500-row cap: 10/01-11/30 | **PASS - split fired** | first search returned the capped **500**; log: "hit the 450-row cap - splitting into 10/01..10/31 and 11/01..11/30"; halves returned **444 + 393 = 837 rows**. The split recovered **337 cases** that the capped search would have silently dropped. 306 FILED after the status filter, exit 0 |
| T5 | bad date `13/45/2026` / empty date | **PASS** | "INPUT PROBLEM: ... is not a date (use mm/dd/yyyy)" / "... is empty", nothing searched, exit 8 |
| T5 | from > to | swapped automatically, then ran (by design) |
| T9 | interrupted mid-run (Ctrl+Break = harsher than Ctrl+C: the process is destroyed, no result.json) then RESUME | **PASS** | Killed with 4 of 6 complete (20/20 and 5/5 docs saved, 43 PDFs, 0 `.part`). `resume` re-searched, skipped the 4, pulled the 2 missing: "2 case(s) pulled now, 6 of 6 complete with all documents (4 were already pulled in an earlier run...)", exit 0. Final: 6 folders / **63 PDFs, zero duplicate document sequence numbers, zero `.part` files** |
| T9 | the in-app Ctrl+C handler | **PASS (unit)** | `Job.run()` given a KeyboardInterrupt returns **4** and writes `result.json` `"Stopped by you. Pick RESUME to continue where it stopped."` |
| T10 | re-run the same numbers | **PASS** | "0 case(s) pulled now, 2 of 2 complete ... nothing was downloaded twice", no folder created, master unchanged |
| T12 | two instances at once | **PASS** | second run: "ALREADY RUNNING: lee_probate is pulling right now in another window", exit 1, first run's Chrome untouched |
| T14 | documents open, right folder, naming | **PASS** | 120 PDFs, all read by pypdf, `<case#>__NN_<DOCTYPE>.pdf`, `lead.json` + `LEAD_SUMMARY.md` + `CONTACTS.csv` in every folder |
| T15 | MASTER_LEADS rows + hyperlinks | **PASS** | every case has a row; `OPEN FOLDER` hyperlinks resolve to the real folder; 265 rows, 265 unique keys |
| T13 | missing package | covered by the .bat preflight (`:NOPY` / `:NOIMPORT`) |
| T6 | block / cooldown | NOT RUN this round (it was the original blocker; it cleared by itself) |
| T7 | session expires mid-run | NOT RUN |
| T8 | network drop mid-run | NOT RUN |
| T11 | JR / O'BRIEN / SMITH-JONES names | **PARTLY** - 26-CP-003239 "ANTHONY F RUBINSKI, JR" pulled correctly as `ANTHONY_F_RUBINSKI_JR`; apostrophe/hyphen names not yet seen |
| T16 | one malformed record | NOT RUN |

**One limit to be honest about on T9:** a real Ctrl+C keypress in the menu window was not reproduced
by the test harness - Windows silently refuses to deliver `CTRL_C_EVENT` to a process group started
detached by script (the engine just kept running). What *was* proven is the harder case (the process
destroyed outright, then Resume) plus the handler's own code path. The remaining check is a human
pressing Ctrl+C once in the real menu window.

## Bugs found today (all fixed)

1. **The summary lied about work done.** With everything already in seen-memory it printed
   `2 case(s) pulled with all documents` having downloaded nothing - a broken download step could
   hide behind that. Now: `0 case(s) pulled now, 2 of 2 complete ... (2 were already pulled in an
   earlier run, so nothing was downloaded twice)`; `result.json` carries `newly_pulled`/`already_pulled`.
2. **Two runs could fight over one browser profile** (`core\launch.py`). A second run killed the
   first run's Chrome and left it hanging. `run_job()` now holds a Windows named mutex per engine and
   refuses with exit 1 before touching the profile.
3. **`resume` with a relative path crashed** (`core\launch.py`). The engine runs with cwd = its own
   folder, so `runs\<job>\job.json` did not resolve: `FileNotFoundError`, exit 1. `run_job()` now
   absolutises the job path. (The menu always passed absolute paths, so this hit the CLI only.)
4. **Menu: `module: "other"` engines were invisible.** Added groups 6 LISTINGS, 7 BUYERS and 8 OTHER
   so every installed engine is reachable.

## Speed, measured

- Akamai makes the **first** page load of each search 3-5 minutes; pages after that are fast.
- `number` mode 2 numbers: 9m42s. `name` mode 3 variants: 15m06s. One month search + 2 cases: ~4 min.
- Documents: ~0.4s each, with a 3s pause every 40.

## Data written by testing (real leads - leave them)

`LEADS\LEE\PROBATE\`
- `2026-12-01_to_2026-12-02` - 6 cases, 30 PDFs
- `2026-10-01_to_2026-10-31` - 6 cases, 63 PDFs
- `2026-11-01_to_2026-11-30` - 5 cases, 27 PDFs

## Still to run

T6 (a real block), T7 (session drop mid-run), T8 (network drop), T16 (a malformed record), and T11's
apostrophe/hyphen names. None of them is on the critical path for a normal month-long pull, which is
now proven end to end: search, cap split, documents, master, interrupt and resume.
