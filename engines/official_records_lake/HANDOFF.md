# official_records_lake - HANDOFF (2026-12-07)

## STATUS: WORKING - deeds and lis pendens pull with real PDFs

Platform: **Acclaim** (same product as Brevard), so this engine is a thin shim over
`engines\_orlib\` - no new logic lives here. Menu: `[2] OFFICIAL RECORDS` -> Lake.
Standalone: `PULL LAKE OFFICIAL RECORDS.bat`.

```
python -m core.launch run --engine official_records_lake --mode range --inputs <file> --limit 2
{"types": ["Lis Pendens (pre-foreclosure)"], "date_from": "11/28/2026", "date_to": "12/07/2026"}
```

## What was added

1. One line in `engines\_orlib\counties.json`:
   `"lake": {"county":"Lake","state":"FL","platform":"acclaim","transport":"http","base":"https://officialrecords.lakecountyclerk.org"}`
2. `engines\_orlib\acclaim.py` - two fixes Lake exposed:
   - **disclaimer return path was hardcoded to `/AcclaimWeb/...`.** Lake's Acclaim is mounted at the
     host root, so the path is now built from the county's own base.
   - **Lake's grid sends `DocType` as a CODE (`"LP"`, `"D"`), not `DocTypeDescription`.** Every row
     came back with an empty doc type, which made the runner fall back to the first chosen group and
     label a **deed as a lis pendens** (a false PRE_FORECLOSURE flag). The adapter now resolves the
     code against the portal's own `Sci/courttypes`-style doc list and keeps the readable description.
   - `ParcelNumber` is now carried into the lead's `property` field.
3. `engines\_orlib\run.py`:
   - the "unknown doc type -> assume the first group" fallback now only applies when **one** group was
     selected; with several, the row is left unplaced rather than mislabelled.
   - new permanent-skip path for `DOC_NOT_RELEASED` (below).

## The one portal limitation worth knowing

Some images answer `The image requested has not been released.` (HTTP 200, 42 bytes of HTML). That is
permanent for that document, so retrying is pointless. The engine now flags the lead
`DOC_NOT_RELEASED`, writes the folder and summary without the PDF, and finishes **exit 0** instead of
exit 4 - otherwise RESUME would loop on it forever.

## Output

`LEADS\LAKE\OFFICIAL_RECORDS\<run_label>\<SUBJECT>__<instrument>\`
- `<instrument>__01_<DOC_TYPE>.pdf` (whole document, one PDF per instrument)
- `LEAD_SUMMARY.md`, `CONTACTS.csv`, `lead.json`
plus a row in `LEADS\MASTER_LEADS.xlsx`, with `flags` such as `PRE_FORECLOSURE`.

## Tested (2026-12-07, live)

| Search | Result |
|---|---|
| Lis Pendens, 11/28-12/07/2026 | 22 documents; PDFs saved; lead flagged `PRE_FORECLOSURE` |
| Deeds, 11/28-12/07/2026 | 504 documents; `record_type` = `DEED`, no pre-foreclosure flag |
| both types together | 526 documents; doc types resolved per row (no mislabelling) |
| unreleased image | flagged `DOC_NOT_RELEASED`, run continues, exit 0 |

## Not done (deliberately - one slice, then stop)

- A full month run, and the other doc groups (liens, judgments, Medicaid/AHCA, probate).
- Instrument-number and name modes are wired through the shared library but untested on Lake.
- No login file exists for this portal (`creds\official_records_lake.json`); the search is public.
- The tax-delinquent and tax-deed engines (queue 3 and 4) are separate jobs.
