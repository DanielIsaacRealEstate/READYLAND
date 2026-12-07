# lake_probate - HANDOFF (2026-12-07)

## STATUS: WORKING - it pulls real Lake probate cases and real PDFs

Built and tested against live traffic on 2026-12-07 over Daniel's US VPN.
Results and every test: `TEST_REPORT.md` in this folder.

```
python -m core.launch run --engine lake_probate --mode range --inputs <file> --limit 2
{"types": ["Probate/Guardianship"], "date_from": "12/01/2026", "date_to": "12/02/2026", "status": "All statuses"}
```

Modes: `range`, `name`, `number` - same contract and output as `lee_probate`.
Menu: `[1] PROBATE / COURT CASES` -> `[1] Lake FL`.

## VPN - this engine needs a US route. Read this first.

Daniel's PC reaches Lake's records hosts only through a US VPN (exit in Santa Clara, CA as of
2026-12-07). Without it, every packet to the county's servers is dropped and nothing works.

The engine checks the portal before doing anything and exits **4** with:

    Lake unreachable - turn on your US VPN.

Nothing is attempted after that message, so a run without the VPN cannot damage anything.
Tested on 2026-12-07: with the VPN the four county hosts answer HTTP 200 on 443; without it,
TCP times out. If Lee starts refusing runs on the VPN address (Akamai), note it and pace harder -
Lee runs fine without the VPN, Lake does not.

## What the portal is (confirmed live, 2026-12-07)

- `https://courtrecords.lakecountyclerk.org/showcaseweb/` - ShowCaseWeb v4.2.21 (equivant),
  AngularJS over a JSON API on IIS 10.
- Official records live at `https://officialrecords.lakecountyclerk.org/` (separate app, HTTP 200).
- The clerk's own user guide: `https://www.lakecountyclerkfl.gov/wp-content/uploads/CourtRecordsSearchUserGuide.pdf`.

The API, discovered from the portal's own bundle and then proven live:

| Purpose | Call |
|---|---|
| sign in | `POST sci/account/authenticate {username,password}` -> `access_token`, `expires_in` |
| court types | `GET sci/courttypes/list` (23 = Probate/Guardianship, 24 = Guardianship) |
| search | `GET sci/case/search?courtTypeID=&FromFileDate=&ToFileDate=&LastName=&FirstName=&CaseNumber=&MatchType=&OneRowPerCase=true` |
| parties / attorneys | `GET sci/case/{sid}/parties`, `GET sci/case/{sid}/party/{pid}/partyattorneys` |
| dockets | `GET sci/case/{sid}/dockets` |
| document | `POST sci/docket/{sid}/docketsKey?searchable=true [ids]` -> key; `POST sci/docket/document {"Key":key}` -> PDF |

Notes that cost time to learn, so they are written down:

- **The search silently caps at 201 rows.** A year, a month and a day all return exactly 201. The
  engine splits the date window until each half is short; on 01/01-02/28/2026 that took 201 to 397.
- **`searchable=false` is the "view on request" path**, not a permission flag. Always use `true` and
  filter with `hasImages`/`vor`/`notViewable`.
- `vor: true` dockets are filings Daniel must formally request. **Flag them (`VIEW_ON_REQUEST`),
  never request them** - requesting is not read-only and is not something this engine does.
- Case numbers look like `35-2026-CP-002746-AXXX-01` (35 = Lake). `number` mode accepts the short
  forms and normalises them.
- A search row's `name` is one party, so the same case can come back twice; rows are de-duped by
  case number.
- Name search is order-sensitive: `LastName` + `FirstName` matters. The engine tries the launcher's
  variants and unions the hits, which covers both orders.
- Documents are PDFs, sometimes 13 MB; they need the long timeout (already set to 300 s).

## Output

`LEADS\LAKE\PROBATE\<run_label>\<SUBJECT>__<case#>\
  <case#>__NN_<DOCTYPES>.pdf   one per viewable docket
  _case.json                  raw parties, attorneys, dockets (audit trail)
  _case_page.html             the parties table core.summary reads
  lead.json  LEAD_SUMMARY.md  CONTACTS.csv`

Plus a row in `LEADS\MASTER_LEADS.xlsx`. Test data so far: 9 folders, 5 PDFs, 18 MB, 3 master rows.

## Next for this engine

1. A full month run (Nov 2026 = 167 cases) once Daniel wants the volume; roughly 4-6 min per case
   when documents are viewable, so run it overnight-ish rather than in a menu session.
2. Lake **Guardianship** (court type 24) is wired into the manifest but has not had its own run.
3. `officialrecords.lakecountyclerk.org` (queue item 2) is reachable on the same VPN and can reuse
   `engines\_orlib\`.
