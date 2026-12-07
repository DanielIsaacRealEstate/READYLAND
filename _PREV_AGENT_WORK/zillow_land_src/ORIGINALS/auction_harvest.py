import json, re, csv, os, sys
sys.path.insert(0,"/home/stanley/Wholesale Real Estate/Stage 1 - LEAD GENERATION/A_NATIONWIDE/auction_com")
import auction_seek as S
from auction import flatten
from collections import defaultdict, Counter

crm=json.load(open("/home/stanley/zillow_recon/out/crm_records.json"))[:50]
def norm(c): return re.sub(r"\s+county$","",c.strip().lower()).replace(".","").strip()
# state -> set(normalized county), and map back to display county+state
targets=defaultdict(set); disp={}
for r in crm:
    st=r["State"].upper(); cty=norm(r["County"])
    targets[st].add(cty); disp[(st,cty)]=(r["County"].replace(" County","").strip(),st)
print("states:",dict((k,len(v)) for k,v in targets.items()),flush=True)

STATUSES=["pending_scheduling","sale_pending","auction_in_progress","postponed"]
q=S._q(S.SEL_FC)
out=[]; per=Counter(); statetot={}
for st,ctys in targets.items():
    base=S.seek_base({"state":st,"statuses":STATUSES})
    try:
        rows,total=S.seek_all(base,0,q,S.PAGE_FC,quiet=True)
    except Exception as e:
        print("ERR",st,str(e)[:80],flush=True); continue
    statetot[st]=total
    land=0
    for L in rows:
        pp=(L.get("primary_property") or {}).get("summary") or {}
        grp=(pp.get("structure_type_group") or "").upper()
        code=(pp.get("structure_type_code") or "").upper()
        if grp!="LAND" and "LAND" not in code: continue
        f=flatten(L)
        cty=norm(f.get("county") or "")
        if cty not in ctys: continue
        land+=1
        dc,_=disp.get((st,cty),(f.get("county"),st))
        motiv="FORECLOSURE" if f.get("trustee_sale") else "AUCTION"
        price=f.get("starting_bid") or f.get("current_bid") or f.get("est_value")
        lot=f.get("lot_size")
        out.append(["auction.com",dc,st,f.get("address"),f.get("city"),f.get("zip"),
                    "",price,motiv,lot,f.get("url"),f.get("lat"),f.get("lon")])
        per[(dc,st)]+=1
    print(f"{st}: idx_total={total} land_in_targets={land}",flush=True)

OUT="/home/stanley/zillow_recon/out/src_auction.csv"
with open(OUT,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh)
    w.writerow(["source","county","state","address","city","zip","owner","price","motivation","lot_acres","url","lat","lng"])
    w.writerows(out)
print("WROTE",OUT,"rows=",len(out),flush=True)
print("counties w/ land:",len(per),flush=True)
for (dc,st),n in per.most_common(20): print(f"  {dc}, {st}: {n}",flush=True)
