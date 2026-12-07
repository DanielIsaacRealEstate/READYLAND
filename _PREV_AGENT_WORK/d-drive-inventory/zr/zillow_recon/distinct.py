import sys, json
from curl_cffi import requests
url=sys.argv[1].rstrip("/")+"/query"
field=sys.argv[2]
p={"where":"1=1","groupByFieldsForStatistics":field,
   "outStatistics":json.dumps([{"statisticType":"count","onStatisticField":field if False else "OBJECTID","outStatisticFieldName":"c"}]),
   "f":"json","orderByFields":"c DESC"}
try:
    r=requests.get(url,params=p,impersonate="chrome",timeout=60); j=r.json()
    if "error" in j: print("ERR",j["error"].get("message")); sys.exit()
    for f in j.get("features",[])[:35]:
        a=f["attributes"]; print(a.get(field),"|",a.get("c"))
except Exception as e: print("EXC",e)
