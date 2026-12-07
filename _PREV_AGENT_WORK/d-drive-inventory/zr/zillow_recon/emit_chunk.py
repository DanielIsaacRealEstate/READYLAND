import json,sys
M={"Market":"fldk6ukgDQyUTOJhZ","Tier":"fldqDVStIKDMKJAG7","State":"fldBTxpXsp4R1X2zI","County":"flds0ugUTUy5kK8Jz",
"Sold 90d":"fldyotN6IovmVSJnz","Sold 30d":"fldIIRCEx9cPtTXxf","Momentum":"fld7fghbPEPZJXOmi","Opportunity":"fldWKJR6y5Hi48fQs",
"Med Sold $":"fld2pMq9fOOHnttei","Med $/Acre":"fldDWpGvKpWjVlZJ3","Med Lot (ac)":"fldkJMkpXQnH4TRRn","% >10ac":"fldQl4kMySnPNf1Ag",
"% <1ac":"fldB6lNZKgVSAdPyJ","Parcel Character":"fldGoXDAFKIEjS20p","Data":"fldKKVYOUGJnYv5UW","Zillow":"fldUUnum0zNUxKk2a","FIPS":"fldwo6oeM74Ou5VdB"}
recs=json.load(open("out/crm_records.json"))
mapped=[]
for r in recs:
    f={}
    for k,fid in M.items():
        v=r.get(k)
        if v is None or v=="": continue
        f[fid]=v
    mapped.append({"fields":f})
i=int(sys.argv[1]); n=int(sys.argv[2]) if len(sys.argv)>2 else 50
print(json.dumps(mapped[i:i+n]))
