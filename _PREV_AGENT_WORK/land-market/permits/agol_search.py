import requests,sys,json
for q in sys.argv[1:]:
    r=requests.get('https://www.arcgis.com/sharing/rest/search',params={'q':f'{q} (type:"Feature Service" OR type:"Map Service")','num':15,'f':'json','sortField':'modified','sortOrder':'desc'},timeout=30).json()
    print('###',q,r.get('total'))
    for it in r.get('results',[]):
        print(' ',it['title'][:70],'|',it['owner'],'|',it.get('url'))
