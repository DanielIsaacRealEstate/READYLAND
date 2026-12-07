"""Write portal logins from the user's portals spreadsheet into READYLAND\\creds\\<name>.json.

    python -m core.import_creds "C:\\path\\to\\portals.xlsx"

Prints ONLY file names and OK / missing-field names. Never prints, logs or echoes a value.
Name = <county>_<sheet kind>, e.g. lake_court.json, duval_court.json, brevard_official.json.
The Lee Matrix pointer (lee_matrix -> Desktop\\LEE PROBATE\\mx_creds.json) is left alone.
"""
import json, os, re, sys
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
CREDS = os.path.join(os.path.dirname(HERE), "creds")
KIND = [("COURT RECORDS", "court"), ("OFFICIAL RECORDS", "official"), ("ARREST", "arrest"), ("JAIL", "jail")]


def slug(s):
    s = re.sub(r"\bcounty\b", "", str(s or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def main(xlsx):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    os.makedirs(CREDS, exist_ok=True)
    written = 0
    for ws in wb.worksheets:
        kind = next((k for t, k in KIND if t in ws.title.upper()), None)
        if not kind:
            continue
        state = "tx" if "(TX)" in ws.title.upper() else "fl"
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        h = [str(c or "").strip().lower() for c in rows[0]]
        if "username" not in h or "password" not in h:
            continue
        ui, pi = h.index("username"), h.index("password")
        li = next((i for i, x in enumerate(h) if "link" in x), 2)
        for r in rows[1:]:
            if not r or len(r) <= pi:
                continue
            u = str(r[ui] or "").strip()
            p = str(r[pi] or "").strip()
            county = slug(r[0])
            if not (u or p) or not county or len(county) < 3:
                continue
            link = str(r[li] or "").strip()
            host = urlparse(link if "://" in link else "http://" + link).netloc.lower()
            name = "%s_%s%s" % (county, kind, "" if state == "fl" else "_" + state)
            path = os.path.join(CREDS, name + ".json")
            if os.path.exists(path):   # two portals for one county: keep both
                try:
                    old = json.load(open(path, encoding="utf-8"))
                    if old.get("host") and old.get("host") != host:
                        name = name + "_" + slug(host.split(".")[0] if host else "2")
                        path = os.path.join(CREDS, name + ".json")
                except Exception:
                    pass
            data = {"username": u, "email": u, "password": p, "portal": link, "host": host,
                    "county": str(r[0] or "").strip(), "source_sheet": ws.title}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
            missing = [k for k in ("username", "password") if not data[k]]
            print("wrote %s.json: %s" % (name, "OK" if not missing else "missing " + ", ".join(missing)))
            written += 1
    # Lee: say whether the sheet login matches the one the puller already uses (yes/no only)
    lee_sheet = os.path.join(CREDS, "lee_court.json")
    mx = os.path.join(os.path.expanduser("~"), "Desktop", "LEE PROBATE", "mx_creds.json")
    if os.path.exists(lee_sheet) and os.path.exists(mx):
        try:
            a = json.load(open(lee_sheet, encoding="utf-8"))
            b = json.load(open(mx, encoding="utf-8-sig"))
            same_u = (a.get("username") or "").lower() == (b.get("email") or b.get("username") or "").lower()
            same_p = a.get("password") == b.get("password")
            print("lee: sheet login matches mx_creds.json - user: %s, password: %s"
                  % ("yes" if same_u else "no", "yes" if same_p else "no"))
        except Exception:
            print("lee: could not compare")
    print("%d login file(s) written to %s" % (written, CREDS))


if __name__ == "__main__":
    main(sys.argv[1])
