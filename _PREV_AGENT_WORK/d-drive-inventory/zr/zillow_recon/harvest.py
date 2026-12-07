import json, time, csv, sys
from curl_cffi import requests

BASE_SQS = {
  "isMapVisible": True,
  "mapBounds": {"north":37.02206262402391,"south":33.890699915590524,"east":-82.45198767187499,"west":-85.97859899999999},
  "filterState": {
    "sort":{"value":"pricea"},
    "fsba":{"value":False},"fsbo":{"value":False},"nc":{"value":False},"lsact":{"value":False},
    "cmsn":{"value":False},"lscmsn":{"value":False},"lszp":{"value":False},"auc":{"value":False},
    "fore":{"value":False},"rs":{"value":True},
    "price":{"min":100000,"max":500000},
    "sf":{"value":False},"tow":{"value":False},"mf":{"value":False},"con":{"value":False},
    "apa":{"value":False},"manu":{"value":False},"apco":{"value":False},"doz":{"value":"90"}
  },
  "isListVisible": True,"mapZoom":8,"usersSearchTerm":"TN",
  "regionSelection":[{"regionId":53,"regionType":2}]
}
URL="https://www.zillow.com/async-create-search-page-state"
H={"content-type":"application/json","accept":"*/*","origin":"https://www.zillow.com",
   "referer":"https://www.zillow.com/tn/sold/","accept-language":"en-US,en;q=0.9"}

def fetch(page):
    sqs=json.loads(json.dumps(BASE_SQS)); sqs["pagination"]={"currentPage":page}
    payload={"searchQueryState":sqs,"wants":{"cat1":["listResults","mapResults"],"cat2":["total"]},"requestId":page+1,"isDebugRequest":False}
    r=requests.put(URL,json=payload,headers=H,impersonate="chrome",timeout=30)
    return r

seen={}
page=1
total=None
while True:
    r=fetch(page)
    if r.status_code!=200:
        print(f"page {page}: HTTP {r.status_code} — stop"); break
    d=r.json()
    sr=d.get("cat1",{}).get("searchResults",{})
    lr=sr.get("listResults",[])
    if total is None:
        total=d.get("cat1",{}).get("totalResultCount") or d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount")
        # also seed mapResults (up to 500) for coverage
        for m in sr.get("mapResults",[]):
            z=m.get("zpid")
            if z and z not in seen: seen[z]=m
    new=0
    for it in lr:
        z=it.get("zpid")
        if z and z not in seen: seen[z]=it; new+=1
    print(f"page {page}: list={len(lr)} new={new} total_seen={len(seen)} (reported total={total})")
    if len(lr)==0: break
    page+=1
    if page>30: print("hit page cap 30"); break
    time.sleep(1.2)

# flatten to rows
rows=[]
for z,it in seen.items():
    hi=it.get("hdpData",{}).get("homeInfo",{}) or {}
    ds=hi.get("dateSold")
    import datetime
    dss=""
    if ds:
        try: dss=datetime.datetime.utcfromtimestamp(ds/1000).strftime("%Y-%m-%d")
        except: pass
    rows.append({
      "zpid":z,
      "address":it.get("address") or hi.get("streetAddress"),
      "city":hi.get("city"),"state":hi.get("state"),"zip":hi.get("zipcode"),
      "soldPrice":hi.get("price") or it.get("unformattedPrice"),
      "dateSold":dss,
      "zestimate":hi.get("zestimate"),
      "rentZestimate":hi.get("rentZestimate"),
      "taxAssessedValue":hi.get("taxAssessedValue"),
      "beds":it.get("beds"),"baths":hi.get("bathrooms"),
      "livingArea":hi.get("livingArea"),
      "homeType":hi.get("homeType"),
      "lotAreaValue":hi.get("lotAreaValue"),"lotAreaUnit":hi.get("lotAreaUnit"),
      "daysOnZillow":hi.get("daysOnZillow"),
      "isNonOwnerOccupied":hi.get("isNonOwnerOccupied"),
      "isPreforeclosureAuction":hi.get("isPreforeclosureAuction"),
      "isZillowOwned":hi.get("isZillowOwned"),
      "lat":hi.get("latitude"),"lng":hi.get("longitude"),
      "detailUrl":it.get("detailUrl"),
    })
cols=list(rows[0].keys())
with open("out/tn_sold.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=cols); w.writeheader()
    for r_ in rows: w.writerow(r_)
print(f"\nDONE: {len(rows)} rows -> out/tn_sold.csv  (reported total {total})")
