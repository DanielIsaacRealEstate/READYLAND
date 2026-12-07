import pandas as pd, numpy as np, re, sys, zipfile, glob, os, json
NAT = r"\bTOLL\b|ASHTON TAMPA|ASHTON DALLAS|ASHTON WOODS|PERRY HOMES|SEKISUI|\bMDC\b|TRI POINTE|FIRST TEXAS HOMES|AMERICAN LEGEND|PACESETTER|\bDFH\b|HMH LIFESTYLES|IMPRESSION HOMES|WILLIAM RYAN|CARDEL|MINTO|KOLTER|HORTON|FORESTAR|LENNAR|MILLROSE|PULTE|DEL WEBB|CENTEX|MERITAGE|\bLGI\b|ADAMS HOMES|MARONDA|HOLIDAY BUILDERS|\bKB HOME|TAYLOR MORRISON|M/I HOMES|M I HOMES|\bMI HOMES|DREAM FINDERS|\bNVR\b|RYAN HOMES|TOLL BROTHERS|TOLL FL|HOVNANIAN|K HOVNANIAN|CENTURY COMMUNITIES|STARLIGHT HOMES|RICHMOND AMERICAN|MATTAMY|ASHTON WOODS|DAVID WEEKLEY|WEEKLEY HOMES|HIGHLAND HOMES|GL HOMES|\bICI HOMES|PARK SQUARE|DIVOSTA|STANLEY MARTIN|SHEA HOMES|TRI POINTE|BEAZER|WILLIAMS HOMES|STOCK DEVELOPMENT|NEAL COMMUNITIES|DR HORTON|D R HORTON|SMITH DOUGLAS|BRIGHTLAND|CASTLE ROCK|ANTARES|BLOOMFIELD|GEHAN|GRAND HOMES|GREEN BRICK|GRBK|TRENDMAKER|JOHN WIELAND|CALATLANTIC|STANDARD PACIFIC|WCI |WESTBAY|LANDSEA|CLAYTON PROPERTIES|DAN RYAN|HARBOR HOMES"
LANDBANK = r"\bLB LLC\b|\bLB\b|OPENDOOR|\bIH6\b|IH\d PROPERTY|SLATE NON|RESZI|\bEASFR|QOZB|\bKL LB|KLLB|LNR AIV|CORE PBSFR|SFR FUND|\bAIV\b|LOT OPTION|LAND BK|LAND BANK|VARDE|KENNEDY LEWIS|AMERICAN HOMES 4 RENT|AMH |INVITATION HOMES|PROGRESS RESIDENTIAL|TRICON|\bSFR\b|BTR|BUILD TO RENT|NEXMETRO|PRIMESTONE|ROYAL OAK|PBSFR"
ENT = r"\bLLC\b|\bL L C\b|\bINC\b|\bCORP|\bLP\b|\bL P\b|\bLTD\b|\bLLLP\b|HOMES|BUILDER|CONSTRUCT|DEVELOP|HOLDINGS|INVEST|PROPERT|REALTY|VENTURE|PARTNERS|\bCO\b|COMPANY|GROUP|ENTERPRISE|CAPITAL|LAND\b"
GOV = r"COUNTY|CITY OF|STATE OF|SCHOOL BOARD|UNITED STATES|BOARD OF|DISTRICT|HOMEOWNERS|ASSOCIATION|ASSN|\bPOA\b|\bHOA\b|TIITF|TRUSTEES OF|AUTHORITY|DEPT|MUNICIPAL|CDD|COMMUNITY DEV"
def norm(n):
    n=str(n).upper().strip()
    n=re.sub(r'[.,]',' ',n); n=re.sub(r'\s+',' ',n)
    n=re.sub(r'\bD\s?R HORTON.*','D R HORTON INC',n)
    n=re.sub(r'^LENNAR.*','LENNAR HOMES LLC',n)
    n=re.sub(r'\s*-\s*',' ',n)
    return n.strip()
def cls(n):
    if re.search(GOV,n): return 'gov/hoa'
    if re.search(NAT,n): return 'national'
    if re.search(LANDBANK,n): return 'landbank/BTR'
    if re.search(ENT,n): return 'entity'
    return 'individual'
def load(county):
    z=glob.glob(f'raw/fldor/NAL_{county}_*.zip')[0]; s=glob.glob(f'raw/fldor/SDF_{county}_*.zip')[0]
    zf=zipfile.ZipFile(z); nal=pd.read_csv(zf.open(zf.namelist()[0]),dtype=str,usecols=['PARCEL_ID','DOR_UC','NCONST_VAL','LND_SQFOOT','ACT_YR_BLT','JV','LND_VAL','OWN_NAME','OWN_ADDR1','OWN_CITY','OWN_STATE','PHY_ADDR1','PHY_CITY','PHY_ZIPCD','S_LEGAL','NBRHD_CD'],encoding='latin1')
    sf=zipfile.ZipFile(s); sdf=pd.read_csv(sf.open(sf.namelist()[0]),dtype=str,encoding='latin1')
    return nal,sdf
def run(county):
    nal,sdf=load(county)
    for c in ['NCONST_VAL','LND_SQFOOT','ACT_YR_BLT','JV','LND_VAL']: nal[c]=pd.to_numeric(nal[c],errors='coerce')
    nal['owner']=nal.OWN_NAME.map(norm); nal['ocls']=nal.owner.map(cls)
    nal['zip']=nal.PHY_ZIPCD.str[:5]
    sdf['SALE_PRC']=pd.to_numeric(sdf.SALE_PRC,errors='coerce')
    sdf['date']=pd.to_datetime(sdf.SALE_YR+'-'+sdf.SALE_MO.str.zfill(2)+'-01',errors='coerce')
    maxd=sdf.date.max()
    # bulk deals: parcels per clerk no
    key=sdf.CLERK_NO.fillna(sdf.OR_BOOK.fillna('')+'/'+sdf.OR_PAGE.fillna(''))
    sdf['nparcels']=key.map(key.value_counts())
    sdf.loc[key.isin(['','/']),'nparcels']=1
    sdf['per_parcel']=sdf.SALE_PRC/sdf.nparcels
    win=sdf[(sdf.date>maxd-pd.DateOffset(months=12))]
    v=win[(win.VI_CD=='V')&(win.DOR_UC.isin(['000','001']))&(win.per_parcel>=5000)].copy()
    v=v.merge(nal[['PARCEL_ID','owner','ocls','zip','PHY_CITY','LND_SQFOOT','DOR_UC','ACT_YR_BLT','S_LEGAL']],on='PARCEL_ID',how='left',suffixes=('','_n'))
    # new construction: built 2025+ or new const value on SFR
    nc=nal[(nal.DOR_UC=='001')&((nal.ACT_YR_BLT>=2025)|(nal.NCONST_VAL>0)&(nal.ACT_YR_BLT>=2024))].copy()
    # builder activity: vacant lots bought (owner still entity) + new-construction parcels still owned by entity
    bv=v[v.ocls.isin(['national','entity','landbank/BTR'])]
    bn=nc[nc.ocls.isin(['national','entity','landbank/BTR'])]
    g1=bv.groupby('owner').agg(lots_bought_12m=('PARCEL_ID','nunique'),median_lot_price=('per_parcel','median'),lot_zips=('zip',lambda s:', '.join(s.dropna().value_counts().index[:4])))
    g2=bn.groupby('owner').agg(new_homes_owned=('PARCEL_ID','nunique'),nc_zips=('zip',lambda s:', '.join(s.dropna().value_counts().index[:4])))
    b=g1.join(g2,how='outer').fillna({'lots_bought_12m':0,'new_homes_owned':0})
    b['activity']=b.lots_bought_12m+b.new_homes_owned
    b['class']=[cls(n) for n in b.index]
    mm=nal[nal.owner.isin(b.index)].drop_duplicates('owner').set_index('owner')[['OWN_ADDR1','OWN_CITY','OWN_STATE']].fillna('').agg(', '.join,axis=1)
    b['mailing']=[mm.get(n,'') for n in b.index]
    b['active3']=b.activity>=3
    b=b.sort_values('activity',ascending=False)
    b['tier']=np.where(b['class']=='national','NATIONAL',np.where(b['class']=='landbank/BTR','LANDBANK/BTR',np.where(b.activity>50,'LARGE LOCAL',np.where(b.activity>=5,'SMALL/MID (best buyer)','MICRO (<5)'))))
    # lot price per zip: vacant res lots single or bulk, all buyers & builder buyers
    lz=v.groupby('zip').agg(vacant_sales_12m=('PARCEL_ID','size'),median_lot_price_all=('per_parcel','median'),median_lot_sqft=('LND_SQFOOT','median'))
    lzb=bv.groupby('zip').agg(builder_lot_buys=('PARCEL_ID','size'),median_lot_price_builders=('per_parcel','median'))
    ncz=nc.groupby('zip').agg(new_homes=('PARCEL_ID','size'),city=('PHY_CITY',lambda s:s.mode().iat[0] if len(s.dropna()) else ''))
    z=ncz.join(lz,how='outer').join(lzb,how='outer').fillna({'new_homes':0,'vacant_sales_12m':0,'builder_lot_buys':0})
    z['heat']=z.new_homes+z.builder_lot_buys
    z=z.sort_values('heat',ascending=False)
    # subdivisions (first words of legal)
    nc['subdiv']=nc.S_LEGAL.fillna('').str.upper().str.extract(r'^([A-Z][A-Z0-9 \'&-]{3,40}?)(?:\s+(?:PH|PHASE|UNIT|SEC|BLK|BLOCK|LOT|PB|UNREC|REPLAT|\d))',expand=False)
    sub=nc[nc.ocls!='individual'].groupby(['subdiv']).agg(new_homes=('PARCEL_ID','size'),zip=('zip',lambda s:s.mode().iat[0] if len(s.dropna()) else ''),top_owner=('owner',lambda s:s.mode().iat[0])).sort_values('new_homes',ascending=False).head(25)
    stats=dict(county=county,sdf_max_sale_month=str(maxd.date()),window=f'{(maxd-pd.DateOffset(months=12)).date()}..{maxd.date()}',
        new_construction_parcels=len(nc),vacant_res_sales_12m=len(v),builder_vacant_buys_12m=len(bv),
        median_lot_price_all=float(v.per_parcel.median()) if len(v) else None,median_lot_price_builders=float(bv.per_parcel.median()) if len(bv) else None,
        median_lot_sqft_builders=float(bv.LND_SQFOOT.median()) if len(bv) else None,
        active_builders_3plus=int((b.activity>=3).sum()),entities_any=int((b.activity>=1).sum()),small_mid_builders=int((b.tier=='SMALL/MID (best buyer)').sum()),
        nationals_active=int((b.tier=='NATIONAL').sum()))
    # samples for verification
    samp=bv.sort_values('date',ascending=False)[['PARCEL_ID','owner','date','SALE_PRC','nparcels','per_parcel','QUAL_CD','zip','PHY_CITY','LND_SQFOOT','CLERK_NO']].head(300)
    os.makedirs('out',exist_ok=True)
    b.to_csv(f'out/{county}_builders.csv'); z.to_csv(f'out/{county}_zips.csv'); sub.to_csv(f'out/{county}_subdivs.csv'); samp.to_csv(f'out/{county}_lot_sales_sample.csv',index=False)
    json.dump(stats,open(f'out/{county}_stats.json','w'),indent=1)
    print(json.dumps(stats)); print(b.head(20)[['lots_bought_12m','new_homes_owned','activity','median_lot_price','tier','lot_zips']].to_string()); print(z.head(8).to_string())
if __name__=='__main__':
    for c in sys.argv[1:]: run(c)
