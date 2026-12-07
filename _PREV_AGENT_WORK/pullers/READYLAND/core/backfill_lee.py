"""Index the existing Desktop\\LEE PROBATE\\leads folders into MASTER_LEADS.xlsx.

Nothing is moved or re-downloaded: each lead folder stays where it is and gets
lead.json, CONTACTS.csv and LEAD_SUMMARY.md written next to its PDFs.
"""
import glob, json, os, re, sys, time
from . import master, summary
from .seen import Seen
from .paths import config

G, Y, X = "\033[92m", "\033[93m", "\033[0m"


def run(ocr=True):
    roots = [r for r in config().get("legacy_lead_dirs", []) if os.path.isdir(r)]
    if not roots:
        print("no legacy LEE PROBATE leads folder found")
        return 1
    leads = []
    for root in roots:
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ("_pages", "_text")]
            pdfs = [f for f in files if f.lower().endswith(".pdf")]
            if not pdfs:
                continue
            nums = {}
            for f in pdfs:
                m = re.match(r"^(\d{2}-[A-Z]{2}-\d{4,7})__", f)
                if m:
                    nums[m.group(1)] = nums.get(m.group(1), 0) + 1
            if not nums:
                continue
            case = max(nums, key=nums.get)
            leads.append((dirpath, case))
    print(f"  {len(leads)} lead folder(s) found under {', '.join(roots)}")
    meta = {}
    for root in roots:
        for cj in glob.glob(os.path.join(root, "**", "cases.json"), recursive=True) + \
                  glob.glob(os.path.join(os.path.dirname(root), "cases.json")):
            try:
                for cn, c in (json.load(open(cj, encoding="utf-8")).get("cases") or {}).items():
                    meta[cn] = c
            except Exception:
                pass
    t0 = time.time()
    batch = []
    seen = Seen("lee_probate")
    for i, (folder, case) in enumerate(leads, 1):
        parent = os.path.dirname(folder)
        detail = None
        for cand in (os.path.join(parent, "_pages", "_detail_%s.html" % case.replace("-", "_")),
                     os.path.join(folder, "_case_page.html")):
            if os.path.exists(cand):
                detail = open(cand, encoding="utf-8", errors="ignore").read()
                break
        c = meta.get(case) or {}
        run_name = os.path.basename(parent) if re.match(r"\d{4}-\d{2}-\d{2}_to_", os.path.basename(parent)) else "legacy"
        row = {"county": "Lee", "state": "FL", "source": "PROBATE", "record_number": case,
               "subject_name": c.get("decedent") or os.path.basename(folder).replace("_", " ").title(),
               "status": c.get("status", ""), "engine": "lee_probate (legacy run %s)" % run_name,
               "url": "https://matrix.leeclerk.org"}
        try:
            row = summary.build(folder, row, detail, ocr=ocr)
        except Exception as e:
            print(f"  {Y}summary failed {case}: {str(e)[:80]}{X}")
            row["folder_path"] = folder
        batch.append(row)
        seen.mark("Lee", case, folder, True, legacy=True)
        el = int(time.time() - t0)
        print(f"  {G}[{i}/{len(leads)}]{X} {case} {row.get('subject_name','')[:30]:30s} "
              f"docs={row.get('docs','?'):>3} phones={len((row.get('phones') or '').split('; ')) if row.get('phones') else 0} "
              f"{el // 60:02d}:{el % 60:02d}", flush=True)
        if len(batch) >= 10:
            master.upsert_many(batch)
            batch = []
    if batch:
        master.upsert_many(batch)
    print(f"  {G}indexed {len(leads)} legacy Lee lead(s) into MASTER_LEADS.xlsx{X}")
    return 0
