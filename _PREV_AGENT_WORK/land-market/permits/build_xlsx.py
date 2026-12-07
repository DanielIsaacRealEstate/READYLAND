import pandas as pd, numpy as np, json, glob, os
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
FL=['Lee','Lake','Duval','Brevard','Charlotte','Hernando','Seminole','Volusia','Hillsborough','Pasco','Polk','Pinellas']
DOR_NAL='https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/NAL/2026F/'
DOR_SDF='https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/SDF/2026F/'
BPS='https://www2.census.gov/econ/bps/County/ (co2511c.txt..co2610c.txt, 1-unit units, Nov 2025-Oct 2026)'
CC='https://services1.arcgis.com/MZl3VrkZJOk1VhY4/arcgis/rest/services/Building_Permits/FeatureServer/0 (City of Cape Coral, Work_Class=BLD - Single Family, applied 2025-12-01..2026-12-03, pulled 2026-12-06)'
FW='https://services5.arcgis.com/3ddLCBXe1bRt7mzj/arcgis/rest/services/CFW_Open_Data_Development_Permits_View/FeatureServer/0 (City of Fort Worth, Residential Building Permit/New/Single Family, filed 2025-12-01..2026-12-04, pulled 2026-12-06)'
DEN='https://services1.arcgis.com/qr14biwnHA6Vis6l/arcgis/rest/services/Denton_CAD_Parcels/FeatureServer/0 (Denton CAD parcels, pYear 2026, layer last edited 2026-03-14; vacant C1 lots deeded since 2025-03-01 + homes built 2025+)'
DCAD='https://www.dallascad.org/DataProducts.aspx -> DCAD2027_CURRENT.ZIP (files dated 2026-11-09; vacant C1 lots deeded since 2025-06-01 + homes built 2025+)'
BLOCKED=[
('FL DOR NAL/SDF 2026 final (12 FL counties)','OK - bulk download via SharePoint REST; sales through Sep/Oct 2026'),
('Census BPS county monthly co2511c-co2610c','OK'),
('City of Cape Coral EnerGov permits ArcGIS','OK - live, edited Dec 2026; contractor + owner + parcel on every permit'),
('City of Fort Worth permits ArcGIS','OK - live; owner only (no contractor field)'),
('Denton CAD parcels ArcGIS (third-party hosted copy)','OK but snapshot as of 2026-03-14'),
('Dallas CAD DCAD2027_CURRENT.ZIP','OK - files dated 2026-11-09; property ZIP often blank'),
('City of Dallas open data (dallasopendata.com Socrata e7gq-4sah)','BLOCKED 403 from box IP (plain + curl_cffi chrome impersonation)'),
('Socrata catalog api.us.socrata.com','BLOCKED/non-JSON from box'),
('Collin County GIS maps.collincountytx.gov','BLOCKED Incapsula bot wall'),
('Collin CAD bulk/open data','NOT FOUND reachable (gis.collincad.org no response)'),
('Tarrant Appraisal District data downloads tad.org','BLOCKED 403'),
('Frisco mapcache Active Building Permits','no response'),
('McKinney UnderConstruction layer','stale (last edit 2023-09)'),
('Denton County DEV_Permits','stale (1/05-7/23)'),
('Charlotte County internal permits MapServer agis3','error 500 (internal service)'),
('County Accela/EnerGov public search (Polk, Pasco, Charlotte, Brevard, Lake etc.)','NOT USED this pass - DOR roll covered every FL county uniformly; Accela pull would add contractor names (next step)'),
('FGIO statewide cadastral ArcGIS','too slow / query errors; replaced by DOR bulk files'),
]
bps=pd.read_csv('out/census_bps_1unit_by_month.csv',index_col=0)
FIPS={'Lee':'FL','Lake':'FL','Duval':'FL','Brevard':'FL','Charlotte':'FL','Hernando':'FL','Seminole':'FL','Volusia':'FL','Hillsborough':'FL','Pasco':'FL','Polk':'FL','Pinellas':'FL','Tarrant':'TX','Dallas':'TX','Collin':'TX','Denton':'TX'}
import re
def tg(b,newcol=None):
    nh=b[newcol] if newcol and newcol in b else 0
    b['type_guess']=np.where(b.index.to_series().str.contains(r'HOMES|BUILD|CONSTRUCT|DEVELOP|COMMUNIT|RESIDENTIAL',regex=True).values|(np.asarray(nh)>0),'builder/developer','lot investor/holder')
    return b
def smallmid(b,col='activity'):
    return b[(b[col]>=5)&(b[col]<=50)&(~b['class'].isin(['national','landbank/BTR','gov/hoa','individual']))]
summ=[];tabs={}
for c in FL:
    st=json.load(open(f'out/{c}_stats.json'))
    b=tg(pd.read_csv(f'out/{c}_builders.csv',index_col=0),'new_homes_owned'); z=pd.read_csv(f'out/{c}_zips.csv',dtype={'zip':str}); s=pd.read_csv(f'out/{c}_subdivs.csv')
    sm=smallmid(b)
    hz=z[z.zip.notna()].head(15)
    summ.append(dict(county=c,state='FL',permits_12m_census=bps.loc[c,'total_12m'],permits_per_month=bps.loc[c,'avg_per_month'],
        new_homes_built_2025plus=st['new_construction_parcels'],builder_lot_buys_12m=st['builder_vacant_buys_12m'],
        active_builders_3plus=st['active_builders_3plus'],small_mid_builders_5_50=len(sm),nationals_active=st['nationals_active'],
        median_lot_price_builders=st['median_lot_price_builders'],median_lot_price_all_vacant=st['median_lot_price_all'],median_lot_sqft_builders=st['median_lot_sqft_builders'],
        hot_zips=', '.join(f"{r.zip} {str(r.city).title() if isinstance(r.city,str) else ''}".strip() for r in hz.head(4).itertuples()),
        top_small_mid_builders='; '.join(f"{n} ({int(r.activity)}, {r.type_guess.split('/')[0]})" for n,r in sm.head(6).iterrows()),
        sales_window=st['window'],method='FL DOR 2026 final NAL+SDF (vacant-lot purchases by entities + 2025+ new homes still entity-owned)',
        source=f"{DOR_NAL} + {DOR_SDF} (files posted 2026-09/10) ; permits: {BPS}"))
    tabs[c]=(b,sm,hz,s,st)
# TX
den_b=pd.read_csv('out/Denton_cad_builders.csv',index_col=0); den_z=pd.read_csv('out/Denton_cad_zips.csv',dtype={'zip':str})
dal_b=pd.read_csv('out/Dallas_dcad_builders.csv',index_col=0); dal_z=pd.read_csv('out/Dallas_dcad_zips.csv',dtype={'zip':str})
fw_b=pd.read_csv('out/FortWorth_permit_owners.csv',index_col=0); fw_z=pd.read_csv('out/FortWorth_permit_zips.csv',dtype={'zip':str})
cc_b=pd.read_csv('out/CapeCoral_permit_builders.csv',index_col=0); cc_z=pd.read_csv('out/CapeCoral_permit_zips.csv',dtype={'zip':str})
den_sm=smallmid(den_b); dal_sm=smallmid(dal_b); fw_b['activity']=fw_b.permits_12m; fw_sm=smallmid(fw_b)
summ.append(dict(county='Tarrant',state='TX',permits_12m_census=bps.loc['Tarrant','total_12m'],permits_per_month=bps.loc['Tarrant','avg_per_month'],new_homes_built_2025plus=None,builder_lot_buys_12m=None,
    active_builders_3plus=int((fw_b.permits_12m>=3).sum()),small_mid_builders_5_50=len(fw_sm),nationals_active=int((fw_b.tier=='NATIONAL').sum()),median_lot_price_builders=None,median_lot_price_all_vacant=None,median_lot_sqft_builders=None,
    hot_zips=', '.join(fw_z.zip.head(4)),top_small_mid_builders='; '.join(f"{n} ({int(r.permits_12m)})" for n,r in fw_sm.head(5).iterrows()),sales_window='permits filed 2025-12-01..2026-12-04',
    method='City of Fort Worth permits, grouped by OWNER on permit (no contractor field). TX = non-disclosure: no lot sale prices.',source=FW+' ; '+BPS))
summ.append(dict(county='Denton',state='TX',permits_12m_census=bps.loc['Denton','total_12m'],permits_per_month=bps.loc['Denton','avg_per_month'],new_homes_built_2025plus=int(den_z.new_homes.sum()),builder_lot_buys_12m=int(den_b.iloc[:,0].sum()),
    active_builders_3plus=int((den_b.activity>=3).sum()),small_mid_builders_5_50=len(den_sm),nationals_active=int((den_b.tier=='NATIONAL').sum()),median_lot_price_builders=None,median_lot_price_all_vacant=None,median_lot_sqft_builders=float(den_b.median_lot_sqft.median()),
    hot_zips=', '.join(f"{r.zip} {str(r.city).title()}" for r in den_z.head(4).itertuples()),top_small_mid_builders='; '.join(f"{n} ({int(r.activity)})" for n,r in den_sm.head(5).iterrows()),sales_window='deeds 2025-03-01..2026-03 (layer edit 2026-03-14)',
    method='Denton CAD parcels: vacant lots (C1) deeded to entities + 2025+ homes still entity-owned. No sale prices (non-disclosure); CAD land value shown on tab.',source=DEN+' ; '+BPS))
summ.append(dict(county='Dallas',state='TX',permits_12m_census=bps.loc['Dallas','total_12m'],permits_per_month=bps.loc['Dallas','avg_per_month'],new_homes_built_2025plus=int(dal_z.new_homes.sum()),builder_lot_buys_12m=int(dal_b.iloc[:,0].sum()),
    active_builders_3plus=int((dal_b.activity>=3).sum()),small_mid_builders_5_50=len(dal_sm),nationals_active=int((dal_b.tier=='NATIONAL').sum()),median_lot_price_builders=None,median_lot_price_all_vacant=None,median_lot_sqft_builders=None,
    hot_zips='(ZIP often blank in DCAD) cities: '+', '.join(pd.read_csv('raw/permits/dallas_dcad_newlots.csv',usecols=['PROPERTY_CITY']).PROPERTY_CITY.str.strip().value_counts().index[:5]),top_small_mid_builders='; '.join(f"{n} ({int(r.activity)})" for n,r in dal_sm.head(5).iterrows()),sales_window='deeds 2025-06-01..2026-11-09',
    method='Dallas CAD 2027 current file: vacant lots (C1) deeded to entities + 2025+ homes still entity-owned. No sale prices (non-disclosure). City of Dallas permit open data returned 403.',source=DCAD+' ; '+BPS))
summ.append(dict(county='Collin',state='TX',permits_12m_census=bps.loc['Collin','total_12m'],permits_per_month=bps.loc['Collin','avg_per_month'],method='BLOCKED: Collin County GIS behind Incapsula bot wall; no Collin CAD bulk file reachable; city feeds (Frisco mapcache, McKinney 2023 layer) dead/stale. Only Census permit counts.',source=BPS))
S=pd.DataFrame(summ)
fl=S[S.state=='FL'].copy()
# depth score: small/mid builders (50%), builder lot buys (30%), permits (20%) normalized within list
def nz(x): x=x.astype(float); return (x-x.min())/(x.max()-x.min()) if x.max()>x.min() else x*0
S['depth_score']=(0.5*nz(S.small_mid_builders_5_50.fillna(0))+0.3*nz(S.builder_lot_buys_12m.fillna(0))+0.2*nz(S.permits_12m_census.fillna(0))).round(3)
S=S.sort_values('depth_score',ascending=False); S.insert(0,'rank',range(1,len(S)+1))
S.to_csv('out/summary_ranking.csv',index=False)
xl='BUILDER_BUYERS.xlsx'
with pd.ExcelWriter(xl,engine='openpyxl') as w:
    S.to_excel(w,sheet_name='SUMMARY_RANKING',index=False)
    for c in FL:
        b,sm,hz,s,st=tabs[c]; r=0
        hdr=pd.DataFrame({'info':[f'{c} County FL - builder land buyers',f"Sales window {st['window']} (FL DOR 2026 final SDF); owners as of DOR 2026 final NAL",
            f"Census 1-unit permits Nov25-Oct26: {int(bps.loc[c,'total_12m'])} ({int(bps.loc[c,'avg_per_month'])}/mo)",
            'activity = vacant res lots bought in window still held by buyer + homes built 2025+ still owned by the entity. lot price = sale price / parcels on same deed (bulk buys split).',
            f'Sources: {DOR_NAL}{c} ... Final NAL 2026.zip ; {DOR_SDF}{c} ... Final SDF 2026.zip ; {BPS}']})
        hdr.to_excel(w,sheet_name=c,index=False,header=False,startrow=r); r+=6
        cols=['lots_bought_12m','new_homes_owned','activity','median_lot_price','lot_zips','tier','type_guess','mailing']
        pd.DataFrame({'TOP 15 BUILDERS / LAND BUYERS (all tiers)':[]}).to_excel(w,sheet_name=c,startrow=r,index=False); r+=1
        b[cols].head(15).to_excel(w,sheet_name=c,startrow=r); r+=17
        pd.DataFrame({'TOP 15 SMALL/MID BUILDERS (5-50 lots/homes) - BEST WHOLESALE BUYERS':[]}).to_excel(w,sheet_name=c,startrow=r,index=False); r+=1
        sm[cols].head(15).to_excel(w,sheet_name=c,startrow=r); r+=17
        pd.DataFrame({'HOT ZIPs (new homes 2025+ + builder lot buys) and lot price paid':[]}).to_excel(w,sheet_name=c,startrow=r,index=False); r+=1
        hz.to_excel(w,sheet_name=c,startrow=r,index=False); r+=17
        pd.DataFrame({'TOP SUBDIVISIONS (new homes 2025+, non-individual owners; parsed from legal description)':[]}).to_excel(w,sheet_name=c,startrow=r,index=False); r+=1
        s.head(15).to_excel(w,sheet_name=c,startrow=r,index=False)
    # Cape Coral
    r=0; pd.DataFrame({'i':['Lee - City of Cape Coral LIVE PERMITS (contractor on permit) + lot price paid from FL DOR SDF/NAL vacant sale on same parcel',CC]}).to_excel(w,sheet_name='Lee_CapeCoral_permits',index=False,header=False); r=3
    cc_b.head(40).to_excel(w,sheet_name='Lee_CapeCoral_permits',startrow=r); r+=43
    cc_z.to_excel(w,sheet_name='Lee_CapeCoral_permits',startrow=r,index=False); r+=len(cc_z)+3
    pd.read_csv('out/CapeCoral_permits_by_month.csv').to_excel(w,sheet_name='Lee_CapeCoral_permits',startrow=r,index=False)
    for name,bb,zz,src in [('Tarrant_FortWorth',fw_b,fw_z,FW),('Denton',den_b,den_z,DEN),('Dallas',dal_b,dal_z,DCAD)]:
        pd.DataFrame({'i':[name+' - TX is a non-disclosure state: no lot sale prices are public',src]}).to_excel(w,sheet_name=name,index=False,header=False)
        bb.head(40).to_excel(w,sheet_name=name,startrow=3); zz.head(20).to_excel(w,sheet_name=name,startrow=46,index=False)
        smallmid(bb).head(15).to_excel(w,sheet_name=name,startrow=69)
    pd.read_csv('out/FortWorth_permits_by_month.csv').to_excel(w,sheet_name='Tarrant_FortWorth',startrow=88,index=False)
    bps.to_excel(w,sheet_name='Census_permits_by_month')
    pd.DataFrame(BLOCKED,columns=['source','status']).to_excel(w,sheet_name='Sources_and_blocked',index=False) if 'BLOCKED' in globals() else None
wb=load_workbook(xl)
for ws in wb:
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width=min(60,max(10,max(len(str(c.value or ''))*0.9 for c in col[:60])))
    ws.freeze_panes=None
ws=wb['SUMMARY_RANKING']; ws.freeze_panes='C2'
for c in ws[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='1F4E78'); c.alignment=Alignment(wrap_text=True)
wb.save(xl); print(S[['rank','county','state','depth_score','small_mid_builders_5_50','builder_lot_buys_12m','permits_12m_census','median_lot_price_builders','hot_zips']].to_string())
