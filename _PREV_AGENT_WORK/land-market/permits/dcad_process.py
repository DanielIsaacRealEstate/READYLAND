import pandas as pd, numpy as np, zipfile, sys
sys.path.insert(0,'.')
from fl_process import norm, cls
z=zipfile.ZipFile('raw/dcad/DCAD2027_CURRENT.zip')
ai=pd.read_csv(z.open('ACCOUNT_INFO.CSV'),dtype=str,usecols=['ACCOUNT_NUM','DIVISION_CD','OWNER_NAME1','OWNER_CITY','OWNER_STATE','PROPERTY_CITY','PROPERTY_ZIPCODE','LEGAL1','DEED_TXFR_DATE'])
ap=pd.read_csv(z.open('ACCOUNT_APPRL_YEAR.CSV'),dtype=str,usecols=['ACCOUNT_NUM','SPTD_CODE','PREV_MKT_VAL','CITY_JURIS_DESC'])
rd=pd.read_csv(z.open('RES_DETAIL.CSV'),dtype=str,usecols=['ACCOUNT_NUM','YR_BUILT','PCT_COMPLETE']).drop_duplicates('ACCOUNT_NUM')
d=ai[ai.DIVISION_CD=='RES'].merge(ap,on='ACCOUNT_NUM',how='left').merge(rd,on='ACCOUNT_NUM',how='left')
d['deed']=pd.to_datetime(d.DEED_TXFR_DATE,format='%m/%d/%Y',errors='coerce'); d['yb']=pd.to_numeric(d.YR_BUILT,errors='coerce')
d['vacant']=d.SPTD_CODE.fillna('').str.startswith('C1')
sel=d[((d.vacant)&(d.deed>='2025-06-01'))|(d.yb>=2025)].copy()
sel['owner']=sel.OWNER_NAME1.fillna('').map(norm); sel['owner']=sel.owner.str.replace(r'^D R HORTON.*','D R HORTON TEXAS LTD',regex=True)
sel['ocls']=sel.owner.map(cls); sel['zip']=sel.PROPERTY_ZIPCODE.str[:5]
sel.to_csv('raw/permits/dallas_dcad_newlots.csv',index=False)
b=sel[sel.ocls.isin(['national','entity','landbank/BTR'])]
g=b.groupby('owner').agg(vacant_lots_acquired_since_2025_06=('vacant','sum'),new_homes_2025plus_still_owned=('vacant',lambda s:(~s).sum()),zips=('zip',lambda s:', '.join(s.dropna().value_counts().index[:4])),cities=('PROPERTY_CITY',lambda s:', '.join(s.dropna().str.strip().value_counts().index[:3])))
g['activity']=g.iloc[:,0]+g.iloc[:,1]; g=g.sort_values('activity',ascending=False)
g['class']=[cls(n) for n in g.index]
g['tier']=np.where(g['class']=='national','NATIONAL',np.where(g['class']=='landbank/BTR','LANDBANK/BTR',np.where(g.activity>50,'LARGE LOCAL / DEVELOPER',np.where(g.activity>=5,'SMALL/MID (best buyer)','MICRO (<5)'))))
zz=sel.groupby('zip').agg(new_homes=('vacant',lambda s:(~s).sum()),vacant_lot_transfers=('vacant','sum'),city=('PROPERTY_CITY',lambda s:s.dropna().str.strip().mode().iat[0] if len(s.dropna()) else '')).assign(heat=lambda x:x.new_homes+x.vacant_lot_transfers).sort_values('heat',ascending=False)
g.to_csv('out/Dallas_dcad_builders.csv'); zz.to_csv('out/Dallas_dcad_zips.csv')
print(len(sel), sel.vacant.sum()); print(g.head(25).to_string()); print(zz.head(10))
