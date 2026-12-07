import json, time
from curl_cffi import requests
from scrapling.fetchers import StealthyFetcher
from land_harvest import land_fs, bbox
EXTRA=[("Hartford County","CT"),("New Haven County","CT"),("Fairfield County","CT"),("Litchfield County","CT"),
       ("Middlesex County","CT"),("New London County","CT"),("Tolland County","CT"),("Windham County","CT"),
       ("Carson City","NV"),("DeWitt County","IL")]
def ac(name,st):
    for q in [name+", "+st, name.replace(" County","")+", "+st]:
        try:
            r=requests.get("https://www.zillowstatic.com/autocomplete/v3/suggestions",params={"q":q},impersonate="chrome131",timeout=15)
            if r.status_code==200:
                for x in r.json().get("results",[]):
                    md=x.get("metaData",{})
                    if md.get("regionId") and md.get("regionType") in ("county","city"):
                        return md["regionId"],md.get("regionType"),md.get("lat"),md.get("lng"),md.get("countyFIPS")
        except: pass
        time.sleep(0.2)
    return None,None,None,None,None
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
    res={}
    for name,st in EXTRA:
        rid,rtype,lat,lng,fips=ac(name,st)
        if not rid or lat is None:
            print("[CT] {} {} UNRESOLVED".format(st,name),flush=True); continue
        RT={"county":4,"city":6}
        def bc(doz,wl=False):
            sqs={"isMapVisible":True,"mapBounds":bbox(lat,lng,1500),"filterState":land_fs(doz),"isListVisible":True,"mapZoom":9,"regionSelection":[{"regionId":rid,"regionType":RT.get(rtype,4)}]}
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
        t90,lr=bc(90,True); page.wait_for_timeout(300); t30,_=bc(30); page.wait_for_timeout(300)
        key=fips or (st+"_"+name)
        rec={"st":st,"fips":key,"name":name,"sqmi":0,"lat":lat,"lng":lng,"regionId":rid,"bbox_90d":None,
             "sold_90d":t90,"sold_30d":t30,"momentum_30_90":(round((t30 or 0)/t90,2) if t90 else None),"quality":"precise"}
        rec.update(stats(lr))
        res[key]=rec
        print("[CT] {} {} rid={} sold90={}".format(st,name,rid,t90),flush=True)
    json.dump(res,open("out/ct_extra.json","w"))
    return page
StealthyFetcher.fetch("https://www.zillow.com/homes/",headless=True,page_action=act,timeout=600000)
print("CT FIX DONE",flush=True)
