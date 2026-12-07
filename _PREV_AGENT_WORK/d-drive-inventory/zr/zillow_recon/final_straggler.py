import json, time
from curl_cffi import requests
from scrapling.fetchers import StealthyFetcher
from land_harvest import land_fs, bbox
A={json.loads(l)["fips"]:json.loads(l) for l in open("out/passA.jsonl")}
B={json.loads(l)["fips"]:json.loads(l) for l in open("out/passB.jsonl")}
ct=json.load(open("out/ct_extra.json"))
# 1) Carson City: pull precise from ct_extra by name -> key to gazetteer fips 32510
carson=[v for v in ct.values() if v["name"]=="Carson City"]
fixes={}
if carson:
    v=dict(carson[0]); v["fips"]="32510"; fixes["32510"]=v
# 2) St Marys MD (24037) + 3) 30d retries for giants
JS='async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),credentials:"include"});return {status:r.status, body:(await r.text())};}'
def parse(b):
    try: d=json.loads(b)
    except: return None,[]
    return d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount"), d.get("cat1",{}).get("searchResults",{}).get("listResults",[])
def ac(qs):
    for q in qs:
        try:
            r=requests.get("https://www.zillowstatic.com/autocomplete/v3/suggestions",params={"q":q},impersonate="chrome131",timeout=15)
            if r.status_code==200:
                for x in r.json().get("results",[]):
                    md=x.get("metaData",{})
                    if md.get("regionId") and md.get("regionType")=="county" and md.get("countyFIPS")=="24037":
                        return md["regionId"],md.get("lat"),md.get("lng")
        except: pass
        time.sleep(0.2)
    return None,None,None
RETRY30=["32003","41037","06027","32027"]  # Humboldt NV, Lake OR, Inyo CA, Pershing NV (fips)
def act(page):
    def bc(lat,lng,sqmi,doz,rid,wl=False):
        sqs={"isMapVisible":True,"mapBounds":bbox(lat,lng,sqmi),"filterState":land_fs(doz),"isListVisible":True,"mapZoom":9}
        if rid: sqs["regionSelection"]=[{"regionId":rid,"regionType":4}]
        w=["total"]+(["listResults"] if wl else [])
        for _ in range(3):
            try: r=page.evaluate(JS,{"searchQueryState":sqs,"wants":{"cat1":w},"requestId":2})
            except Exception:
                try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
                except: pass
                time.sleep(2); continue
            if r.get("status")==200: return parse(r["body"])
            try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
            except: pass
            time.sleep(2)
        return None,[]
    # St Marys
    rid,lat,lng=ac(["St. Mary's County, MD","Saint Marys County, MD","St Marys County, MD","St. Marys County, MD"])
    if rid:
        a=A["24037"]; t90,lr=bc(a["lat"],a["lng"],a["sqmi"],90,rid,True); page.wait_for_timeout(300); t30,_=bc(a["lat"],a["lng"],a["sqmi"],30,rid)
        lots=[x.get("hdpData",{}).get("homeInfo",{}).get("lotAreaValue") for x in lr]
        rec=dict(B.get("24037",{})); rec.update(st="MD",fips="24037",name="St. Mary's County",sqmi=a["sqmi"],lat=a["lat"],lng=a["lng"],regionId=rid,sold_90d=t90,sold_30d=t30,momentum_30_90=(round((t30 or 0)/t90,2) if t90 else None),quality="precise")
        fixes["24037"]=rec
        print("[FIX] St Marys MD rid=%s 90d=%s 30d=%s"%(rid,t90,t30),flush=True)
    # 30d retries
    for f in RETRY30:
        if f not in B: continue
        b=dict(B[f]); a=A[f]
        t30,_=bc(a["lat"],a["lng"],a["sqmi"],30,b.get("regionId"))
        b["sold_30d"]=t30 if t30 is not None else 0
        b["momentum_30_90"]=(round((b["sold_30d"])/b["sold_90d"],2) if b.get("sold_90d") else None)
        fixes[f]=b
        print("[FIX] 30d %s %s -> %s"%(a["st"],a["name"],t30),flush=True)
    json.dump(fixes,open("out/straggler.json","w"))
    return page
StealthyFetcher.fetch("https://www.zillow.com/homes/",headless=True,page_action=act,timeout=300000)
print("STRAGGLER DONE",flush=True)
