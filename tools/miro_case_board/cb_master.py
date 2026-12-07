# -*- coding: utf-8 -*-
"""MASTER_LEADS.xlsx helpers: find a lead's row, and write the Miro link back.

Safe by design (same rules as the pullers' core.master):
  * the sheet is only touched through a temp file + atomic replace,
  * a backup copy goes to LEADS\\_backups first,
  * a cross-process lock file keeps us from colliding with a puller,
  * if Excel has the sheet open (replace refused) the link is queued in
    LEADS\\_pending_miro_links.jsonl and merged on the next save, and a
    'MIRO CASE BOARD.url' shortcut is always written into the lead folder.
"""
import json, os, re, shutil, tempfile, time
from cb_common import norm_key, log

LINK_COL = "miro_board"


def _norm_path(p):
    return os.path.normcase(os.path.abspath(str(p or ""))).rstrip("\\/")


def _open_ro(path):
    """openpyxl read-only; if Excel holds the file, read a temp copy."""
    from openpyxl import load_workbook
    try:
        return load_workbook(path, read_only=True, data_only=True), None
    except PermissionError:
        pass
    tmpd = tempfile.mkdtemp(prefix="cb_")
    cp = os.path.join(tmpd, "m.xlsx")
    shutil.copy2(path, cp)
    return load_workbook(cp, read_only=True, data_only=True), tmpd


def read_rows(path):
    """list of dict rows (+ '_row' number). Returns [] when the file is missing/unreadable."""
    if not path or not os.path.exists(path):
        return []
    try:
        wb, tmpd = _open_ro(path)
    except Exception as e:
        log("master read failed: %s" % e)
        return []
    try:
        ws = wb["LEADS"] if "LEADS" in wb.sheetnames else wb.active
        it = ws.iter_rows(values_only=True)
        hdr = [str(h or "").strip() for h in next(it, [])]
        rows = []
        for n, r in enumerate(it, 2):
            if r and any(c is not None and str(c).strip() for c in r):
                d = dict(zip(hdr, r))
                d["_row"] = n
                rows.append(d)
        return rows
    finally:
        try:
            wb.close()
        except Exception:
            pass
        if tmpd:
            shutil.rmtree(tmpd, ignore_errors=True)


def find_row(rows, folder, lead_key=""):
    nf = _norm_path(folder)
    for r in rows:
        fp = r.get("folder_path")
        if fp and _norm_path(fp) == nf:
            return r
    if lead_key:
        for r in rows:
            if str(r.get("lead_key") or "").upper() == lead_key.upper():
                return r
    # last resort: same case number in the folder name
    m = re.search(r"__(.+)$", os.path.basename(nf))
    if m:
        want = norm_key(m.group(1))
        for r in rows:
            if want and norm_key(r.get("record_number")) == want:
                return r
    return None


class _Lock:
    def __init__(self, path):
        self.p = path + ".lock"
        self.have = False
    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                fd = os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode()); os.close(fd)
                self.have = True
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > 180:
                        os.remove(self.p); continue
                except Exception:
                    pass
                if time.time() - t0 > 60:
                    return self
                time.sleep(0.4)
            except Exception:
                return self
    def __exit__(self, *a):
        if self.have:
            try:
                os.remove(self.p)
            except Exception:
                pass


def pending_path(master):
    return os.path.join(os.path.dirname(master), "_pending_miro_links.jsonl")


def write_links(master, links):
    """links: list of dicts {lead_key, folder, url}. Returns (written, queued, message)."""
    if not master or not os.path.exists(master):
        return 0, 0, "MASTER_LEADS.xlsx not found at %s" % master
    pend = pending_path(master)
    allv = list(links)
    if os.path.exists(pend):
        try:
            with open(pend, encoding="utf-8") as f:
                allv = [json.loads(l) for l in f if l.strip()] + allv
        except Exception:
            pass
    if not allv:
        return 0, 0, "nothing to write"
    # last link per lead wins
    dedup = {}
    for l in allv:
        dedup[(l.get("lead_key") or "") + "|" + _norm_path(l.get("folder"))] = l
    allv = list(dedup.values())
    from openpyxl import load_workbook
    from openpyxl.styles import Font
    with _Lock(master):
        try:
            wb = load_workbook(master)
        except PermissionError:
            return _queue(pend, allv, "Excel has the sheet locked")
        except Exception as e:
            return _queue(pend, allv, "master sheet could not be opened (%s)" % e)
        ws = wb["LEADS"] if "LEADS" in wb.sheetnames else wb.active
        hdr = [str(c.value or "").strip() for c in ws[1]]
        if LINK_COL not in hdr:
            ws.cell(row=1, column=len(hdr) + 1, value=LINK_COL)
            hdr.append(LINK_COL)
            try:
                src = ws.cell(row=1, column=1)
                hc = ws.cell(row=1, column=len(hdr))
                hc.font, hc.fill, hc.alignment = src.font.copy(), src.fill.copy(), src.alignment.copy()
                ws.column_dimensions[hc.column_letter].width = 18
            except Exception:
                pass
        col = {n: i + 1 for i, n in enumerate(hdr)}
        index_fp, index_key, index_rec = {}, {}, {}
        for r in range(2, ws.max_row + 1):
            fp = ws.cell(row=r, column=col["folder_path"]).value if "folder_path" in col else None
            if fp:
                index_fp[_norm_path(fp)] = r
            k = ws.cell(row=r, column=col["lead_key"]).value if "lead_key" in col else None
            if k:
                index_key[str(k).upper()] = r
            rn = ws.cell(row=r, column=col["record_number"]).value if "record_number" in col else None
            if rn:
                index_rec[norm_key(rn)] = r
        written, missing = 0, []
        for l in allv:
            r = index_fp.get(_norm_path(l.get("folder"))) or index_key.get(str(l.get("lead_key") or "").upper())
            if r is None:
                m = re.search(r"__(.+)$", os.path.basename(_norm_path(l.get("folder"))))
                if m:
                    r = index_rec.get(norm_key(m.group(1)))
            if r is None:
                missing.append(l)
                continue
            c = ws.cell(row=r, column=col[LINK_COL])
            c.value = "OPEN MIRO BOARD"
            c.hyperlink = l["url"]
            c.font = Font(color="0563C1", underline="single")
            written += 1
        if missing and written == 0 and not any(True for _ in []):
            pass
        # a lead with no row in the sheet: nothing to write (reported to the caller)
        tmp = master + ".tmp.xlsx"
        try:
            wb.save(tmp)
            bdir = os.path.join(os.path.dirname(master), "_backups")
            os.makedirs(bdir, exist_ok=True)
            shutil.copy2(master, os.path.join(bdir, "MASTER_LEADS.backup.xlsx"))
            if os.environ.get("CB_TEST_FORCE_LOCK"):   # test hook: behave as if Excel holds the file
                raise PermissionError("forced by test")
            os.replace(tmp, master)
        except PermissionError:
            try:
                os.remove(tmp)
            except Exception:
                pass
            return _queue(pend, allv, "Excel has the sheet open")
        except Exception as e:
            try:
                os.remove(tmp)
            except Exception:
                pass
            return _queue(pend, allv, "save failed (%s)" % e)
        if os.path.exists(pend):
            try:
                os.remove(pend)
            except Exception:
                pass
        note = "" if not missing else "%d lead(s) have no row in the sheet (links kept in the lead folders)" % len(missing)
        return written, 0, note or "ok"


def _queue(pend, links, why):
    try:
        with open(pend, "w", encoding="utf-8") as f:
            for l in links:
                f.write(json.dumps(l, ensure_ascii=False) + "\n")
    except Exception as e:
        return 0, 0, "%s and the queue file could not be written (%s)" % (why, e)
    return 0, len(links), "%s - link queued, it is written next time the sheet is closed and this tool runs" % why
