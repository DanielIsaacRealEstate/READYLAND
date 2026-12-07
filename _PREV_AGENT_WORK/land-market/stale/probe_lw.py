from curl_cffi import requests as r
import re,time
s=r.Session(impersonate="chrome")
for u in ["https://www.landwatch.com/florida-land-for-sale/lee-county/acres-5-20","https://www.landwatch.com/florida-land-for-sale/lee-county/sold"]:
    t=time.time(); x=s.get(u,timeout=40)
    print(x.status_code,len(x.text),round(time.time()-t,1))
    m=re.search(r'<title>(.*?)</title>',x.text); print(m and m.group(1)[-60:])
    print(len(re.findall(r'/pid/\d+',x.text)), re.findall(r'\$[\d,]+[^<]{0,6}<?[^$]{0,80}?[\d.]+ [Aa]cres',x.text)[:2])
    i=x.text.find('__NEXT_DATA__'); j=x.text.find('window.__'); print('next',i,'win',j, x.text[j:j+200] if j>0 else '')
