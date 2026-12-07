#!/usr/bin/env python3
import sys, json
from curl_cffi import requests
url=sys.argv[1].rstrip("/")
r=requests.get(url+"?f=json",impersonate="chrome",timeout=40)
j=r.json()
if "error" in j: print("ERR",j["error"]); sys.exit()
print("NAME:",j.get("name"),"| type geomType:",j.get("geometryType"),"| maxRecordCount:",j.get("maxRecordCount"))
fs=j.get("fields",[])
if not fs and "layers" in j:
    print("LAYERS:",[(l["id"],l["name"]) for l in j["layers"]]); sys.exit()
for f in fs:
    print(" ",f["name"],"|",f.get("type","").replace("esriFieldType",""),"|",f.get("alias",""))
