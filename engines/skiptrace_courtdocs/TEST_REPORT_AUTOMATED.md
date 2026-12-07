# skiptrace_courtdocs - TEST REPORT
Run: 2026-12-06 20:22 on DESKTOP-MT5CJ22
Result: **22/22 passed**

| # | Test | Result | Detail |
|---|---|---|---|
| 1 | first run completes (exit 0) | PASS | exit 0, 59.9s |
| 1a | every lead folder produced results | PASS | {"leads": 8, "lead_folders": 8, "errors": 0} |
| 2 | scanned image-only PDF is OCR'd and the family cell phone is found | PASS | ## Phones / emails found (party first, then voter file, then unconfirmed) |
| 2a | personal email found on scanned PDF | PASS |  |
| 3 | corrupt / empty / password PDFs are skipped, good PDF in same lead still read | PASS |  |
| 3a | 555 test numbers are ignored | PASS |  |
| 4 | no-phone lead: attorney phone kept separate, no fake family phone | PASS |  |
| 5 | master sheet written, one row per lead | PASS | 8 rows |
| 6 | re-run uses saved results (fast) and exits 0 | PASS | 3.8s |
| 6a | re-run adds no duplicate master rows | PASS | 8 -> 8 |
| 6b | re-run adds no duplicate CONTACTS.csv rows | PASS | 4 rows |
| 7 | Ctrl+C mid-run: stops cleanly with exit 4 (partial) | PASS | exit 4 |
| 7a | resume after Ctrl+C finishes the rest (exit 0), finished leads reused | PASS | cached=3 |
| 8 | hard kill leaves no half-written state files | PASS | 0 bad |
| 8a | run after hard kill completes (exit 0) | PASS | exit 0 |
| 9 | master open in Excel (locked): run still exits 0 and queues rows | PASS | exit 0 |
| 9a | next run writes the queued rows and clears the queue | PASS |  |
| 10 | network down (dead proxy): online lookups fail soft, run exits 0 | PASS | exit 0, 216.5s, skipped-notes=6 |
| 11 | people-search bot walls are detected and skipped, run exits 0 | PASS | exit 0, 477.2s, block notes=2 |
| 12 | missing folder -> clear message, exit 3 | PASS |  |
| 13 | folder with no PDFs -> exit 0, nothing written | PASS | exit 0 |
| 14 | launcher --job mode: result.json code 0 + leads.jsonl rows | PASS | code=0 rows=8 8 leads scanned: 6 with a family phone (court docs or voter file), 7 with any non-attorney phone, 3 with heir addresses, |
