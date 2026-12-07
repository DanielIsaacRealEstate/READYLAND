import json,sys
M={"Market":"fldyY5sO5GIlCpJ00","Tier":"fldLGeo39qbMgcOhp","State":"fldHF0F2Rqjfnmkym","County":"fldQkd92TZJvMmDIl",
"Sold 90d":"fldnKyVdk1sM7nHeJ","Sold 30d":"fldts8XTJ4WT7TeqW","Momentum":"fldfNabXyJojZGC7U","Opportunity":"fldDslGkl3HBS9SHX",
"Med Sold $":"fldageBprESJzwTnA","Med $/Acre":"fldBG9gTpdrvJcuSP","Med Lot (ac)":"fldnjfrJK1D2Y5hBE","% >10ac":"fld5N9aSAywv43ASR",
"% <1ac":"fldwWOQCpLlqOUz1O","Parcel Character":"fld0U6zNuzMaAyv2N","Data":"fld0kgtrTDqg3x0uL","Zillow":"fldcf2EXSBJVIKx5K","FIPS":"fldkguFos8n90wUx6"}
recs=json.load(open("out/crm_records.json"))
mapped=[{"fields":{M[k]:r[k] for k in M if r.get(k) not in (None,"")}} for r in recs]
i=int(sys.argv[1]); n=int(sys.argv[2]) if len(sys.argv)>2 else 50
print(json.dumps(mapped[i:i+n]))
