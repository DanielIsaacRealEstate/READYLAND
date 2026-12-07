# HANDOFF - skiptrace_courtdocs (court-filing skip trace engine)
Checkpoint: 2026-12-06 20:35 (Africa/Lagos). Markets in scope: **Lee and Lake only**.

## Where the code is
- PC (live): `C:\Users\Owner\Desktop\READYLAND\engines\skiptrace_courtdocs\`
- Box copy:  `/workspace/skiptrace/engine/` (same files; `warm_cache.py` is a dev helper)
- Files: `engine.py` (entry, launcher + standalone), `extract.py` (phone/email/heir/address rules),
  `textlayer.py` (PDF text + Windows OCR fallback RapidOCR, cached in `%LOCALAPPDATA%\READYLAND\ocr_cache`),
  `voter_index.py` + `voter_match.py` (FL voter file -> sqlite, heir matcher), `weblookup.py` (Scrapling layer:
  Fetcher -> StealthyFetcher/Camoufox with Cloudflare solve; uses `core.fetch` automatically if someone adds it),
  `manifest.json` (launcher modes: folder / online / load_voters), `SKIP TRACE COURT DOCS.bat` (standalone menu),
  `run_tests.py` (robustness suite -> `TEST_REPORT_AUTOMATED.md`).
- Core is NOT edited. Uses `core.job.Job` (emit_lead with enrich=False so our CONTACTS.csv isn't overwritten) and
  `core.master.upsert_many`; falls back to its own writer if core is missing.

## Run commands (PowerShell on the PC; use `;` not `&&`)
```
cd C:\Users\Owner\Desktop\READYLAND\engines\skiptrace_courtdocs
python engine.py --root "C:\Users\Owner\Desktop\LEE PROBATE\leads"            # full run: OCR + master update
python engine.py --root "<folder>" --no-ocr --no-master                        # fast text-only check
python engine.py --root "<folder>" --online --people --proxy http://user:pass@host:port   # + Scrapling lookups
python engine.py --load-voters "<Voter_Registration_YYYYMMDD.zip | folder | *.tsv.gz>"    # build data\fl_voters.sqlite
python run_tests.py --lead "C:\Users\Owner\Desktop\LEE PROBATE\leads\2026-03-01_to_2026-03-31\LYNNE_K_PELLERIN"
```
Or double-click `SKIP TRACE COURT DOCS.bat` (menu 1-7). Launcher: engine appears as module `skip_trace`.
Exit codes: 0 ok, 3 folder missing, 4 partial/Ctrl+C (run again = resume), 1 crash.

## Per lead it writes
`SKIPTRACE.md` (phones/emails found, estate attorney, heirs + addresses, file + page for each),
`SKIPTRACE_CONTACTS.csv` (every hit with class PARTY / VOTER_FILE / PEOPLE_SEARCH / POSSIBLE / ATTORNEY / OTHER_PRO / FAX,
source file+page, text snippet), merges `skiptrace:*` rows into contract `CONTACTS.csv`, `_skiptrace_raw.json` (resume cache).
Root: `SKIPTRACE_RESULTS.csv`, `SKIPTRACE_SUMMARY.json`. Master row: phones, emails, heirs, petitioner, attorney_phone, flags.

## What works (TESTED)
- PC automated suite: **22/22 PASS** (see `TEST_REPORT.md`): scanned image-only PDF OCR'd and phone+email found;
  corrupt/empty/password PDFs skipped while good PDFs in same lead still read; 555 numbers ignored; attorney/fax kept
  out of family phones; master one row per lead; re-run cached + no duplicate master or CONTACTS rows; Ctrl+C -> exit 4
  then resume; hard kill -> no corrupt state, rerun ok; master locked (Excel) -> rows queued then flushed next run;
  dead proxy (network down) -> soft fail; people-search bot walls detected + circuit-breaker; missing/empty folder;
  launcher `--job` mode (result.json code 0, leads.jsonl rows).
- Real run on Lee probate folders (125 lead folders, ~2,560 PDFs), TEXT LAYER ONLY (no OCR yet): 0 errors, 260 s.
  - 2/125 leads with a family (party) phone printed in filings; 19/125 with any non-attorney phone (incl. unconfirmed);
  - 39/125 with a personal email (gmail/yahoo/aol...); 108 with heirs named; **99 with heir mailing addresses**;
  - 94 with the estate attorney's phone.
- Box test of the same suite: 18/20 (the 2 OCR tests can't run on Linux - expected).

## UNTESTED / IN PROGRESS
- Full OCR run on the Lee folders: OCR cache warm-up (`warm_cache.py`, PID 11300 on PC) was at 1,225/2,560 PDFs
  (~2,360 OCR pages) at 20:20; ~1 page/s. When it finishes, run the full command above to get the OCR hit rate
  (the cached pages make the engine run fast). Expect more party phones from scanned waivers/creditor claims/affidavits.
- Voter-file matching on real leads: matcher works on box against the full 2022 FL file (6.6M voters with phone/email),
  but the PC copy is incomplete. PC link is ~60 KB/s; the 761 MB archive.org download was stopped.
  Partial SW-FL slim file parts are in `data\` (swfl.part00, swfl.part01, rest.p00-rest.p06 of rest.p00-p13) - NOT usable yet.
  Box has the whole thing: `/workspace/skiptrace/voterfile/fl_voters_2022_SWFL_slim.tsv.gz` (Lee/Collier/Charlotte/
  Sarasota/... 718k voters) and full-state `fl_voters_2022_slim.tsv.gz`. For Lee+Lake only, cut a LEE+LAK slim file
  (smaller) and copy in <=1.5 MB chunks, then on PC: `copy /b swfl.part00+swfl.part01+rest.p00+...+rest.p13 swfl.tsv.gz`
  and `python engine.py --load-voters swfl.tsv.gz`. Simpler: request the free official disk (see SKIPTRACE.md).
- `--online` obituary (legacy.com) parse: fetch works through StealthyFetcher but legacy redirects name searches to
  other people; survivors are only kept when first+last name both appear. Low yield, slow (~1-4 min/page). Sunbiz officer
  search passes Cloudflare via StealthyFetcher (~60 s) - parse regex not verified against live HTML.
- People-search (FastPeopleSearch/TruePeopleSearch) only works with a US residential/ISP proxy; from the PC's VPN and
  the box they return Cloudflare "you have been blocked" - engine detects and skips.

## Not built
- Lake County court-doc testing (no Lake lead folders on the PC yet; engine is county-agnostic, pass `--county Lake`).
- Tracerfy CSV export of heirs without phones (next best step: name + heir address -> $0.02/hit).

## Known blocks
- PC bandwidth to box is slow; copies >1.5 MB often fail. Big files must come from the internet directly or in small chunks.
- People-search sites block data-center VPNs (Windscribe/Urban) - needs a US ISP/residential IP.

## Next steps (in order)
1. Let OCR warm-up finish, run full engine on `LEE PROBATE\leads`, record the OCR hit rate in TEST_REPORT.md.
2. Add a "Export heirs without phone for Tracerfy" CSV (name, address, city, state, zip) to engine.py.
3. Load a Lee+Lake voter file and re-run to get VOTER_FILE phones.
4. Double-click .bat smoke test by the user (option 1, then 7).
