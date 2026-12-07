# LAND MATCHER - HANDOFF  (2026-12-06)

**Where:** PC `C:\Users\Owner\Desktop\READYLAND\tools\land_matcher\` (live copy, tested).
Box copy of the code: `/workspace/land-matcher/land_matcher/` (dev corpus: `/workspace/land-matcher/corpus/`, text only).
**What it does:** takes probate/court lead folders (from the pullers or `Desktop\LEE PROBATE\leads`), finds the land
the decedent/estate owns in **Lee and Lake only**, keeps vacant parcels with just value >= $100K (configurable),
flags close-readiness from the filings, and writes `READYLAND\LEADS\LAND_MATCHES.xlsx` + `PARCELS.md` in each matched lead folder.

## Run
- Double-click `LAND MATCHER.bat` -> pick a run number (or A = all) -> Enter (keeps $100,000) -> done.
- CLI: `python land_matcher.py --run "<run folder>|ALL" [--min 150000] [--yes] [--fresh] [--refresh-roll] [--no-live] [--limit N]`
- Exit codes: 0 ok, 3 no tax roll, 4 some leads errored (re-run), 8 bad input, 9 already running, 1 crash (logs\crash.txt).

## Files
- `land_matcher.py` menu + orchestration, per-lead cache (state\results.json), outputs.
- `lm_roll.py` Florida DOR NAL roll: lists the DOR portal (Scrapling via core.fetch), resumable download,
  SQLite index (data\roll_<County>.sqlite, token index on owner names). Re-checks every 45 days.
- `lm_live.py` Lee County live parcel layer (ArcGIS, LeePA data): current owner, co-owners (O_OTHERS), value, LeePA link.
- `lm_names.py` name variants (middle initial, suffix JR/SR conflict rejection, nicknames, double surnames,
  LAST FIRST / FIRST LAST, co-owner segments, ESTATE/HEIRS/TRUST/LIFE ESTATE markers).
- `lm_docs.py` lead folder reader: lead.json, PDF text (core.extract with OCR, else pypdf/pdfminer; cached in `_text`),
  decedent/party addresses, aliases, parcel IDs written in filings, close-ready flags.
- `lm_match.py` scoring: name 50 + middle 25 + address link 20-30 + parcel id in filings 40 + estate marker 10,
  minus same-name-owner penalty; live "owner changed" caps at LOW. HIGH>=85, MEDIUM 65-84, LOW 50-64.
- `lm_out.py` xlsx (LAND MATCHES / POSSIBLE / ALL PARCELS / CASES / ABOUT; Status+Notes preserved) and PARCELS.md.
- `config.json` (auto-created): min_value, package_total, counties, roll_max_age_days, live_lee, ocr, output_xlsx.

## Result on the 108 Lee March cases (PC run, 2026-12-06 ~21:15)
- 95 of 108 close-ready by the filings (letters issued / summary order, not discharged).
- 18 cases matched at least one parcel (HIGH/MEDIUM); **2 matched vacant land $100K+, both close-ready**:
  1. 26-CP-000694 August Rudolf Bauer - Lee 344725B2002590020, ~8.0 ac vacant residential, Bonita Springs
     ("ACCESS UNDETERMINED"), just value $819,451, owner "UNKNOWN HEIRS OF + BAUER AUGUST RUDOLF". HIGH.
  2. 26-CP-000846 Michael George Doherty - Lee 114425050000C0640, 5871 Pathwood Ct Fort Myers, 0.11 ac
     vacant residential, $116,025. MEDIUM (another owner shares the name).
- 1 LOW row: Barbara A Parsons, parcel 33432700000010060 named in the filings but the live record shows it sold.

## Known gaps / next steps
1. Tax delinquency / tax deed status is NOT fetched (county-taxes.net and realtdm are behind Cloudflare/403).
   Rows carry links. Next: a Scrapling StealthyFetcher (Cloudflare solve ON) probe for lee/lake.county-taxes.net.
2. Lake has no live lookup (Lake GIS is behind a Cloudflare challenge); Lake = 2026 certified roll only
   (owner names truncated ~30 chars, co-owners can be missed). Lake PA link uses `property-details.aspx?AltKey=`
   (not verified live, site is Cloudflare-protected).
3. Lee roll owner names truncate co-owners; live layer covers Lee co-owners. Decedent's spouse-only titles
   (tenancy by entirety) are found only when the decedent is named on title.
4. Decedent address extraction finds an address in ~30% of cases (squashed PDF text); more address links = more HIGH rows.
5. Cache key does not include live on/off: a run done while live failed is "unchanged" next time -> use `--fresh`.
6. Not wired into `READYLAND COMMAND CENTER.bat` menu yet (separate tool by design); could add a menu entry.
7. DOR roll download on the PC is slow (~16 min first time); already done, refresh every 45 days.
