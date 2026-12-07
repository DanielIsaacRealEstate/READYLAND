from curl_cffi import requests as cr
import re, json
from collections import Counter
PROX = "http://spq72z5iox:=b8lTHgn56mfzxd6MS@isp.decodo.com:10004"
s = cr.Session(impersonate="chrome", proxies={"http": PROX, "https": PROX})
t = s.get("https://www.foreclosure.com/listing/search?q=Florida&view=map", timeout=45).text
blocks = re.findall(r'application/ld\+json[\'"]>\s*(\{.*?\})\s*</script>(.*?)(?=<script|\Z)', t, re.S)
print("JSON-LD listing blocks on ONE FL map page:", len(blocks))
types = Counter(); land = []
for js, tail in blocks:
    try: d = json.loads(js)
    except Exception: continue
    addr = d.get("address", {}) if isinstance(d.get("address"), dict) else {}
    geo = d.get("geo", {}) if isinstance(d.get("geo"), dict) else {}
    pt = ""
    pm = re.search(r'fdc_listing_row_prop[\'"]>([^<]+)<', tail)
    if pm: pt = pm.group(1).strip()
    price = None
    prm = re.search(r"\$([\d,]{4,})", tail)
    if prm: price = int(prm.group(1).replace(",", ""))
    types[pt] += 1
    if "land" in pt.lower():
        land.append({"street": addr.get("streetAddress"), "zip": addr.get("postalCode"),
                     "state": addr.get("addressRegion"), "lat": geo.get("latitude"),
                     "lng": geo.get("longitude"), "pt": pt, "price": price, "url": d.get("url", "")})
print("types:", types.most_common())
print("land count on page:", len(land))
for r in land[:6]:
    print("  ", r)
# how to paginate the map: check for pg / total / bounding controls
print("has pg param usage:", "&pg=" in t or "pg:" in t)
print("result count text:", re.findall(r"([\d,]{3,})\s*(?:Listings|Results|Properties|Foreclosures)", t)[:3])
