import requests,sys,json,pandas as pd
def pull(url,where,fields='*',out=None,page=1000):
    rows=[];off=0
    while True:
        r=requests.post(url+'/query',data={'where':where,'outFields':fields,'returnGeometry':'false','resultOffset':off,'resultRecordCount':page,'f':'json','orderByFields':(sys.argv[4] if len(sys.argv)>4 else 'OBJECTID')},timeout=120).json()
        if 'error' in r: print(r['error']);break
        f=[x['attributes'] for x in r['features']]; rows+=f; off+=len(f)
        if len(f)<page and not r.get('exceededTransferLimit'): break
        if not f: break
    df=pd.DataFrame(rows)
    if out: df.to_csv(out,index=False)
    return df
if __name__=='__main__':
    df=pull(sys.argv[1],sys.argv[2],out=sys.argv[3]); print(len(df))
