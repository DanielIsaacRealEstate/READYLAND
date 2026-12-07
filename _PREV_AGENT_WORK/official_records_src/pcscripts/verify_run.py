"""verify_run.py <run_dir> : check every subject folder has LEAD_SUMMARY.md, lead.json and valid PDFs named <inst>__NN_<TYPE>.pdf"""
import sys, os, re, json
from pypdf import PdfReader
run = sys.argv[1]
bad = 0; n = 0; pdfs = 0; pages = 0
for d in sorted(os.listdir(run)):
    p = os.path.join(run, d)
    if not os.path.isdir(p) or "__" not in d: continue
    n += 1
    inst = d.rsplit("__", 1)[1]
    files = os.listdir(p)
    for need in ("LEAD_SUMMARY.md", "lead.json"):
        if need not in files: print("MISSING", need, d); bad += 1
    pl = [f for f in files if f.lower().endswith(".pdf")]
    if not pl: print("NO PDF", d); bad += 1
    for f in pl:
        if not re.match(re.escape(inst) + r"__\d\d_[A-Z0-9_]+\.pdf$", f): print("NAME?", d, f); bad += 1
        try:
            r = PdfReader(os.path.join(p, f)); k = len(r.pages); pages += k; pdfs += 1
            if k < 1: print("EMPTY", f); bad += 1
        except Exception as e:
            print("BADPDF", d, f, e); bad += 1
    if any(f.endswith(".part") for f in files): print("PARTIAL", d); bad += 1
print(f"folders={n} pdfs={pdfs} pages={pages} problems={bad}")
