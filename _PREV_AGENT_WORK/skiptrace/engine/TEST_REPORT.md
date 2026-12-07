# skiptrace_courtdocs - TEST REPORT (2026-12-06, Africa/Lagos)

## A. Automated robustness suite on the user's PC (DESKTOP-MT5CJ22) - 22/22 PASS (20:22)
`python run_tests.py --lead "...\LYNNE_K_PELLERIN"` (fixtures in %TEMP%\st_tests, separate test master)
| # | Test | Result |
|---|---|---|
| 1/1a | first run completes, every lead folder produces results | PASS |
| 2/2a | scanned image-only PDF OCR'd (Windows OCR): family cell + gmail found | PASS |
| 3/3a | corrupt, zero-byte, password PDFs skipped; good PDF in same lead read; 555 numbers ignored | PASS |
| 4 | attorney-only lead: attorney phone separate, fax dropped, no fake family phone | PASS |
| 5 | master: one row per lead | PASS |
| 6/6a/6b | re-run reuses saved results (3.8 s), no duplicate master or CONTACTS rows | PASS |
| 7/7a | Ctrl+C mid-run -> exit 4; re-run resumes and finishes | PASS |
| 8/8a | hard kill -> no corrupt state; re-run completes | PASS |
| 9/9a | master locked as if open in Excel -> rows queued, written next run | PASS |
| 10 | network down (dead proxy) for Scrapling lookups -> soft fail, exit 0 | PASS |
| 11 | people-search Cloudflare blocks detected, site skipped for the run, exit 0 | PASS |
| 12/13 | missing folder -> exit 3; empty folder -> exit 0 | PASS |
| 14 | launcher `--job` mode via core.Job -> result.json code 0 + leads.jsonl | PASS |

Bugs found and fixed during testing: "Telephone: X / next line Fax: Y" made X look like a fax; phones beside a fax
label were mis-tagged as family; padded blank lines in e-filed PDFs hid attorney context; "Name, Son" inline relationship.

## B. Real data - Lee probate folders (125 lead folders, ~2,560 PDFs), text layer only, no OCR (20:31)
0 errors, 260 s. Leads with: party phone in filings 2 | any non-attorney phone 19 | personal email 39 |
heirs named 108 | heir mailing address 99 | attorney phone 94.
(Used only to build and test the extraction method - not a call list.)

## C. Not yet run
- Full OCR pass on the same folders (OCR cache ~48% warm at 20:20).
- Voter-file matching on the PC (voter data not fully on the PC; matcher tested on the box only).
- Double-click .bat by a human (the .bat menu calls the same engine commands tested above).
