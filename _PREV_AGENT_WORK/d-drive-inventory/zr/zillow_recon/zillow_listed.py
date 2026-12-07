#!/usr/bin/env python3
# Harvest CURRENTLY FOR-SALE vacant land (Zillow) for a county, tiled to beat the ~820/query cap.
# camoufox browser passes PerimeterX; in-page fetch hits async-create-search-page-state.
# Output: <out>.jsonl  (one row per listed vacant parcel: address, lat, lng, zpid, price)
import json, sys, time
from scrapling.fetchers import StealthyFetcher

county = sys.argv[1]          # 'Lee' or 'Charlotte'
region_id = int(sys.argv[2])  # county regionId
out_path = sys.argv[3]
# county bbox
BB = json.loads(sys.argv[4])  # {"north":..,"south":..,"east":..,"west":..}
GRID = int(sys.argv[5]) if len(sys.argv) > 5 else 6

# FOR-SALE vacant-land filter (fsba+fsbo true, land true, all built types false, no sold)
def fs():
    return {"sort":{"value":"days"},"land":{"value":True},
      "sf":{"value":False},"con":{"value":False},"tow":{"value":False},"mf":{"value":False},
      "manu":{"value":False},"apco":{"value":False},"apa":{"value":False},
      "fsba":{"value":True},"fsbo":{"value":True},"nc":{"value":True},"cmsn":{"value":True},
      "auc":{"value":True},"fore":{"value":True},"rs":{"value":False}}

JS = 'async (p)=>{const r=await fetch("https://www.zillow.com/async-create-search-page-state",{method:"PUT",headers:{"content-type":"application/json"},body:JSON.stringify(p),credentials:"include"});return {status:r.status, body: await r.text()};}'

def tiles():
    n,s,e,w = BB["north"],BB["south"],BB["east"],BB["west"]
    dl=(n-s)/GRID; dw=(e-w)/GRID
    for i in range(GRID):
        for j in range(GRID):
            yield {"south":s+i*dl,"north":s+(i+1)*dl,"west":w+j*dw,"east":w+(j+1)*dw}

seen={}
def act(page):
    for ti,bb in enumerate(tiles()):
        for pg in range(1,4):  # up to 3 pages/tile
            sqs={"isMapVisible":True,"mapBounds":bb,"filterState":fs(),"isListVisible":True,"mapZoom":11,
                 "regionSelection":[{"regionId":region_id,"regionType":4}],"pagination":{"currentPage":pg}}
            payload={"searchQueryState":sqs,"wants":{"cat1":["total","listResults"]},"requestId":2}
            res=None
            for _ in range(3):
                try: res=page.evaluate(JS,payload);
                except Exception:
                    try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
                    except Exception: pass
                    time.sleep(2); continue
                if res.get("status")==200: break
                try: page.goto("https://www.zillow.com/homes/",wait_until="domcontentloaded",timeout=60000)
                except Exception: pass
                time.sleep(2)
            if not res or res.get("status")!=200: break
            try: d=json.loads(res["body"])
            except: break
            lr=d.get("cat1",{}).get("searchResults",{}).get("listResults",[])
            if not lr: break
            for it in lr:
                z=it.get("zpid");
                if not z or z in seen: continue
                hi=it.get("hdpData",{}).get("homeInfo",{}) or {}
                seen[z]={"zpid":z,"addr":it.get("address") or hi.get("streetAddress",""),
                         "zip":hi.get("zipcode",""),"lat":hi.get("latitude"),"lng":hi.get("longitude"),
                         "price":hi.get("price") or it.get("unformattedPrice"),"status":hi.get("homeStatus","")}
            page.wait_for_timeout(400)
        if ti%6==0: print(f"[{county}] tile {ti}/{GRID*GRID} listed so far={len(seen)}",flush=True)
    return page

StealthyFetcher.fetch("https://www.zillow.com/homes/", headless=True, page_action=act, timeout=1500000)
with open(out_path,"w") as f:
    for v in seen.values(): f.write(json.dumps(v)+"\n")
print(f"[{county}] TOTAL listed vacant parcels: {len(seen)} -> {out_path}",flush=True)
