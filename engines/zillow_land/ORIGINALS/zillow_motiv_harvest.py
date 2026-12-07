#!/usr/bin/env python3
"""Motivated for-sale VACANT LAND per county (Zillow): FSBO + PRICE-CUT.
Reuses the camoufox StealthyFetcher + async-create-search-page-state bypass.
Off-market/Make-Me-Move: Zillow discontinued Make Me Move (2021) -> not obtainable (0 rows, honest)."""
import json, re, time, os
from scrapling.fetchers import StealthyFetcher
from land_harvest import bbox

REG = json.load(open("out/region_map.json"))
CKPT = "out/_zillow_motiv.jsonl"
JS = ('async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",'
      '{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),'
      'credentials:"include"});return {status:r.status, body: await r.text()};}')


def fs(fsba, fsbo):
    return {"sort": {"value": "days"}, "land": {"value": True}, "sf": {"value": False},
            "con": {"value": False}, "tow": {"value": False}, "mf": {"value": False},
            "manu": {"value": False}, "apco": {"value": False}, "apa": {"value": False},
            "fsba": {"value": fsba}, "fsbo": {"value": fsbo}, "nc": {"value": False},
            "cmsn": {"value": False}, "auc": {"value": False}, "fore": {"value": False},
            "rs": {"value": False}}


def ev(page, payload):
    for _ in range(4):
        try:
            res = page.evaluate(JS, payload)
        except Exception:
            try:
                page.goto("https://www.zillow.com/homes/", wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            time.sleep(2); continue
        if res.get("status") == 200:
            try:
                return json.loads(res["body"])
            except Exception:
                return None
        try:
            page.goto("https://www.zillow.com/homes/", wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass
        time.sleep(2)
    return None


def acres(hi, it):
    v = hi.get("lotAreaValue"); u = hi.get("lotAreaUnit")
    if v and u:
        if u == "acres":
            return round(v, 3)
        if u in ("sqft", "squareFeet"):
            return round(v / 43560.0, 3)
    s = (it.get("lotAreaString") or "").lower()
    m = re.search(r"([\d,.]+)\s*acre", s)
    if m:
        try:
            return round(float(m.group(1).replace(",", "")), 3)
        except Exception:
            return None
    m = re.search(r"([\d,]+)\s*sqft", s)
    if m:
        try:
            return round(float(m.group(1).replace(",", "")) / 43560.0, 3)
        except Exception:
            return None
    return None


PC = re.compile(r"\$[\d,]+\s*\(")
def is_cut(ft):
    t = (ft or "").lower()
    return ("cut" in t) or ("reduced" in t) or bool(PC.search(ft or ""))


def rowfrom(it, hi, motiv, c):
    return {"zpid": it.get("zpid"), "addr": it.get("addressStreet") or it.get("address"),
            "city": it.get("addressCity"), "zip": it.get("addressZipcode"),
            "price": it.get("unformattedPrice") or hi.get("price"), "acres": acres(hi, it),
            "broker": it.get("brokerName"), "lat": hi.get("latitude"), "lng": hi.get("longitude"),
            "motiv": motiv, "flex": it.get("flexFieldText"),
            "url": "https://www.zillow.com" + (it.get("detailUrl") or ""),
            "county": c["county"], "state": c["state"]}


def run():
    done = set()
    if os.path.exists(CKPT):
        for l in open(CKPT):
            try:
                d = json.loads(l)
                if "_county_done" in d:
                    done.add(d["_county_done"])
            except Exception:
                pass
    todo = [c for c in REG if (c["county"] + "|" + c["state"]) not in done]
    print("counties todo: %d/%d" % (len(todo), len(REG)), flush=True)

    def act(page):
        f = open(CKPT, "a")
        for ci, c in enumerate(todo):
            bb = bbox(c["lat"], c["lng"], c.get("sqmi") or 400)
            rid = c.get("regionId")
            region = [{"regionId": rid, "regionType": 4}] if rid else None
            found = {}
            # PASS 1: FSBO (fsbo true, fsba false)
            for pg in range(1, 4):
                sqs = {"isMapVisible": True, "mapBounds": bb, "filterState": fs(False, True),
                       "isListVisible": True, "mapZoom": 10, "pagination": {"currentPage": pg}}
                if region:
                    sqs["regionSelection"] = region
                d = ev(page, {"searchQueryState": sqs, "wants": {"cat1": ["total", "listResults"]}, "requestId": 2})
                lr = (d or {}).get("cat1", {}).get("searchResults", {}).get("listResults", []) if d else []
                if not lr:
                    break
                for it in lr:
                    if not it.get("zpid"):
                        continue
                    hi = it.get("hdpData", {}).get("homeInfo", {}) or {}
                    found[it["zpid"]] = rowfrom(it, hi, "FSBO", c)
                page.wait_for_timeout(400)
            # PASS 2: for-sale scan for PRICE-CUT
            for pg in range(1, 7):
                sqs = {"isMapVisible": True, "mapBounds": bb, "filterState": fs(True, True),
                       "isListVisible": True, "mapZoom": 10, "pagination": {"currentPage": pg}}
                if region:
                    sqs["regionSelection"] = region
                d = ev(page, {"searchQueryState": sqs, "wants": {"cat1": ["total", "listResults"]}, "requestId": 2})
                lr = (d or {}).get("cat1", {}).get("searchResults", {}).get("listResults", []) if d else []
                if not lr:
                    break
                for it in lr:
                    if not is_cut(it.get("flexFieldText")):
                        continue
                    z = it.get("zpid")
                    if not z:
                        continue
                    hi = it.get("hdpData", {}).get("homeInfo", {}) or {}
                    if z in found:
                        found[z]["motiv"] = "FSBO;PRICE-CUT"
                        found[z]["flex"] = it.get("flexFieldText")
                    else:
                        found[z] = rowfrom(it, hi, "PRICE-CUT", c)
                page.wait_for_timeout(400)
            for z, r in found.items():
                f.write(json.dumps(r) + "\n")
            f.write(json.dumps({"_county_done": c["county"] + "|" + c["state"]}) + "\n")
            f.flush()
            print("[%d/%d] %s, %s: %d motivated (fsbo/cut)" % (ci + 1, len(todo), c["county"], c["state"], len(found)), flush=True)
        f.close()
        return page

    StealthyFetcher.fetch("https://www.zillow.com/homes/", headless=True, page_action=act, timeout=3000000)


if __name__ == "__main__":
    run()
    print("HARVEST DONE", flush=True)
