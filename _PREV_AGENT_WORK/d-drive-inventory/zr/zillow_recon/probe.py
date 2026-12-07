from curl_cffi import requests
H={"content-type":"application/json","accept":"*/*","origin":"https://www.zillow.com","referer":"https://www.zillow.com/homes/","accept-language":"en-US,en;q=0.9"}
bb={"north":36.4,"south":35.9,"east":-86.5,"west":-87.1}
fs={"sort":{"value":"days"},"rs":{"value":True},"price":{"min":100000},"doz":{"value":"90"},"land":{"value":True},"sf":{"value":False},"con":{"value":False},"tow":{"value":False},"mf":{"value":False},"manu":{"value":False},"apco":{"value":False},"apa":{"value":False},"fsba":{"value":False},"fsbo":{"value":False},"nc":{"value":False},"cmsn":{"value":False},"auc":{"value":False},"fore":{"value":False}}
p={"searchQueryState":{"isMapVisible":True,"mapBounds":bb,"filterState":fs,"isListVisible":True,"mapZoom":9},"wants":{"cat1":["total"]},"requestId":2}
try:
    r=requests.put("https://www.zillow.com/async-create-search-page-state",json=p,headers=H,impersonate="chrome131",timeout=25)
    print(r.status_code)
except Exception:
    print("ERR")
