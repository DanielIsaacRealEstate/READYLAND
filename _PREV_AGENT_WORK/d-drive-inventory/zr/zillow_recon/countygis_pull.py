#!/usr/bin/env python3
import json, csv, sys, time, re, datetime
from curl_cffi import requests

OUT="/home/stanley/zillow_recon/out/src_countygis.csv"
HEADER=["source","county","state","address","city","zip","owner","owner_mailing","apn",
        "acreage","land_use","lat","lng","last_sale_date","sale_price","total_value"]

def norm(s):
    if s is None: return ""
    s=str(s)
    if s.strip().lower() in ("none","null","<null>"): return ""
    return re.sub(r"\s+"," ",s).strip()

def joinf(a, fields, sep=" "):
    if not fields: return ""
    return sep.join([norm(a.get(f)) for f in fields if norm(a.get(f))])

def get(a, m, key, sep=" "):
    v=m.get(key)
    if not v: return ""
    if isinstance(v, list): return joinf(a, v, sep)
    return norm(a.get(v))

def epoch_to_date(v):
    try:
        return datetime.datetime.utcfromtimestamp(int(v)/1000).strftime("%Y-%m-%d")
    except Exception:
        return norm(v)

def saledate(a, m):
    f=m.get("sale_date")
    if not f: return ""
    v=a.get(f)
    if v in (None,""): return ""
    if isinstance(v,(int,float)) and abs(v)>10**10: return epoch_to_date(v)
    return norm(v)

def numval(a, m, key):
    f=m.get(key)
    if not f: return ""
    v=a.get(f)
    if v in (None,""): return ""
    if isinstance(v,float) and v==int(v): return str(int(v))
    return norm(v)

def centroid(geom):
    if not geom: return "",""
    if "x" in geom: return geom.get("y",""),geom.get("x","")
    rings=geom.get("rings")
    if rings and rings[0]:
        xs=[p[0] for p in rings[0]]; ys=[p[1] for p in rings[0]]
        return sum(ys)/len(ys), sum(xs)/len(xs)
    return "",""

def keyaddr(s):
    return re.sub(r"[^A-Z0-9]","",s.upper())[:16]

def pull(cfg, rows, seen, maxrows=6000, absentee_only=True):
    base=cfg["url"].rstrip("/")+"/query"
    m=cfg["map"]; county=cfg["county"]; state=cfg["state"]
    fields=cfg.get("outFields","*")
    offset=0; total=0; kept=0
    geom_needed = not (m.get("lat") and m.get("lng"))
    while True:
        p={"where":cfg["where"],"outFields":fields,"f":"json",
           "resultOffset":offset,"resultRecordCount":cfg.get("page",1000),
           "returnGeometry":"true" if geom_needed else "false","outSR":4326}
        if cfg.get("extra"): p.update(cfg["extra"])
        try:
            j=requests.get(base,params=p,impersonate="chrome",timeout=90).json()
        except Exception as e:
            print(f"  [{county}] ERR offset {offset}: {e}"); break
        if "error" in j:
            print(f"  [{county}] svc error: {j[error].get(message)}"); break
        feats=j.get("features",[])
        if not feats: break
        for f in feats:
            a=f["attributes"]
            situs=get(a,m,"address"); city=get(a,m,"city"); zp=get(a,m,"zip")
            owner=get(a,m,"owner")
            mail=get(a,m,"owner_mailing",", ")
            extra=[get(a,m,"mail_city"),get(a,m,"mail_state"),get(a,m,"mail_zip")]
            extra=[x for x in extra if x]
            mailfull=", ".join([x for x in [mail]+extra if x])
            absentee=True
            if situs and mail:
                absentee = keyaddr(situs)!=keyaddr(mail)
            elif city and get(a,m,"mail_city"):
                absentee = city.upper()!=get(a,m,"mail_city").upper()
            if absentee_only and situs and not absentee:
                continue
            apn=get(a,m,"apn")
            if apn:
                if (county,apn) in seen: continue
                seen.add((county,apn))
            if m.get("lat") and m.get("lng") and norm(a.get(m["lat"])):
                lat=a.get(m["lat"]); lng=a.get(m["lng"])
            else:
                lat,lng=centroid(f.get("geometry"))
            rows.append({"source":f"COUNTY-GIS:{county}","county":county,"state":state,
                "address":situs,"city":city,"zip":zp,"owner":owner,"owner_mailing":mailfull,
                "apn":apn,"acreage":get(a,m,"acreage"),"land_use":get(a,m,"land_use"),
                "lat":lat,"lng":lng,
                "last_sale_date":saledate(a,m),"sale_price":numval(a,m,"sale_price"),
                "total_value":numval(a,m,"total_value")})
            kept+=1
        total+=len(feats); offset+=len(feats)
        if len(feats)<cfg.get("page",1000): break
        if kept>=maxrows: break
        time.sleep(0.15)
    print(f"  [{county}] scanned {total}, kept {kept}")
    return kept
