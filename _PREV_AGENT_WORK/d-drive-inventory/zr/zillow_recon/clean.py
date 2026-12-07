import csv, re
from collections import Counter
R=list(csv.DictReader(open("out/MOTIVATED_LAND_FINAL.csv",encoding="utf-8")))
n0=len(R)
JUNK=re.compile(r"\b(HOA|HOMEOWNERS|ASSOCIATION|CITY OF|TOWN OF|COUNTY OF|COUNTY|STATE OF|DEPT|DEPARTMENT|CHURCH|MINISTR|NAZARENE|FOURSQUAR|SCHOOL|DISTRICT|USA|UNITED STATES|RAILROAD|WATER|UTILIT|AUTHORITY|MUNICIPAL|CONSERVAT|FEDERAL|COMMISSION|IRRIGATION|FANNIE|FREDDIE|NATIONAL MORTGAGE|HOME LOAN MORTGAGE|HOUSING)\b",re.I)
BUILDER=re.compile(r"\b(HORTON|LENNAR|PULTE|MERITAGE|TOLL|KB HOME|TAYLOR MORRISON|CENTURY COMMUNITIES|RICHMOND AMERICAN|DREES|MATTAMY|TRIPOINTE|TRI POINTE|BEAZER|ASHTON WOODS|MILLROSE|CONSTRUCTORS|HOMEBUILD|LAND HOLDINGS|LGI HOMES|MI HOMES|SMITH DOUGLAS|DREAM FINDERS)\b",re.I)
PLACEHOLDER=re.compile(r"SOURCE NOT AVAILABLE|NOT AVAILABLE FROM",re.I)
def num(x):
    try: return float(x)
    except: return None
oc=Counter((r["Owner"] or "").strip().upper() for r in R)
def keep(r):
    o=(r["Owner"] or "").strip()
    if not o: return False
    if PLACEHOLDER.search(o): return False
    if JUNK.search(o): return False
    if BUILDER.search(o): return False
    if oc[o.upper()]>20: return False           # institutional/builder portfolios
    la=num(r["Lot Acres"])
    if la is not None and la<0.1: return False   # slivers/common area
    return True
C=[r for r in R if keep(r)]
# recompute portfolio flag (parcels per owner in CLEANED set)
oc2=Counter((r["Owner"] or "").strip().upper() for r in C)
for r in C:
    r["Owner Parcels (this list)"]=oc2[(r["Owner"] or "").strip().upper()]
from collections import Counter as Ct
tiers=Ct(r["Tier"] for r in C)
print("BEFORE:",n0,"  AFTER:",len(C),"  removed:",n0-len(C))
print("clean tiers:",dict(tiers))
cols=["Tier","Motiv Score","Motivation (Source Signals)","County","State","Property Address","City","Zip","Owner","Owner Type","Owner Parcels (this list)","Owner Mailing","Est Value","Est Equity","Equity %","Yrs Owned","Lot Acres","Last Sold","Last Sold \$","Foreclosure Auction","Lat","Lng","Propwire ID"]
with open("out/MOTIVATED_LAND_CLEAN.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=cols,extrasaction="ignore"); w.writeheader()
    for r in C: w.writerow(r)
print("wrote MOTIVATED_LAND_CLEAN.csv")
# distress recount in clean set
dist=sum(1 for r in C if "TAX-DELINQUENT" in r["Motivation (Source Signals)"] or "PREFORECLOSURE" in r["Motivation (Source Signals)"])
print("distress in clean:",dist,"| unique owners:",len(oc2))
