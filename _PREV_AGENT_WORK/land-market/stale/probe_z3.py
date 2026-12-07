import re, json, time, urllib.parse
from scrapling.fetchers import Fetcher
base = "https://www.zillow.com/lee-county-fl/land/"
FS = {"sortSelection":{"value":"globalrelevanceex"},"isSingleFamily":{"value":False},"isTownhouse":{"value":False},"isMultiFamily":{"value":False},"isCondo":{"value":False},"isApartment":{"value":False},"isManufactured":{"value":False},"isApartmentOrCondo":{"value":False}}
def url(page, pmin=None, pmax=None):
    fs = dict(FS)
    if pmin is not None: fs["price"] = {"min": pmin, "max": pmax}
    q = {"pagination": {"currentPage": page}, "isMapVisible": False, "regionSelection": [{"regionId": 80, "regionType": 4}], "filterState": fs, "isListVisible": True}
    return base + "?searchQueryState=" + urllib.parse.quote(json.dumps(q, separators=(",", ":")))
for u in [url(3), url(1, 0, 20000), url(2, 0, 20000), url(1, 150000, 300000)]:
    r = Fetcher.get(u, impersonate="chrome", stealthy_headers=True, timeout=40)
    h = r.html_content
    t = re.search(r'"totalResultCount":(\d+)', h)
    print(r.status, len(h), t.group(1) if t else None, re.findall(r'"currentPage":(\d+)', h)[:1], re.findall(r'"zpid":"(\d+)"', h)[:3], flush=True)
    time.sleep(2)
