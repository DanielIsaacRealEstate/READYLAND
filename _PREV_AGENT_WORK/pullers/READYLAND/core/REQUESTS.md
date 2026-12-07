
## 2026-12-06 - buyers_permits_lee / buyers_permits_lake (buyer puller engines)
- Please add a menu group **"BUYERS (who buys lots)"** listing every engine whose manifest has `"source": "BUYERS"` (auto-discovered via registry; no launcher code needed if groups are by module - module is `other`).
- These engines write `LEADS\<COUNTY>\BUYERS\<RUN>\BUYERS_<COUNTY>.xlsx`, one folder per buyer, and `LEADS\BUYERS_MASTER.xlsx`.
  They deliberately do NOT write `leads.jsonl` / MASTER_LEADS (buyers are not seller leads). They write `run_dir\buyers.jsonl` instead.
  Request: launcher should not expect leads.jsonl for source=BUYERS, and could add a "Open BUYERS_MASTER.xlsx" menu item.
- Documents: Accela permit detail pages are saved as `.html` (`<permit>__NN_PERMIT_DETAIL.html`), Cape Coral feed rows as `.json`, Lake report blocks as `.html`, Sunbiz detail as `.html`. If core gets an HTML->PDF helper, these engines can switch to PDF.
- requires: Lee = curl_cffi, pandas, openpyxl. Lake = + camoufox (first run: `python -m camoufox fetch`, ~1.3 GB) because the Lake County permit report sits behind Cloudflare.
- No creds. Read-only GET/search only.
