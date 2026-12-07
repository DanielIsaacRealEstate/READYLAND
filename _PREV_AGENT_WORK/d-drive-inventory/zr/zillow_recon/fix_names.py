#!/usr/bin/env python3
"""Fix the ~20 flagged counties: FIPS-validated autocomplete + browser recount; fallback bbox (never false 0)."""
import json, time, math
from curl_cffi import requests
from scrapling.fetchers import StealthyFetcher
from land_harvest import land_fs, bbox

A={json.loads(l)["fips"]:json.loads(l) for l in open("out/passA.jsonl")}
B={json.loads(l)["fips"]:json.loads(l) for l in open("out/passB.jsonl")}

# targets: precise==0 but bbox>=25 (namesake suspects) + rid-None active non-CT
targets=set()
for f,b in B.items():
    if b.get("regionId") and (b.get("sold_90d") or 0)==0 and (A[f].get("bbox_90d") or 0)>=25: targets.add(f)
    if not b.get("regionId") and (b.get("sold_90d") or 0)>0 and "Planning Region" not in A[f]["name"]: targets.add(f)
print("targets:",len(targets),flush=True)

def variants(name):
    base=name
    out=[base]
    out.append(base.replace(" County",""))
    out.append(base.replace(" city",""))
    # split camel: DeKalb->De Kalb, LaPorte->La Porte, LaSalle->La Salle, DeWitt->De Witt
    import re
    sp=re.sub(r'(?<=[a-z])(?=[A-Z])',' ',base.split(" County")[0])
    out.append(sp+" County"); out.append(sp)
    seen=[];[seen.append(x) for x in out if x not in seen]
    return seen

def val_ac(name,st,fips):
    for q in variants(name):
        try:
            r=requests.get("https://www.zillowstatic.com/autocomplete/v3/suggestions",params={"q":q+", "+st},impersonate="chrome131",timeout=15)
            if r.status_code==200:
                for x in r.json().get("results",[]):
                    md=x.get("metaData",{})
                    if md.get("regionId") and md.get("regionType") in ("county","city") and md.get("countyFIPS")==fips:
                        return md["regionId"], md["regionType"]
        except: pass
        time.sleep(0.2)
    return None,None

RT={"county":4,"city":6}
JS='async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),credentials:"include"});return {status:r.status, body:(await r.text())};}'
def parse(b):
    try: d=json.loads(b)
    except: return None,[]
    return d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount"), d.get("cat1",{}).get("searchResults",{}).get("listResults",[])

def stats(lr):
    lots=[];prices=[];ppa=[]
    for it in lr:
        hi=it.get("hdpData",{}).get("homeInfo",{}) or {}
        u=hi.get("lotAreaUnit");v=hi.get("lotAreaValue");acres=None
        if v and u:
            acres=v if u=="acres" else (v/43560.0 if u in ("sqft","squareFeet") else None)
            if acres: lots.append(acres)
        pr=hi.get("price") or it.get("unformattedPrice")
        if pr: prices.append(pr)
        if acres and acres>0.05 and pr: ppa.append(pr/acres)
    md=lambda x:(sorted(x)[len(x)//2] if x else None); pc=lambda x,fn:(round(100*sum(1 for v in x if fn(v))/len(x)) if x else None)
    return dict(median_lot_acres=round(md(lots),2) if lots else None,min_lot_acres=round(min(lots),2) if lots else None,
        max_lot_acres=round(max(lots),1) if lots else None,median_sold_price=md(prices),min_sold_price=min(prices) if prices else None,
        max_sold_price=max(prices) if prices else None,median_price_per_acre=round(md(ppa)) if ppa else None,
        pct_lots_under_1ac=pc(lots,lambda v:v<1),pct_lots_over_10ac=pc(lots,lambda v:v>=10),sample_n=len(lr))

def act(page):
    fixed={}
    for f in targets:
        c=A[f]; rid,rtype=val_ac(c["name"],c["st"],f)
        region=[{"regionId":rid,"regionType":RT.get(rtype,4)}] if rid else None
        def bc(doz,wl=False):
            sqs={"isMapVisible":True,"mapBounds":bbox(c["lat"],c["lng"],c["sqmi"]),"filterState":land_fs(doz),"isListVisible":True,"mapZoom":9}
            if region: sqs["regionSelection"]=region
            w=["total"]+(["listResults"] if wl else [])
            for _ in range(3):
                try: res=page.evaluate(JS,{"searchQueryState":sqs,"wants":{"cat1":w},"requestId":2})
                except Exception:
                    try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
                    except: pass
                    time.sleep(2); continue
                if res.get("status")==200: return parse(res["body"])
                try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
                except: pass
                time.sleep(2)
            return None,[]
        if rid:
            t90,lr=bc(90,True); page.wait_for_timeout(300); t30,_=bc(30); page.wait_for_timeout(300)
            q="precise"
        else:
            t90=A[f].get("bbox_90d"); t30=None; lr=[]; q="estimate"   # fallback to bbox, never false 0
        rec={"st":c["st"],"fips":f,"name":c["name"],"sqmi":c["sqmi"],"lat":c["lat"],"lng":c["lng"],
             "regionId":rid,"bbox_90d":A[f].get("bbox_90d"),"sold_90d":t90,"sold_30d":t30,
             "momentum_30_90":(round((t30 or 0)/t90,2) if t90 else None),"quality":q}
        rec.update(stats(lr))
        fixed[f]=rec
        print("[NAMEFIX] {} {} rid={} sold90={} (was {})".format(c["st"],c["name"],rid,t90,B.get(f,{}).get("sold_90d")),flush=True)
    json.dump(fixed,open("out/namefix.json","w"))
    return page
StealthyFetcher.fetch("https://www.zillow.com/homes/",headless=True,page_action=act,timeout=600000)
print("NAMEFIX DONE",flush=True)
