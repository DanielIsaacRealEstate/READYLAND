"""Read the OFFICIAL RECORDS tabs of the portals sheet and write READYLAND\\creds\\official_records_<county>.json
for every row that has a username or password. Never prints any value."""
import sys, os, json, re, contextlib, io
import openpyxl
xlsx = sys.argv[1]
CREDS = r"C:\Users\Owner\Desktop\READYLAND\creds"
os.makedirs(CREDS, exist_ok=True)
with contextlib.redirect_stderr(io.StringIO()):
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
wrote = none = 0
for tab in ("OFFICIAL RECORDS (FL)", "OFFICIAL RECORDS (TX)"):
    if tab not in wb.sheetnames:
        print("tab missing:", tab); continue
    rows = list(wb[tab].iter_rows(values_only=True))
    hdr = [str(h or "").strip().lower() for h in rows[0]]
    iu = next((i for i, h in enumerate(hdr) if "user" in h), None)
    ip = next((i for i, h in enumerate(hdr) if "pass" in h), None)
    il = next((i for i, h in enumerate(hdr) if "link" in h), None)
    for r in rows[1:]:
        if not r or not r[0]: continue
        county = re.sub(r"\s+county$", "", str(r[0]).strip(), flags=re.I)
        cid = re.sub(r"[^a-z0-9]+", "_", county.lower()).strip("_")
        u = str(r[iu]).strip() if iu is not None and iu < len(r) and r[iu] not in (None, "") else ""
        p = str(r[ip]).strip() if ip is not None and ip < len(r) and r[ip] not in (None, "") else ""
        if not (u or p):
            none += 1; print("%s: no login in sheet" % county); continue
        name = "official_records_%s.json" % cid
        with open(os.path.join(CREDS, name), "w", encoding="utf-8") as f:
            json.dump({"username": u, "password": p, "portal": str(r[il] or "") if il is not None else ""}, f)
        wrote += 1; print("wrote %s: OK" % name)
print("done: %d login file(s) written, %d portal(s) with no login in the sheet" % (wrote, none))
