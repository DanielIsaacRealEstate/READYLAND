from curl_cffi import requests
import re,sys,html,io,pandas as pd
def hidden(t):
    return {m.group(1):html.unescape(m.group(2)) for m in re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"',t)}
def search(agency,start,end,module='Building'):
    s=requests.Session(impersonate='chrome')
    url=f'https://aca-prod.accela.com/{agency}/Cap/CapHome.aspx?module={module}&TabName={module}'
    t=s.get(url,timeout=60).text
    d=hidden(t); P='ctl00$PlaceHolderMain$generalSearchForm$'
    d.update({P+'txtGSStartDate':start,P+'txtGSEndDate':end,'__EVENTTARGET':'ctl00$PlaceHolderMain$btnNewSearch','__EVENTARGUMENT':''})
    r=s.post(url,data=d,timeout=120,headers={'Referer':url,'Origin':'https://aca-prod.accela.com'}); t=r.text
    m=re.search(r'Showing\s*[\d-]+\s*of\s*([\d,+]+)',t); print(agency,start,end,'results:',m.group(1) if m else None, len(t))
    # download link
    dl=re.search(r"__doPostBack\('([^']*btnExport[^']*)'",t) or re.search(r'id="([^"]*lnkExport[^"]*)"',t)
    print('export ctl:',dl.group(1) if dl else None)
    return s,url,t
if __name__=='__main__':
    s,u,t=search(sys.argv[1],sys.argv[2],sys.argv[3]); open('raw/aca_res.html','w').write(t)
def export(s,url,t,agency):
    d=hidden(t); tgt='ctl00$PlaceHolderMain$dgvPermitList$gdvPermitList$gdvPermitListtop4btnExport'
    d.update({'ctl00$ScriptManager1':'ctl00$PlaceHolderMain$dgvPermitList$updatePanel|'+tgt,'__EVENTTARGET':tgt,'__EVENTARGUMENT':'','__ASYNCPOST':'true'})
    s.post(url,data=d,timeout=300,headers={'Referer':url,'Origin':'https://aca-prod.accela.com','X-MicrosoftAjax':'Delta=true','X-Requested-With':'XMLHttpRequest'})
    r=s.get(f'https://aca-prod.accela.com/{agency}/Export2CSV.ashx?flag=1234',timeout=300,headers={'Referer':url})
    return r.content
