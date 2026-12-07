import sys, time, json, re
from scrapling.fetchers import Fetcher, StealthyFetcher
URLS = {
 "zillow": "https://www.zillow.com/lee-county-fl/land/",
 "realtor": "https://www.realtor.com/realestateandhomes-search/Lee-County_FL/type-land",
 "redfin": "https://www.redfin.com/county/464/FL/Lee-County/filter/property-type=land",
 "landwatch": "https://www.landwatch.com/florida-land-for-sale/lee-county/acres-1-5",
}
MARK = ["captcha", "px-captcha", "press & hold", "confirm you are human", "kpsdk", "access to this page has been denied", "taking longer than usual", "are you a robot"]
out = {}
for k, u in URLS.items():
    for tier in ("http", "stealth"):
        t = time.time()
        try:
            if tier == "http":
                r = Fetcher.get(u, impersonate="chrome", stealthy_headers=True, timeout=40)
            else:
                r = StealthyFetcher.fetch(u, headless=True, network_idle=True, timeout=90000, block_webrtc=True, hide_canvas=True)
            h = r.html_content if hasattr(r, "html_content") else str(r.body)
            low = h.lower()
            out[k + "_" + tier] = {"status": r.status, "len": len(h), "blocked": [m for m in MARK if m in low],
                                   "next_data": "__NEXT_DATA__" in h, "listResults": "listResults" in h, "propertyResults": "propertyResults" in h,
                                   "secs": round(time.time() - t, 1)}
            open(r"C:\Users\Owner\probe_%s_%s.html" % (k, tier), "w", encoding="utf-8").write(h)
        except Exception as e:
            out[k + "_" + tier] = {"err": repr(e)[:300]}
        print(k, tier, out[k + "_" + tier], flush=True)
json.dump(out, open(r"C:\Users\Owner\probe_scr.json", "w"), indent=1)
