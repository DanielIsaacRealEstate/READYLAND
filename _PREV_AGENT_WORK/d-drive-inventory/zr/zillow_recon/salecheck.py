import sys
from curl_cffi import requests
KW=["SALE","DEED","DATE","VAL","PRICE","APPR","MARKET","ASSESS","FCV","STAMP","RECORD","YEAR","YRB","JV","OWNDATE","DOS"]
j=requests.get(sys.argv[1]+"?f=json",impersonate="chrome",timeout=25).json()
for f in j.get("fields",[]):
    n=f["name"]; t=f.get("type","").replace("esriFieldType","")
    if any(k in n.upper() for k in KW):
        print("  ",n,"|",t)
