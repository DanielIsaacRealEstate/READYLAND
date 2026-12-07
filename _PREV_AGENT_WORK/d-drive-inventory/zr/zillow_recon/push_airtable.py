import json, os, time, urllib.request
BASE="app8M2iK7PhW8lha4"; TABLE="tblOLmEgkTAf4gQ13"
PAT=os.environ.get("AIRTABLE_PAT","")
assert PAT.startswith("pat"), "no PAT"
M={"Market":"fldk6ukgDQyUTOJhZ","Tier":"fldqDVStIKDMKJAG7","State":"fldBTxpXsp4R1X2zI","County":"flds0ugUTUy5kK8Jz",
"Sold 90d":"fldyotN6IovmVSJnz","Sold 30d":"fldIIRCEx9cPtTXxf","Momentum":"fld7fghbPEPZJXOmi","Opportunity":"fldWKJR6y5Hi48fQs",
"Med Sold $":"fld2pMq9fOOHnttei","Med $/Acre":"fldDWpGvKpWjVlZJ3","Med Lot (ac)":"fldkJMkpXQnH4TRRn","% >10ac":"fldQl4kMySnPNf1Ag",
"% <1ac":"fldB6lNZKgVSAdPyJ","Parcel Character":"fldGoXDAFKIEjS20p","Data":"fldKKVYOUGJnYv5UW","Zillow":"fldUUnum0zNUxKk2a","FIPS":"fldwo6oeM74Ou5VdB"}
recs=json.load(open("out/crm_records.json"))[50:]  # first 50 already pushed via MCP
mapped=[]
for r in recs:
    f={M[k]:r[k] for k in M if r.get(k) not in (None,"")}
    mapped.append({"fields":f})
url=f"https://api.airtable.com/v0/{BASE}/{TABLE}"
hdr={"Authorization":"Bearer "+PAT,"Content-Type":"application/json"}
ok=0
for i in range(0,len(mapped),10):
    batch={"records":mapped[i:i+10],"typecast":True}
    req=urllib.request.Request(url,data=json.dumps(batch).encode(),headers=hdr,method="POST")
    try:
        resp=urllib.request.urlopen(req,timeout=30); d=json.loads(resp.read()); ok+=len(d.get("records",[]))
    except urllib.error.HTTPError as e:
        print("HTTP",e.code,e.read()[:200].decode()); break
    time.sleep(0.3)
print(f"pushed {ok}/{len(mapped)} remaining records (total in table now = {50+ok})")
