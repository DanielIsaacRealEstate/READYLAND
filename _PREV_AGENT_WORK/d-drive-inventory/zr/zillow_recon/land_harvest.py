#!/usr/bin/env python3
"""National vacant-land SOLD activity map — disclosure states only.
Pass A: bbox-only 90d land-sold count per county (UPPER BOUND on true count).
Pass B: bbox>=CUTOFF -> autocomplete regionId -> polygon-precise 90d+30d + rich lot/price stats."""
import json, time, math, os, sys, random
from curl_cffi import requests

EXCLUDE_STATES={"AK","ID","KS","LA","MS","MO","MT","NM","ND","TX","UT","WY","FL","PR","DC"}
GAZ="2023_Gaz_counties_national.txt"
CKPT_A="out/passA.jsonl"; CKPT_B="out/passB.jsonl"
CUTOFF=55; QUALIFY=70
BASE=float(os.environ.get("ZBASE","8"))
IMP=["chrome131","chrome124","chrome123","chrome116","chrome110","chrome99"]
URL="https://www.zillow.com/async-create-search-page-state"
H={"content-type":"application/json","accept":"*/*","origin":"https://www.zillow.com",
   "referer":"https://www.zillow.com/homes/","accept-language":"en-US,en;q=0.9"}

def land_fs(doz):
    return {"sort":{"value":"days"},"rs":{"value":True},"price":{"min":100000},"doz":{"value":str(doz)},
      "land":{"value":True},"sf":{"value":False},"con":{"value":False},"tow":{"value":False},
      "mf":{"value":False},"manu":{"value":False},"apco":{"value":False},"apa":{"value":False},
      "fsba":{"value":False},"fsbo":{"value":False},"nc":{"value":False},"cmsn":{"value":False},
      "auc":{"value":False},"fore":{"value":False}}

CALLS=[0]
def put(payload):
    back=7
    for _ in range(6):
        try: r=requests.put(URL,json=payload,headers=H,impersonate=IMP[CALLS[0]%len(IMP)],timeout=30)
        except Exception: time.sleep(back); back=min(back*2,120); continue
        CALLS[0]+=1
        if CALLS[0]%60==0: time.sleep(25)
        if r.status_code==200:
            try: return r.json()
            except: return None
        if r.status_code in (429,403,502,503): time.sleep(back); back=min(back*2,120); continue
        return {"_http":r.status_code}
    return {"_http":"retrycap"}

def bbox(lat,lng,sqmi):
    side_mi=math.sqrt(max(sqmi,1.0))
    half_lat=max(0.20,min((side_mi/69.0)/2*2.2,1.30))
    half_lng=half_lat/max(math.cos(math.radians(lat)),0.3)
    return {"north":lat+half_lat,"south":lat-half_lat,"east":lng+half_lng,"west":lng-half_lng}

def count(bb,doz,region=None,wants_list=False):
    sqs={"isMapVisible":True,"mapBounds":bb,"filterState":land_fs(doz),"isListVisible":True,"mapZoom":9}
    if region: sqs["regionSelection"]=region
    w=["total"]+(["listResults"] if wants_list else [])
    d=put({"searchQueryState":sqs,"wants":{"cat1":w},"requestId":2})
    if not d or "_http" in (d or {}): return (None,[],d)
    tot=d.get("categoryTotals",{}).get("cat1",{}).get("totalResultCount")
    lr=d.get("cat1",{}).get("searchResults",{}).get("listResults",[]) if wants_list else []
    return (tot,lr,None)

def autocomplete(name,st):
    back=5
    for _ in range(4):
        try: r=requests.get("https://www.zillowstatic.com/autocomplete/v3/suggestions",params={"q":name+", "+st},impersonate=IMP[CALLS[0]%len(IMP)],timeout=20)
        except Exception: time.sleep(back); back*=2; continue
        if r.status_code==200:
            for x in r.json().get("results",[]):
                md=x.get("metaData",{})
                if md.get("regionType")=="county" and md.get("regionId"): return md["regionId"],md.get("countyFIPS")
            return None,None
        time.sleep(back); back=min(back*2,60)
    return None,None

def load_counties():
    out=[]
    for i,line in enumerate(open(GAZ,encoding="latin-1")):
        if i==0: continue
        p=[c.strip() for c in line.split("\t")]
        if len(p)<10: continue
        st,geoid,_,name=p[0],p[1],p[2],p[3]
        if st in EXCLUDE_STATES or len(st)!=2: continue
        try: out.append({"st":st,"fips":geoid,"name":name,"sqmi":float(p[6]),"lat":float(p[8]),"lng":float(p[9])})
        except: pass
    return out

def done_keys(path,key):
    s=set()
    if os.path.exists(path):
        for l in open(path):
            try: s.add(json.loads(l)[key])
            except: pass
    return s

def pass_a(counties):
    done=done_keys(CKPT_A,"fips")
    todo=[c for c in counties if c["fips"] not in done]
    print("[A] "+str(len(done))+" done, "+str(len(todo))+" to go",flush=True)
    f=open(CKPT_A,"a")
    for i,c in enumerate(todo):
        tot,_,err=count(bbox(c["lat"],c["lng"],c["sqmi"]),90)
        f.write(json.dumps({**c,"bbox_90d":tot,"err":err})+"\n"); f.flush()
        if i%50==0: print("[A] "+str(i)+"/"+str(len(todo))+" "+c["st"]+" "+c["name"]+" bbox90="+str(tot)+" calls="+str(CALLS[0]),flush=True)
        time.sleep(BASE+random.random()*4)
    f.close()

def pass_b(counties):
    a={json.loads(l)["fips"]:json.loads(l) for l in open(CKPT_A)}
    cands=[a[c["fips"]] for c in counties if c["fips"] in a and (a[c["fips"]].get("bbox_90d") or 0)>=CUTOFF]
    cands.sort(key=lambda r:-(r.get("bbox_90d") or 0))
    done=done_keys(CKPT_B,"fips")
    todo=[c for c in cands if c["fips"] not in done]
    print("[B] "+str(len(cands))+" candidates (bbox>="+str(CUTOFF)+"), "+str(len(todo))+" to precise-pass",flush=True)
    f=open(CKPT_B,"a")
    for i,c in enumerate(todo):
        bb=bbox(c["lat"],c["lng"],c["sqmi"])
        rid,fip=autocomplete(c["name"],c["st"])
        region=[{"regionId":rid,"regionType":4}] if rid else None
        t90,lr,_=count(bb,90,region,wants_list=True); time.sleep(BASE*0.7+random.random()*3)
        t30,_,_=count(bb,30,region); time.sleep(BASE*0.7+random.random()*3)
        lots=[]; prices=[]; ppa=[]
        for it in lr:
            hi=it.get("hdpData",{}).get("homeInfo",{}) or {}
            u=hi.get("lotAreaUnit"); v=hi.get("lotAreaValue"); acres=None
            if v and u:
                acres=v if u=="acres" else (v/43560.0 if u in ("sqft","squareFeet") else None)
                if acres: lots.append(acres)
            pr=hi.get("price") or it.get("unformattedPrice")
            if pr: prices.append(pr)
            if acres and acres>0.05 and pr: ppa.append(pr/acres)
        def med(x):
            x=sorted(x); return x[len(x)//2] if x else None
        def pct(x,fn): return round(100*sum(1 for v in x if fn(v))/len(x)) if x else None
        mom=round((t30 or 0)/t90,2) if t90 else None
        rec={"st":c["st"],"fips":c["fips"],"name":c["name"],"sqmi":c["sqmi"],"lat":c["lat"],"lng":c["lng"],
             "regionId":rid,"bbox_90d":c.get("bbox_90d"),"sold_90d":t90,"sold_30d":t30,"momentum_30_90":mom,
             "median_lot_acres":round(med(lots),2) if lots else None,
             "min_lot_acres":round(min(lots),2) if lots else None,
             "max_lot_acres":round(max(lots),1) if lots else None,
             "median_sold_price":med(prices),"min_sold_price":min(prices) if prices else None,
             "max_sold_price":max(prices) if prices else None,
             "median_price_per_acre":round(med(ppa)) if ppa else None,
             "pct_lots_under_1ac":pct(lots,lambda v:v<1),"pct_lots_over_10ac":pct(lots,lambda v:v>=10),
             "sample_n":len(lr)}
        f.write(json.dumps(rec)+"\n"); f.flush()
        print("[B] "+str(i+1)+"/"+str(len(todo))+" "+c["st"]+" "+c["name"]+" 90d="+str(t90)+" 30d="+str(t30)+" mom="+str(mom)+" ppa="+str(rec["median_price_per_acre"]),flush=True)
    f.close()

if __name__=="__main__":
    counties=load_counties()
    print("in-scope counties: "+str(len(counties)),flush=True)
    phase=sys.argv[1] if len(sys.argv)>1 else "all"
    if phase in ("all","a"): pass_a(counties)
    if phase in ("all","b"): pass_b(counties)
    print("DONE phase "+phase,flush=True)
