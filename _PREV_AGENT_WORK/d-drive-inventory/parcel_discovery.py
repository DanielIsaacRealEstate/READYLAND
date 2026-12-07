"""Bounded assessment-parcel discovery, with evidence separate from title scope."""
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import RLock,BoundedSemaphore
import hashlib,json,re,sqlite3,time,urllib.parse
import cockpit_gis as gis

VERSION=2
TTL=24*3600
POOL=ThreadPoolExecutor(max_workers=2,thread_name_prefix='parcel-discovery')
SLOTS=BoundedSemaphore(8)
LOCK=RLock()
JOBS={}
FIELDS='OBJECTID,CO_NO,PARCEL_ID,OWN_NAME,OWN_ADDR1,OWN_ADDR2,OWN_CITY,OWN_STATE,OWN_ZIPCD,PHY_ADDR1,PHY_CITY,PHY_ZIPCD,ASMNT_YR,LND_SQFOOT,JV,S_LEGAL,SALE_YR1,SALE_MO1,OR_BOOK1,OR_PAGE1'
SOURCE=gis.UPSTREAM['parcels_statewide']

def words(value):return re.sub(r'[^A-Z0-9 ]',' ',str(value or '').upper()).split()
def parcel_key(county,parcel):
    name=gis.county_name(county)
    if not name:raise ValueError('A Florida county is required')
    return str(gis.COUNTIES[name])+':'+re.sub('[^A-Z0-9]','',str(parcel).upper())
def owner_core(value):
    # Retain JR/SR, initials, corporate designations and named co-owners.
    text=' '.join(words(value))
    if text in ('UNKNOWN','UNKNOWN OWNER','OWNER UNKNOWN','UNKNOWN HEIRS','NOT AVAILABLE','N A'):return ''
    if re.search(r'\b(?:LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|LTD|LLP|LP|COMPANY)\b',text):return text
    text=re.sub(r'\b(?:UNKNOWN HEIRS OF|HEIRS OF|ESTATE OF|EST OF)\b',' ',text)
    text=re.sub(r'\b(?:ESTATE|ESATE|ET AL|ETAL)\b',' ',text)
    return ' '.join(text.split())
def mailing(record):
    parts=[' '.join(words(record.get(k))) for k in ('OWN_ADDR1','OWN_ADDR2','OWN_CITY','OWN_STATE')]
    if not parts[0] or not parts[2] or not parts[3]:return ''
    address=' '.join(parts[:2]);address=re.sub(r'\bP O BOX\b','PO BOX',address)
    for a,b in [('STREET','ST'),('AVENUE','AVE'),('ROAD','RD'),('DRIVE','DR'),('LANE','LN'),('BOULEVARD','BLVD')]:
        address=re.sub(r'\b'+a+r'\b',b,address)
    zipvalue=str(record.get('OWN_ZIPCD') or '').split('.')[0]
    zipdigits=re.sub(r'\D','',zipvalue)[:5]
    if zipdigits:zipdigits=zipdigits.zfill(5)
    return '|'.join([address.strip(),parts[2],parts[3],zipdigits])
def record_key(record):
    try:return str(int(record['CO_NO']))+':'+re.sub('[^A-Z0-9]','',str(record['PARCEL_ID']).upper())
    except (KeyError,TypeError,ValueError):return ''
def source_link(record):
    where='CO_NO='+str(int(record['CO_NO']))+" AND PARCEL_ID='"+str(record['PARCEL_ID']).replace("'","''")+"'"
    return SOURCE+'/query?'+urllib.parse.urlencode({'where':where,'outFields':FIELDS,'returnGeometry':'false','f':'pjson'})
def classify(record,seeds,known):
    key=record_key(record)
    if key in known:return {'kind':'examined','label':'In examined parcel list','reasons':['This county and parcel ID are linked to the deal.']}
    core=owner_core(record.get('OWN_NAME'));mail=mailing(record)
    if not core or len(core.split())<2:return {'kind':'unmatched','label':'Outside examined parcel list','reasons':[]}
    matches=[s for s in seeds if owner_core(s.get('OWN_NAME'))==core]
    if matches:
        same=[s for s in matches if mail and mailing(s)==mail]
        seed=(same or matches)[0]
        return {'kind':'owner_mail' if same else 'owner_name','label':'Owner + mailing match' if same else 'Owner-name match',
                'reasons':['Assessment owner matches '+str(seed.get('OWN_NAME'))+'.',
                           'Mailing address also matches.' if same else 'Mailing address differs or is incomplete; verify identity.'],
                'anchor_key':record_key(seed)}
    return {'kind':'unmatched','label':'Outside examined parcel list','reasons':[]}

def records(where,limit=1000):
    rows=[];queries=[];limited=False
    for offset in range(0,limit,500):
        params={'f':'json','where':where,'outFields':FIELDS,'returnGeometry':'false','resultRecordCount':min(500,limit-offset),'resultOffset':offset,'orderByFields':'OBJECTID ASC'}
        raw,_=gis.request_bytes('parcels_statewide','query',urllib.parse.urlencode(params));data=json.loads(raw)
        if data.get('error') or not isinstance(data.get('features'),list):raise ValueError('Assessment source returned no valid record set')
        batch=[f['attributes'] for f in data['features'] if isinstance(f.get('attributes'),dict)]
        rows.extend(batch);queries.append({'where':where,'offset':offset,'rows':len(batch)})
        limited=bool(data.get('exceededTransferLimit')) or len(batch)>=params['resultRecordCount']
        if not limited:break
    return rows,limited,queries

def anchors(deal):
    county=gis.county_name(deal.get('county'))
    if not county:return []
    return [{'county':gis.county_name(p.get('county')) or county,'parcel':p['strap']} for p in gis.normalize_parcels(deal) if p.get('strap')]
def fingerprint(deal):
    return hashlib.sha256(json.dumps({'v':VERSION,'anchors':anchors(deal)},sort_keys=True).encode()).hexdigest()
def record_fingerprint(record):
    return hashlib.sha256(json.dumps({k:record.get(k) for k in ('CO_NO','PARCEL_ID','OWN_NAME','OWN_ADDR1','OWN_ADDR2','OWN_CITY','OWN_STATE','OWN_ZIPCD','ASMNT_YR')},sort_keys=True).encode()).hexdigest()

def scan(deal):
    linked=anchors(deal);known={parcel_key(p['county'],p['parcel']) for p in linked}
    seeds=[];queries=[];issues=[];partial=len(linked)>12;deadline=time.monotonic()+90
    for p in linked[:12]:
        if time.monotonic()>deadline:partial=True;issues.append('Scan time limit reached. Some seed parcels were not searched.');break
        try:
            config=gis.assessment_config(p['county'],p['parcel'])
            rows,limit,qs=records(config['where'],500);queries.extend(qs);partial|=limit
            accepted={parcel_key(p['county'],pid) for pid in config['ids']}
            matched=[r for r in rows if record_key(r) in accepted]
            seeds.extend(matched)
            known.update(record_key(r) for r in matched)
            if not matched:issues.append('No matching assessment owner returned for '+p['parcel']+'. Check the county parcel record or retry the scan.')
        except (OSError,ValueError,TimeoutError):issues.append('Assessment lookup unavailable for '+p['parcel'])
    seeds=dedupe(seeds)
    if not seeds:issues.append('No verified assessment owner was available; the related-parcel search is incomplete.')
    prefixes=[]
    for seed in seeds:
        core=owner_core(seed.get('OWN_NAME'));tokens=core.split()
        if len(tokens)<2:continue
        for value in [' '.join(tokens[:2]),' '.join(str(seed.get('OWN_NAME') or '').upper().split()[:2])]:
            if len(value)>=5 and value not in prefixes:prefixes.append(value)
    partial|=len(prefixes)>6
    if seeds and not prefixes:issues.append('The assessment records did not supply a usable named owner to search.')
    found=list(seeds)
    for prefix in prefixes[:6]:
        if time.monotonic()>deadline:partial=True;issues.append('Scan time limit reached. Some owner names were not searched.');break
        try:
            rows,limit,qs=records("OWN_NAME LIKE '"+prefix.replace("'","''")+"%'",1000)
            found.extend(rows);queries.extend(qs);partial|=limit
        except (OSError,ValueError,TimeoutError):issues.append('Owner search unavailable for '+prefix)
    candidates=[]
    for r in dedupe(found):
        match=classify(r,seeds,known)
        if match['kind']=='unmatched':continue
        county=next((n for n,no in gis.COUNTIES.items() if no==int(r['CO_NO'])),None)
        if not county:continue
        candidates.append({'key':record_key(r),'county':county,'parcel':r['PARCEL_ID'],'record':r,'match':match,'evidence_id':record_fingerprint(r),'source_url':source_link(r)})
    candidates.sort(key=lambda c:({'owner_mail':0,'owner_name':1,'examined':2}[c['match']['kind']],c['county'],c['parcel']))
    return {'status':'partial' if partial or issues else 'complete','checked_at':time.time(),'source':'Florida DOR assessment records','source_url':SOURCE,
            'scope':'Florida assessment owner-prefix search; undisclosed aliases, entities and unrecorded ownership are not covered.',
            'anchors':linked,'seeds':seeds,'candidates':candidates,'queries':queries,'issues':issues,
            'limits':{'anchor_parcels':12,'owner_prefixes':6,'rows_per_prefix':1000},'limited':partial}

def dedupe(rows):
    result={}
    for row in rows:
        key=record_key(row)
        if key and (key not in result or float(row.get('ASMNT_YR') or 0)>float(result[key].get('ASMNT_YR') or 0)):result[key]=row
    return list(result.values())

@contextmanager
def db(root):
    con=sqlite3.connect(Path(root)/'parcel-discovery.db',timeout=5);con.row_factory=sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('CREATE TABLE IF NOT EXISTS scans (deal_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, checked REAL NOT NULL, payload TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS reviews (deal_id TEXT NOT NULL, parcel_key TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL, actor TEXT NOT NULL, updated REAL NOT NULL, evidence_id TEXT NOT NULL, revision INTEGER NOT NULL, PRIMARY KEY(deal_id,parcel_key))')
    con.execute('CREATE TABLE IF NOT EXISTS review_history (id INTEGER PRIMARY KEY, deal_id TEXT NOT NULL, parcel_key TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL, actor TEXT NOT NULL, updated REAL NOT NULL, evidence TEXT NOT NULL, revision INTEGER NOT NULL)')
    try:
        with con:yield con
    finally:con.close()

def cached(root,did):
    with db(root) as con:
        row=con.execute('SELECT * FROM scans WHERE deal_id=?',(did,)).fetchone()
        return dict(row) if row else None
def worker(root,deal,fp,jobkey):
    try:
        result=scan(deal)
        with db(root) as con:con.execute('INSERT OR REPLACE INTO scans VALUES(?,?,?,?)',(deal['id'],fp,time.time(),json.dumps(result)))
    except Exception:
        result={'status':'unavailable','checked_at':time.time(),'candidates':[],'seeds':[],'issues':['Assessment discovery is unavailable. Retry later.']}
        with db(root) as con:con.execute('INSERT OR REPLACE INTO scans VALUES(?,?,?,?)',(deal['id'],fp,time.time(),json.dumps(result)))
    finally:
        with LOCK:JOBS.pop(jobkey,None)
        SLOTS.release()

def view(root,deal,refresh=False):
    did=deal['id'];fp=fingerprint(deal);old=cached(root,did);now=time.time()
    payload=json.loads(old['payload']) if old and old['fingerprint']==fp else None
    fresh=bool(payload and now-old['checked']<(300 if payload['status'] in ('partial','unavailable') else TTL))
    jobkey=(str(Path(root).resolve()),did)
    busy=False
    retry_after=max(0,60-(now-old['checked'])) if old and payload else 0
    if not fresh or (refresh and retry_after==0):
        with LOCK:
            if jobkey not in JOBS:
                if SLOTS.acquire(blocking=False):
                    JOBS[jobkey]=fp
                    try:POOL.submit(worker,root,dict(deal),fp,jobkey)
                    except Exception:JOBS.pop(jobkey,None);SLOTS.release();raise
                else:busy=True
    with LOCK:running=jobkey in JOBS
    result=dict(payload or {'status':'pending','candidates':[],'seeds':[],'issues':[]})
    result.update({'running':running,'busy':busy,'stale':bool(payload and not fresh),'fingerprint':fp,'retry_after':round(retry_after)})
    with db(root) as con:reviews={r['parcel_key']:dict(r) for r in con.execute('SELECT * FROM reviews WHERE deal_id=?',(did,))}
    for c in result['candidates']:
        review=reviews.get(c['key'])
        c['review']=review
        c['review_changed']=bool(review and review['evidence_id']!=c['evidence_id'])
    return result

def review(root,deal,actor,body):
    if not isinstance(body,dict):raise ValueError('A JSON review object is required')
    state=body.get('state');note=str(body.get('note','')).strip()[:2000]
    if state not in ('unreviewed','research','already_examined','not_related'):raise ValueError('Choose a valid review state')
    if state in ('already_examined','not_related') and not note:raise ValueError('Add the source or reason for this decision')
    old=cached(root,deal['id'])
    if not old or old['fingerprint']!=fingerprint(deal):raise ValueError('Wait for the current discovery scan')
    item=next((c for c in json.loads(old['payload'])['candidates'] if c['key']==body.get('key')),None)
    if not item or item['match']['kind']=='examined':raise ValueError('Choose an additional discovered parcel')
    if body.get('evidence_id')!=item['evidence_id']:raise ValueError('The assessment evidence changed. Refresh before reviewing')
    with db(root) as con:
        con.execute('BEGIN IMMEDIATE')
        current=con.execute('SELECT revision FROM reviews WHERE deal_id=? AND parcel_key=?',(deal['id'],item['key'])).fetchone()
        rev=current['revision'] if current else 0
        if body.get('revision',0)!=rev:raise ValueError('This review changed in another window. Refresh before saving')
        now=time.time()
        con.execute('INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?,?,?,?)',(deal['id'],item['key'],state,note,actor,now,item['evidence_id'],rev+1))
        con.execute('INSERT INTO review_history(deal_id,parcel_key,state,note,actor,updated,evidence,revision) VALUES(?,?,?,?,?,?,?,?)',(deal['id'],item['key'],state,note,actor,now,json.dumps(item),rev+1))
    return {'ok':True,'revision':rev+1}
