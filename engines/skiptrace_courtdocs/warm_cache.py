import glob, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textlayer import pdf_pages
root = sys.argv[1]
pdfs = sorted(glob.glob(os.path.join(root, "**", "*.pdf"), recursive=True))
t0 = time.time(); n = 0
for i, p in enumerate(pdfs):
    pages = pdf_pages(p)
    n += sum(1 for x in pages if x[2] == "ocr")
    if i % 25 == 0:
        print(f"{i}/{len(pdfs)} ocr_pages={n} {time.time()-t0:.0f}s", flush=True)
print("DONE", len(pdfs), n, time.time() - t0, flush=True)
