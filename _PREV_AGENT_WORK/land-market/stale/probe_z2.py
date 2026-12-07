import re, json, time
from scrapling.fetchers import Fetcher
def nd(h):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
    return json.loads(m.group(1)) if m else None
for u in ["https://www.zillow.com/lee-county-fl/land/0-20000_price/", "https://www.zillow.com/lee-county-fl/land/0-20000_price/3_p/",
          "https://www.zillow.com/homedetails/1611-Lincoln-Ave-Lehigh-Acres-FL-33972/103348541_zpid/"]:
    r = Fetcher.get(u, impersonate="chrome", stealthy_headers=True, timeout=40)
    h = r.html_content
    open(r"C:\Users\Owner\probe_z2_%d.html" % len(u), "w", encoding="utf-8").write(h)
    t = re.search(r'"totalResultCount":(\d+)', h)
    print(r.status, len(h), u, t.group(1) if t else None, "priceHistory" in h, "attributionInfo" in h, flush=True)
    time.sleep(2)
