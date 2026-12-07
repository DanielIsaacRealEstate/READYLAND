#!/usr/bin/env python3
"""Fix red-team defects: (1) giant counties clipped by bbox -> adaptive growing box + polygon clip;
(2) failed-autocomplete counties -> retry. Overwrites their passB records by fips."""
import json, time, math
from scrapling.fetchers import StealthyFetcher
from land_harvest import land_fs, autocomplete

JS='async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),credentials:"include"});return {status:r.status, body: await r.text()};}'
def parse(b):
    try: d=json.loads(b)
    except: return None,[]
    return d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount"), d.get("cat1",{}).get("searchResults",{}).get("listResults",[])
def box(lat,lng,half):
    hl=half/max(math.cos(math.radians(lat)),0.3)
    return {"north":lat+half,"south":lat-half,"east":lng+hl,"west":lng-hl}
def bcount(page,bb,doz,region,wl=False):
    sqs={"isMapVisible":True,"mapBounds":bb,"filterState":land_fs(doz),"isListVisible":True,"mapZoom":8}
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

A={json.loads(l)["fips"]:json.loads(l) for l in open("out/passA.jsonl")}
B={json.loads(l)["fips"]:json.loads(l) for l in open("out/passB.jsonl")}
giants=[r for r in A.values() if r["sqmi"]>6000]
ridnone=[B[f] for f in B if not B[f].get("regionId")]
# targets: giants (by fips) + ridnone (by fips), dedup
targets={r["fips"]:r for r in giants}
for r in ridnone: targets.setdefault(r["fips"], A[r["fips"]])
print("fixing",len(targets),"counties (giants+failed-autocomplete)",flush=True)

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
    med=lambda x:(sorted(x)[len(x)//2] if x else None)
    pct=lambda x,fn:(round(100*sum(1 for v in x if fn(v))/len(x)) if x else None)
    return dict(median_lot_acres=round(med(lots),2) if lots else None,min_lot_acres=round(min(lots),2) if lots else None,
        max_lot_acres=round(max(lots),1) if lots else None,median_sold_price=med(prices),
        min_sold_price=min(prices) if prices else None,max_sold_price=max(prices) if prices else None,
        median_price_per_acre=round(med(ppa)) if ppa else None,pct_lots_under_1ac=pct(lots,lambda v:v<1),
        pct_lots_over_10ac=pct(lots,lambda v:v>=10),sample_n=len(lr))

def act(page):
    fixed={}
    for c in sorted(targets.values(),key=lambda r:-r["sqmi"]):
        rid,_=autocomplete(c["name"],c["st"])
        region=[{"regionId":rid,"regionType":4}] if rid else None
        # adaptive: grow box, take max non-zero (regionSelection clips to polygon)
        best90=0;best_lr=[];best30=0
        for half in [0.6,1.0,1.5,2.0,2.6]:
            bb=box(c["lat"],c["lng"],half)
            t90,lr=bcount(page,bb,90,region,wl=True); page.wait_for_timeout(300)
            if t90 and t90>best90: best90=t90; best_lr=lr
        # 30d at a containing box (use 2.0 half)
        t30,_=bcount(page,box(c["lat"],c["lng"],2.0),30,region); page.wait_for_timeout(300)
        best30=t30 or 0
        rec={"st":c["st"],"fips":c["fips"],"name":c["name"],"sqmi":c["sqmi"],"lat":c["lat"],"lng":c["lng"],
             "regionId":rid,"bbox_90d":A[c["fips"]].get("bbox_90d"),"sold_90d":best90 or None,"sold_30d":best30 or None,
             "momentum_30_90":(round(best30/best90,2) if best90 else None),"fixed":True}
        rec.update(stats(best_lr))
        fixed[c["fips"]]=rec
        print("[FIX] {} {} sold90={} (was {}) rid={}".format(c["st"],c["name"],best90,B.get(c["fips"],{}).get("sold_90d"),rid),flush=True)
    json.dump(fixed,open("out/fixed.json","w"))
    return page
StealthyFetcher.fetch("https://www.zillow.com/homes/", headless=True, page_action=act, timeout=1800000)
print("FIX PASS DONE",flush=True)
