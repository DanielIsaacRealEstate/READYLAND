import pandas as pd, numpy as np, zipfile, re, json, sys
sys.path.insert(0,'.')
from fl_process import norm, cls
# ---- Cape Coral permits (City of Cape Coral EnerGov feed) ----
d=pd.read_csv('raw/permits/capecoral_sfr.csv',dtype={'Strap':str,'MAIN_SITE_Zip':str})
d=d[d.STATUS!='Void']
d['APPLYDATE']=pd.to_datetime(d.APPLYDATE,unit='ms'); d['ym']=d.APPLYDATE.dt.strftime('%Y-%m')
d['zip']=d.MAIN_SITE_Zip.str[:5]
sf=zipfile.ZipFile('raw/fldor/SDF_Lee_46.zip'); sdf=pd.read_csv(sf.open(sf.namelist()[0]),dtype=str)
sdf['SALE_PRC']=pd.to_numeric(sdf.SALE_PRC,errors='coerce')
key=sdf.CLERK_NO.fillna(''); sdf['n']=key.map(key.value_counts()); sdf.loc[key=='','n']=1; sdf['per']=sdf.SALE_PRC/sdf.n
vs=sdf[(sdf.VI_CD=='V')&(sdf.per>=5000)].sort_values(['SALE_YR','SALE_MO']).drop_duplicates('PARCEL_ID',keep='last')[['PARCEL_ID','per','SALE_YR','SALE_MO','QUAL_CD']]
zf=zipfile.ZipFile('raw/fldor/NAL_Lee_46.zip'); nal=pd.read_csv(zf.open(zf.namelist()[0]),dtype=str,usecols=['PARCEL_ID','LND_SQFOOT','SALE_PRC1','SALE_YR1','VI_CD1','SALE_PRC2','SALE_YR2','VI_CD2'])
d=d.merge(vs,left_on='Strap',right_on='PARCEL_ID',how='left').merge(nal,left_on='Strap',right_on='PARCEL_ID',how='left',suffixes=('','_nal'))
# fallback: NAL sale1/sale2 marked vacant
for i in ['1','2']:
    m=d.per.isna()&(d['VI_CD'+i]=='V')&(pd.to_numeric(d['SALE_PRC'+i],errors='coerce')>=5000)
    d.loc[m,'per']=pd.to_numeric(d.loc[m,'SALE_PRC'+i]); d.loc[m,'SALE_YR']=d.loc[m,'SALE_YR'+i]
d['LND_SQFOOT']=pd.to_numeric(d.LND_SQFOOT,errors='coerce')
d['builder']=d.company_name.fillna('UNKNOWN').map(norm)
g=d.groupby('builder').agg(permits_12m=('PERMITNUMBER','nunique'),zips=('zip',lambda s:', '.join(s.value_counts().index[:4])),median_permit_value=('Permit_Value','median'),lots_matched=('per','count'),median_lot_price_paid=('per','median'),median_lot_sqft=('LND_SQFOOT','median'),owner_on_permit=('OWNER_NAME',lambda s:s.mode().iat[0] if len(s.dropna()) else '')).sort_values('permits_12m',ascending=False)
g['class']=[cls(n) for n in g.index]
g['tier']=np.where(g['class']=='national','NATIONAL',np.where(g.permits_12m>50,'LARGE LOCAL',np.where(g.permits_12m>=5,'SMALL/MID (best buyer)','MICRO (<5)')))
z=d.groupby('zip').agg(permits=('PERMITNUMBER','nunique'),builders=('builder','nunique'),lots_matched=('per','count'),median_lot_price_paid=('per','median'),median_lot_sqft=('LND_SQFOOT','median')).sort_values('permits',ascending=False)
pm=d.groupby('ym').PERMITNUMBER.nunique()
g.to_csv('out/CapeCoral_permit_builders.csv'); z.to_csv('out/CapeCoral_permit_zips.csv'); pm.to_csv('out/CapeCoral_permits_by_month.csv')
d[['PERMITNUMBER','APPLYDATE','ISSUEDATE','STATUS','builder','OWNER_NAME','Site_Address','zip','Strap','Permit_Value','per','SALE_YR','LND_SQFOOT']].to_csv('out/CapeCoral_permits_detail.csv',index=False)
print('CC permits',d.PERMITNUMBER.nunique(),'builders',g.shape[0],'5-50:',((g.permits_12m>=5)&(g.permits_12m<=50)&(g['class']!='national')).sum(),'lot median',d.per.median(),'matched',d.per.notna().sum())
print(g.head(20).to_string()); print(z.head(8)); print(pm)
# ---- Fort Worth permits ----
f=pd.read_csv('raw/permits/fortworth_sfr.csv',dtype={'Zip_Code':str})
f['File_Date']=pd.to_datetime(f.File_Date,unit='ms'); f['ym']=f.File_Date.dt.strftime('%Y-%m'); f['zip']=f.Zip_Code.str[:5]
f=f[~f.Current_Status.isin(['Withdrawn','Void','Cancelled'])]
f['owner']=f.Owner_Full_Name.fillna('UNKNOWN').map(norm)
f['owner']=f.owner.str.replace(r'D R HORTON INC','D R HORTON (TEXAS)',regex=True)
f.loc[f.owner.str.contains('FORESTAR'),'owner']='FORESTAR (USA) REAL ESTATE GROUP (DR Horton land arm)'
f.loc[f.owner.str.contains(r'^LGI'),'owner']='LGI HOMES TEXAS LLC'
fg=f.groupby('owner').agg(permits_12m=('Permit_No','nunique'),zips=('zip',lambda s:', '.join(s.dropna().value_counts().index[:4])),median_job_value=('JobValue','median'),median_sqft=('SqFt','median')).sort_values('permits_12m',ascending=False)
fg['class']=[cls(n) for n in fg.index]
fg['tier']=np.where(fg['class']=='national','NATIONAL',np.where(fg['class']=='landbank/BTR','LANDBANK/BTR',np.where(fg['class'].isin(['gov/hoa','individual']),fg['class'].str.upper(),np.where(fg.permits_12m>50,'LARGE LOCAL / DEVELOPER',np.where(fg.permits_12m>=5,'SMALL/MID (best buyer)','MICRO (<5)')))))
fz=f.groupby('zip').agg(permits=('Permit_No','nunique'),owners=('owner','nunique')).sort_values('permits',ascending=False)
fpm=f.groupby('ym').Permit_No.nunique()
fg.to_csv('out/FortWorth_permit_owners.csv'); fz.to_csv('out/FortWorth_permit_zips.csv'); fpm.to_csv('out/FortWorth_permits_by_month.csv')
print('FW permits',f.Permit_No.nunique(),'owners',fg.shape[0]); print(fg.head(25).to_string()); print(fz.head(10)); print(fpm)
# ---- Denton CAD ----
t=pd.read_csv('raw/permits/denton_cad_newlots.csv',dtype={'situsZip':str})
t['owner']=t.name.fillna('').map(norm); t['owner']=t.owner.str.replace(r'^D R HORTON.*','D R HORTON TEXAS LTD',regex=True).str.replace(r'^HIGHLAND HOMES.*','HIGHLAND HOMES DALLAS LLC',regex=True)
t['zip']=t.situsZip.str[:5]; t['vacant']=t.stateCodes.fillna('').str.startswith('C1'); t['land']=t.landNHSValue.fillna(0)+t.landHSValue.fillna(0)
t['ocls']=t.owner.map(cls)
tb=t[t.ocls.isin(['national','entity','landbank/BTR'])]
tg=tb.groupby('owner').agg(vacant_lots_acquired_since_2025_03=('vacant','sum'),new_homes_2025plus_still_owned=('vacant',lambda s:(~s).sum()),zips=('zip',lambda s:', '.join(s.dropna().value_counts().index[:4])),median_cad_land_value=('land','median'),median_lot_sqft=('land_sqft','median'))
tg['activity']=tg.iloc[:,0]+tg.iloc[:,1]; tg=tg.sort_values('activity',ascending=False)
tg['class']=[cls(n) for n in tg.index]
tg['tier']=np.where(tg['class']=='national','NATIONAL',np.where(tg['class']=='landbank/BTR','LANDBANK/BTR',np.where(tg.activity>50,'LARGE LOCAL / DEVELOPER',np.where(tg.activity>=5,'SMALL/MID (best buyer)','MICRO (<5)'))))
tz=t.groupby('zip').agg(new_homes=('vacant',lambda s:(~s).sum()),vacant_lot_transfers=('vacant','sum'),city=('situsCity',lambda s:s.mode().iat[0] if len(s.dropna()) else ''),median_cad_land_value_vacant=('land',lambda s: s[t.loc[s.index,'vacant']].median())).assign(heat=lambda x:x.new_homes+x.vacant_lot_transfers).sort_values('heat',ascending=False)
tg.to_csv('out/Denton_cad_builders.csv'); tz.to_csv('out/Denton_cad_zips.csv')
print('Denton',len(t)); print(tg.head(20).to_string()); print(tz.head(10))
