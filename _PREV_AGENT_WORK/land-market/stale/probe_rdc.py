from curl_cffi import requests as r
import re,json,sys
s=r.Session(impersonate="chrome")
u="https://www.realtor.com/realestateandhomes-search/Lee-County_FL/type-land/dom-150"
x=s.get(u,timeout=40)
print(x.status_code,len(x.text))
m=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',x.text,re.S)
if m:
    d=json.loads(m.group(1)); t=json.dumps(d)
    print('keys',list(d['props']['pageProps'].keys())[:30])
    pp=d['props']['pageProps']
    for k in ('properties','searchResults'):
        if k in pp: print(k, str(pp[k])[:1500])
else: print(x.text[:500])
