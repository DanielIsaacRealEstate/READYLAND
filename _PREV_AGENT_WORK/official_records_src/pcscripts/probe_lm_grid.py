import sys, asyncio, re
sys.path.insert(0, r"C:\Users\Owner\Desktop\READYLAND"); sys.path.insert(0, r"C:\Users\Owner\Desktop\READYLAND\engines")
from scrapling.fetchers import FetcherSession
base = sys.argv[1].rstrip("/"); df, dt = sys.argv[2], sys.argv[3]
H = {"X-Requested-With": "XMLHttpRequest"}
with FetcherSession(impersonate="chrome") as s:
    s.get(base + "/")
    s.post(base + "/Search/SetDisclaimer", data={})
    p = s.get(base + "/search/index?theme=.blue&section=searchCriteriaDocuments")
    t = p.body.decode("utf-8", "replace")
    m = re.search(r"docTypeArray\[\d+\]\s*=\s*\{id:'(\d+)',\s*code:'(LP|LIS)", t)
    ids = re.findall(r"docTypeArray\[\d+\]\s*=\s*\{id:'(\d+)',\s*code:'([^']*)',\s*description:'([^']*)'", t)
    lp = [i for i, c, d in ids if "PENDENS" in d.upper()]
    print("types", len(ids), "lp", lp)
    c = {"doctype": ",".join(lp), "beginDate": df, "endDate": dt, "recordCount": "2000", "exclude": "false", "ReturnIndexGroups": "false", "townName": "", "mobileHomesOnly": "false"}
    g = s.post(base + "/Search/DocumentTypeSearch", data=c, headers=H).body.decode("utf-8", "replace")
    open(r"C:\Users\Owner\or_recon\grid.html", "w", encoding="utf-8").write(g)
    for th in re.findall(r"<th[^>]*>", g): print(th[:200])
