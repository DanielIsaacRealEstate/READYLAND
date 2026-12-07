#!/usr/bin/env python3
"""Discover foreclosure.com internal API via camoufox stealth browser + network capture."""
import json, time, re
from scrapling.fetchers import StealthyFetcher

CANDIDATES = [
    "https://www.foreclosure.com/",
    "https://www.foreclosure.com/listing/search",
    "https://www.foreclosure.com/type/vacant-land",
]
captured = []

def act(page):
    def on_resp(resp):
        try:
            url = resp.url
            ct = (resp.headers or {}).get("content-type", "")
            if "json" in ct and "foreclosure.com" in url:
                captured.append({"url": url, "status": resp.status, "ct": ct})
        except Exception:
            pass
    page.on("response", on_resp)

    results = {}
    for u in CANDIDATES:
        try:
            r = page.goto(u, wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            html = page.content()
            results[u] = {"status": r.status if r else None, "len": len(html)}
            # scrape inline config / api hints
            apis = sorted(set(re.findall(r"['\"](/[a-zA-Z0-9._/-]*(?:api|search|listing|result)[a-zA-Z0-9._/-]*)['\"]", html)))
            results[u]["inline_api_paths"] = apis[:25]
            # framework state blobs
            for marker in ["__NEXT_DATA__", "__INITIAL_STATE__", "window.__", "apiUrl", "apiBase", "graphql"]:
                if marker in html:
                    results[u].setdefault("markers", []).append(marker)
            # try to reach a listing link
            links = re.findall(r'href="(/listing/[^"]+|/for-sale/[^"]+|/[a-z-]+/vacant-land[^"]*)"', html)
            results[u]["listing_links"] = sorted(set(links))[:10]
        except Exception as e:
            results[u] = {"error": str(e)[:120]}
        time.sleep(2)

    open("/home/stanley/zillow_recon/out/fc_discovery.json", "w").write(
        json.dumps({"page_results": results, "captured_json_xhr": captured}, indent=2))
    print(json.dumps({"page_results": results, "captured_json_xhr": captured[:40]}, indent=2)[:4000], flush=True)
    return page

StealthyFetcher.fetch("https://www.foreclosure.com/", headless=True, page_action=act, timeout=300000)
print("DISCOVERY DONE", flush=True)
