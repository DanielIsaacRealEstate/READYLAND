"""MASTER_LEADS.xlsx - one index for every engine. Append + dedupe.

Dedupe key = county|source|normalised record_number.
User columns (call_status, assigned_to, notes) are never overwritten.
If Excel has the file open, rows queue in _pending_master.jsonl and are
written on the next save.
"""
import json, os, re, time
from .paths import master_path, leads_root

COLUMNS = [
    ("lead_key", 22), ("county", 10), ("state", 6), ("source", 14), ("record_number", 16),
    ("record_type", 22), ("filed_date", 11), ("subject_name", 28), ("date_of_death", 13),
    ("petitioner_name", 26), ("petitioner_address", 36), ("attorney", 22), ("attorney_phone", 14),
    ("heirs", 50), ("property", 50), ("phones", 28), ("emails", 30), ("amount", 12),
    ("flags", 24), ("status", 10), ("docs", 6), ("folder", 14), ("url", 14), ("engine", 14),
    ("call_status", 14), ("assigned_to", 12), ("notes", 30), ("first_seen", 17),
    ("last_updated", 17), ("folder_path", 40), ("extra", 20),
]
NAMES = [c for c, _ in COLUMNS]
USER_COLS = {"call_status", "assigned_to", "notes"}
ALWAYS_REFRESH = {"status", "docs", "folder_path", "last_updated", "flags"}


def norm_num(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def lead_key(row):
    return "%s|%s|%s" % (str(row.get("county", "")).upper(), str(row.get("source", "")).upper(),
                         norm_num(row.get("record_number")))


def _pending():
    return os.path.join(leads_root(), "_pending_master.jsonl")


def _clean(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = "; ".join(str(x) for x in v if x)
    if isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False)
    v = str(v)
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", v)
    return v[:32000]


def _new_book():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = "LEADS"
    ws.append(NAMES)
    for i, (c, w) in enumerate(COLUMNS, 1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F5130")
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[cell.column_letter].width = w
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = "A1:%s1" % ws.cell(row=1, column=len(NAMES)).column_letter
    return wb


def _load():
    from openpyxl import load_workbook
    p = master_path()
    if os.path.exists(p):
        wb = load_workbook(p)
        ws = wb["LEADS"] if "LEADS" in wb.sheetnames else wb.active
        hdr = [c.value for c in ws[1]]
        # add any new columns at the end (older sheet)
        for n in NAMES:
            if n not in hdr:
                ws.cell(row=1, column=len(hdr) + 1, value=n)
                hdr.append(n)
        return wb, ws, hdr
    wb = _new_book()
    return wb, wb.active, list(NAMES)


class _Lock:
    """Cross-process lock so two engines never save the sheet at the same time."""
    def __init__(self):
        self.p = master_path() + ".lock"
    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                fd = os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode()); os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > 180:
                        os.remove(self.p); continue
                except Exception:
                    pass
                if time.time() - t0 > 240:
                    return self
                time.sleep(0.5)
    def __exit__(self, *a):
        try:
            os.remove(self.p)
        except Exception:
            pass


def upsert_many(rows):
    """Insert/merge rows. Returns (added, updated, queued)."""
    with _Lock():
        return _upsert_many(rows)


def _upsert_many(rows):
    rows = [r for r in (rows or []) if r and r.get("record_number")]
    pend = _pending()
    if os.path.exists(pend):
        try:
            with open(pend, encoding="utf-8") as f:
                rows = [json.loads(l) for l in f if l.strip()] + rows
        except Exception:
            pass
    if not rows:
        return 0, 0, 0
    from openpyxl.styles import Font
    wb, ws, hdr = _load()
    col = {n: i + 1 for i, n in enumerate(hdr)}
    index = {}
    for r in range(2, ws.max_row + 1):
        k = ws.cell(row=r, column=col["lead_key"]).value
        if k:
            index[k] = r
    now = time.strftime("%Y-%m-%d %H:%M")
    added = updated = 0
    for row in rows:
        row = dict(row)
        k = lead_key(row)
        row["lead_key"] = k
        row["last_updated"] = now
        if row.get("folder_path"):
            row["folder"] = "OPEN FOLDER"
        r = index.get(k)
        if r is None:
            r = ws.max_row + 1
            index[k] = r
            row["first_seen"] = now
            added += 1
            for n in hdr:
                if n in USER_COLS and not row.get(n):
                    continue
                ws.cell(row=r, column=col[n], value=_clean(row.get(n)))
        else:
            updated += 1
            for n in hdr:
                if n in USER_COLS or n == "first_seen" or n not in row:
                    continue
                new = _clean(row.get(n))
                cur = ws.cell(row=r, column=col[n]).value
                if new and (not cur or n in ALWAYS_REFRESH or len(new) > len(str(cur))):
                    ws.cell(row=r, column=col[n], value=new)
        fp = ws.cell(row=r, column=col["folder_path"]).value
        if fp:
            c = ws.cell(row=r, column=col["folder"])
            c.value = "OPEN FOLDER"
            c.hyperlink = fp
            c.font = Font(color="0563C1", underline="single")
        u = ws.cell(row=r, column=col["url"]).value
        if u and str(u).startswith("http"):
            ws.cell(row=r, column=col["url"]).hyperlink = u
    p = master_path()
    tmp = p + ".tmp.xlsx"
    try:
        wb.save(tmp)
        if os.path.exists(p):
            import shutil
            bdir = os.path.join(os.path.dirname(p), "_backups")
            os.makedirs(bdir, exist_ok=True)
            shutil.copy2(p, os.path.join(bdir, "MASTER_LEADS.backup.xlsx"))
            daily = os.path.join(bdir, "MASTER_LEADS_%s.xlsx" % time.strftime("%Y%m%d"))
            if not os.path.exists(daily):
                shutil.copy2(p, daily)
        os.replace(tmp, p)
    except PermissionError:
        try:
            os.remove(tmp)
        except Exception:
            pass
        with open(pend, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return 0, 0, len(rows)
    if os.path.exists(pend):
        os.remove(pend)
    return added, updated, 0


def upsert(row):
    return upsert_many([row])


def read_all():
    """List of dicts (for call list / UI stats)."""
    p = master_path()
    if not os.path.exists(p):
        return []
    from openpyxl import load_workbook
    wb = load_workbook(p, read_only=True)
    ws = wb["LEADS"] if "LEADS" in wb.sheetnames else wb.active
    it = ws.iter_rows(values_only=True)
    hdr = list(next(it, []))
    out = [dict(zip(hdr, r)) for r in it if r and any(r)]
    wb.close()
    return out
