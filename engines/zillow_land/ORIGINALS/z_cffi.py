import json, sys
from curl_cffi import requests

SQS = {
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
  "regionSelection":[{"regionId":53,"regionType":2}],"pagination":{}
}

url = "https://www.zillow.com/async-create-search-page-state"
payload = {"searchQueryState": SQS, "wants": {"cat1":["listResults","mapResults"],"cat2":["total"]}, "requestId": 2, "isDebugRequest": False}
headers = {
  "content-type":"application/json",
  "accept":"*/*",
  "origin":"https://www.zillow.com",
  "referer":"https://www.zillow.com/tn/sold/",
  "accept-language":"en-US,en;q=0.9",
}
for imp in ["chrome","chrome124","chrome131"]:
    try:
        r = requests.put(url, json=payload, headers=headers, impersonate=imp, timeout=30)
        body = r.text
        print(f"[{imp}] status={r.status_code} len={len(body)}")
        low = body[:200].lower()
        if r.status_code==200 and body.strip().startswith("{"):
            data = r.json()
            res = data.get("cat1",{}).get("searchResults",{})
            lr = res.get("listResults",[]); mr = res.get("mapResults",[])
            print(f"   listResults={len(lr)} mapResults={len(mr)} total={data.get('categoryTotals',{})}")
            open("/home/stanley/zillow_recon/out/cffi_%s.json"%imp,"w").write(body)
            print("   SAVED. sample:", json.dumps(lr[0], indent=2)[:400] if lr else "none")
            break
        else:
            print("   blocked/snippet:", low[:160].replace("\n"," "))
    except Exception as e:
        print(f"[{imp}] ERR {e}")
