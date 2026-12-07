import sys, os, re, json
sys.path.insert(0, r"C:\Users\Owner\Desktop\READYLAND")
from core.fetch import Fetch
OUT = os.path.join(os.environ["TEMP"], "lee_probe"); os.makedirs(OUT, exist_ok=True)
f = Fetch(engine_id="lee_probe", log=print, tries=2)
home = f.get("https://matrix.leeclerk.org/", allow_escalate=False)
h = home.html
open(os.path.join(OUT, "h_home.html"), "w", encoding="utf-8").write(h)
i = h.find('action="/Home/SearchByDateAndCaseType"'); j = h.find("</form>", i); form = h[i:j]
tok = re.search(r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"', form).group(1)
data = {"__RequestVerificationToken": tok, "byDateAndCaseType.DateFrom": "12/01/2026", "byDateAndCaseType.DateTo": "12/02/2026", "searchButton": "SearchByDateAndCaseType"}
for m in re.finditer(r'id="byDateAndCaseType_CaseTypes_(\d+)__Description"[^>]*value="([^"]*)"', form):
    k, desc = m.group(1), m.group(2)
    g = re.search(r'id="byDateAndCaseType_CaseTypes_%s__CaseGroupId"[^>]*value="([^"]*)"' % k, form)
    data["byDateAndCaseType.CaseTypes[%s].CaseTypeChecked" % k] = "true" if desc.strip().lower() == "probate" else "false"
    data["byDateAndCaseType.CaseTypes[%s].CaseGroupId" % k] = g.group(1) if g else ""
    data["byDateAndCaseType.CaseTypes[%s].Description" % k] = desc
r = f.post("https://matrix.leeclerk.org/Home/SearchByDateAndCaseType", data=data)
open(os.path.join(OUT, "h_search.html"), "w", encoding="utf-8").write(r.html)
print("search", r.status, len(r.html), "Error Encountered" in r.html, len(re.findall(r"AlertName\(", r.html)))
cid = re.search(r"AlertName\((\d+)", r.html)
if cid:
    c = f.post("https://matrix.leeclerk.org/Case/ViewCase", data={"CaseIDSelected": cid.group(1)})
    open(os.path.join(OUT, "h_case.html"), "w", encoding="utf-8").write(c.html)
    print("case", c.status, len(c.html), "Case Header" in c.html, len(re.findall(r"pushDataAndShow\('", c.html)))
    tok2 = re.search(r"pushDataAndShow\('([^']+)'\s*,\s*'D'", c.html)
    if tok2:
        ok = f.download("https://matrix.leeclerk.org/Case/DocViewer?pdfName=" + tok2.group(1), os.path.join(OUT, "h_doc.pdf"))
        print("doc download", ok)
f.close()
