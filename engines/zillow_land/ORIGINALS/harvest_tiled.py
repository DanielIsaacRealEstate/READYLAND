import json, time, csv, datetime
from curl_cffi import requests

NORTH,SOUTH,EAST,WEST = 37.02206262402391,33.890699915590524,-82.45198767187499,-85.97859899999999
URL="https://www.zillow.com/async-create-search-page-state"
H={"content-type":"application/json","accept":"*/*","origin":"https://www.zillow.com",
   "referer":"https://www.zillow.com/tn/sold/","accept-language":"en-US,en;q=0.9"}
FS={
  "sort":{"value":"pricea"},
  "fsba":{"value":False},"fsbo":{"value":False},"nc":{"value":False},"lsact":{"value":False},
  "cmsn":{"value":False},"lscmsn":{"value":False},"lszp":{"value":False},"auc":{"value":False},
  "fore":{"value":False},"rs":{"value":True},
  "price":{"min":100000,"max":500000},
  "sf":{"value":False},"tow":{"value":False},"mf":{"value":False},"con":{"value":False},
  "apa":{"value":False},"manu":{"value":False},"apco":{"value":False},"doz":{"value":"90"}
}

def fetch(bounds,page,tries=4):
    sqs={"isMapVisible":True,"mapBounds":bounds,"filterState":FS,"isListVisible":True,
         "mapZoom":9,"usersSearchTerm":"TN","pagination":{"currentPage":page}}
    payload={"searchQueryState":sqs,"wants":{"cat1":["listResults","mapResults"],"cat2":["total"]},
             "requestId":page+1,"isDebugRequest":False}
    back=5
    for t in range(tries):
        r=requests.put(URL,json=payload,headers=H,impersonate="chrome",timeout=30)
        if r.status_code==200: return r.json()
        if r.status_code==429:
            print(f"    429, backoff {back}s"); time.sleep(back); back*=2; continue
        print(f"    HTTP {r.status_code}"); return None
    return None

# 4x4 grid = 16 tiles, each well under the 820 cap
seen={}
ROWS,COLS=4,4
for i in range(ROWS):
    for j in range(COLS):
        b={"north":NORTH-(NORTH-SOUTH)*i/ROWS,"south":NORTH-(NORTH-SOUTH)*(i+1)/ROWS,
           "west":WEST+(EAST-WEST)*j/COLS,"east":WEST+(EAST-WEST)*(j+1)/COLS}
        page=1; tile_total=None
        while True:
            d=fetch(b,page)
            if not d: break
            sr=d.get("cat1",{}).get("searchResults",{})
            lr=sr.get("listResults",[])
            if tile_total is None:
                tile_total=d.get("cat1",{}).get("totalResultCount")
                for m in sr.get("mapResults",[]):
                    z=m.get("zpid")
                    if z and z not in seen: seen[z]=m
            new=sum(1 for it in lr if it.get("zpid") and it["zpid"] not in seen)
            for it in lr:
                z=it.get("zpid")
                if z and z not in seen: seen[z]=it
            if len(lr)==0 or (tile_total and page*41>=tile_total): break
            page+=1
            if page>20: break
            time.sleep(2.2)
        print(f"tile[{i},{j}] total={tile_total} seen_now={len(seen)}")
        time.sleep(1.5)

def row(z,it):
    hi=it.get("hdpData",{}).get("homeInfo",{}) or {}
    ds=hi.get("dateSold"); dss=""
    if ds:
        try: dss=datetime.datetime.fromtimestamp(ds/1000,datetime.UTC).strftime("%Y-%m-%d")
        except: pass
    du=it.get("detailUrl") or ""
    if du.startswith("/"): du="https://www.zillow.com"+du
    return {"zpid":z,"address":it.get("address") or hi.get("streetAddress"),
      "city":hi.get("city"),"state":hi.get("state"),"zip":hi.get("zipcode"),
      "soldPrice":hi.get("price") or it.get("unformattedPrice"),"dateSold":dss,
      "zestimate":hi.get("zestimate"),"rentZestimate":hi.get("rentZestimate"),
      "taxAssessedValue":hi.get("taxAssessedValue"),"baths":hi.get("bathrooms"),
      "livingArea":hi.get("livingArea"),"homeType":hi.get("homeType"),
      "lotAreaValue":hi.get("lotAreaValue"),"lotAreaUnit":hi.get("lotAreaUnit"),
      "daysOnZillow":hi.get("daysOnZillow"),"isNonOwnerOccupied":hi.get("isNonOwnerOccupied"),
      "isPreforeclosureAuction":hi.get("isPreforeclosureAuction"),"isZillowOwned":hi.get("isZillowOwned"),
      "lat":hi.get("latitude"),"lng":hi.get("longitude"),"detailUrl":du}

rows=[row(z,it) for z,it in seen.items()]
cols=list(rows[0].keys())
with open("out/tn_sold_full.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(rows)
print(f"\nDONE tiled: {len(rows)} unique -> out/tn_sold_full.csv")
