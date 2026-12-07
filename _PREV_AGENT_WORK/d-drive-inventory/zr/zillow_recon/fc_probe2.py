from curl_cffi import requests as cr
import re, json
from collections import Counter
PROX = "http://spq72z5iox:=b8lTHgn56mfzxd6MS@isp.decodo.com:10005"
s = cr.Session(impersonate="chrome", proxies={"http": PROX, "https": PROX})

def analyze(url, label):
    t = s.get(url, timeout=45).text
    blocks = re.findall(r'application/ld\+json[\'"]>\s*(\{.*?\})\s*</script>(.*?)(?=<script|\Z)', t, re.S)
    types = Counter()
    for js, tail in blocks:
        pm = re.search(r'fdc_listing_row_prop[\'"]>([^<]+)<', tail)
        types[(pm.group(1).strip() if pm else "?")] += 1
    print(f"{label}: len={len(t)} jsonld_blocks={len(blocks)} types={types.most_common()}")
    return t

# list view, 100/page — does it carry JSON-LD per card?
analyze("https://www.foreclosure.com/listing/search?q=Florida&view=list&ps=100", "LIST ps=100")

# hunt for the working property-type filter. Try named + numeric variants for vacant land.
for q in ["&pt=6", "&pt=vacant-land", "&pt=land", "&ptany=0&pt=6", "&tl=6", "&ptype=land",
          "&pt=VL", "&asset=land"]:
    analyze(f"https://www.foreclosure.com/listing/search?q=Florida&view=map{q}", f"map{q}")

# does an SEO land path exist?
for path in ["https://www.foreclosure.com/listings/florida/vacant-land/",
             "https://www.foreclosure.com/listings/florida/land/",
             "https://www.foreclosure.com/type/land/florida/"]:
    try:
        r = s.get(path, timeout=40)
        print(f"SEO {path} -> {r.status_code} len {len(r.text)}")
    except Exception as e:
        print("SEO err", str(e)[:50])
