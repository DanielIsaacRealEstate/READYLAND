#!/usr/bin/env python3
"""Browser finisher: camoufox passes PerimeterX, in-page fetch() hits the API. Resumes from checkpoints."""
import json, time, os
from scrapling.fetchers import StealthyFetcher
from land_harvest import (CKPT_A, CKPT_B, CUTOFF, land_fs, bbox, load_counties, done_keys, autocomplete)

JS_COUNT = 'async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),credentials:"include"});return {status:r.status, body: await r.text()};}'

def parse(body):
    try: d=json.loads(body)
    except: return None,[]
    return d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount"), d.get("cat1",{}).get("searchResults",{}).get("listResults",[])

def bcount(page, bb, doz, region=None, wants_list=False):
    sqs={"isMapVisible":True,"mapBounds":bb,"filterState":land_fs(doz),"isListVisible":True,"mapZoom":9}
    if region: sqs["regionSelection"]=region
    w=["total"]+(["listResults"] if wants_list else [])
    payload={"searchQueryState":sqs,"wants":{"cat1":w},"requestId":2}
    for _ in range(3):
        try: res=page.evaluate(JS_COUNT, payload)
        except Exception:
            try: page.goto("https://www.zillow.com/homes/", wait_until="domcontentloaded", timeout=60000)
            except Exception: pass
            time.sleep(2); continue
        if res.get("status")==200: return parse(res["body"])
        try: page.goto("https://www.zillow.com/homes/", wait_until="domcontentloaded", timeout=60000)
        except Exception: pass
        time.sleep(2)
    return None,[]

COUNTIES=load_counties()

def passA_batch(limit=220):
    done=done_keys(CKPT_A,"fips")
    todo=[c for c in COUNTIES if c["fips"] not in done][:limit]
    if not todo: return 0
    def act(page):
        f=open(CKPT_A,"a")
        for i,c in enumerate(todo):
            tot,_=bcount(page, bbox(c["lat"],c["lng"],c["sqmi"]), 90)
            f.write(json.dumps({**c,"bbox_90d":tot})+"\n"); f.flush()
            if i%25==0: print("[A] "+str(i)+"/"+str(len(todo))+" "+c["st"]+" "+c["name"]+" bbox90="+str(tot),flush=True)
            page.wait_for_timeout(500)
        f.close(); return page
    StealthyFetcher.fetch("https://www.zillow.com/homes/", headless=True, page_action=act, timeout=900000)
    return len(todo)

def passB_batch(limit=80):
    a={json.loads(l)["fips"]:json.loads(l) for l in open(CKPT_A)}
    cands=sorted([r for r in a.values() if (r.get("bbox_90d") or 0)>=CUTOFF], key=lambda r:-(r.get("bbox_90d") or 0))
    done=done_keys(CKPT_B,"fips")
    todo=[c for c in cands if c["fips"] not in done][:limit]
    if not todo: return 0
    def act(page):
        f=open(CKPT_B,"a")
        for i,c in enumerate(todo):
            bb=bbox(c["lat"],c["lng"],c["sqmi"])
            rid,_=autocomplete(c["name"],c["st"])
            region=[{"regionId":rid,"regionType":4}] if rid else None
            t90,lr=bcount(page,bb,90,region,wants_list=True); page.wait_for_timeout(400)
            t30,_=bcount(page,bb,30,region); page.wait_for_timeout(400)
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
            rec={"st":c["st"],"fips":c["fips"],"name":c["name"],"sqmi":c["sqmi"],"lat":c["lat"],"lng":c["lng"],
                 "regionId":rid,"bbox_90d":c.get("bbox_90d"),"sold_90d":t90,"sold_30d":t30,
                 "momentum_30_90":(round((t30 or 0)/t90,2) if t90 else None),
                 "median_lot_acres":round(med(lots),2) if lots else None,"min_lot_acres":round(min(lots),2) if lots else None,
                 "max_lot_acres":round(max(lots),1) if lots else None,"median_sold_price":med(prices),
                 "min_sold_price":min(prices) if prices else None,"max_sold_price":max(prices) if prices else None,
                 "median_price_per_acre":round(med(ppa)) if ppa else None,
                 "pct_lots_under_1ac":pct(lots,lambda v:v<1),"pct_lots_over_10ac":pct(lots,lambda v:v>=10),"sample_n":len(lr)}
            f.write(json.dumps(rec)+"\n"); f.flush()
            print("[B] "+str(i+1)+"/"+str(len(todo))+" "+c["st"]+" "+c["name"]+" 90d="+str(t90)+" 30d="+str(t30),flush=True)
        f.close(); return page
    StealthyFetcher.fetch("https://www.zillow.com/homes/", headless=True, page_action=act, timeout=1200000)
    return len(todo)

if __name__=="__main__":
    print("PASS A via browser...",flush=True)
    while passA_batch(): pass
    print("PASS A done. PASS B via browser...",flush=True)
    while passB_batch(): pass
    print("building report...",flush=True)
    os.system("python3 build_report.py > out/build.log 2>&1")
    open("out/REPORT_DONE.flag","w").write("done")
    print("REPORT DONE",flush=True)
