import zipfile,os
z=zipfile.ZipFile('READYLAND.zip','w',zipfile.ZIP_DEFLATED)
for d,_,fs in os.walk('READYLAND'):
    if '__pycache__' in d: continue
    for f in fs:
        if f=='config.json' and d=='READYLAND': continue
        if f.endswith('.example'): continue
        z.write(os.path.join(d,f))
z.close(); print(os.path.getsize('READYLAND.zip'))
