import asyncio, os, re, json, glob
import zendriver as zd
O=r"C:\Users\Owner\or_recon\ps"
B="https://tarrant.tx.publicsearch.us"
JS = r"""(async()=>{
 const srcs=[...document.scripts].map(s=>s.src).filter(Boolean);
 const ents=performance.getEntriesByType('resource').map(e=>e.name).filter(n=>/\.(m?js)(\?|$)/.test(n));
 const all=[...new Set(srcs.concat(ents))].filter(u=>u.indexOf(location.host)>=0);
 const out=[];
 for(const u of all){ try{ const t=await (await fetch(u)).text();
   const re=/.{0,160}(\/api\/|files\/documents|\/download|images\/).{0,160}/g; let m; let c=0;
   while((m=re.exec(t))&&c<40){out.push(u.split('/').pop()+' :: '+m[0]);c++;} }catch(e){} }
 return JSON.stringify({all, out});
})()"""
async def main():
    br = await zd.start(headless=False, user_data_dir=O+"_prof")
    pg = await br.get(B+"/doc/335121026")
    for i in range(14):
        await pg.sleep(4)
        if "Just a moment" not in await pg.get_content(): break
    await pg.sleep(5)
    r = await pg.evaluate(JS, await_promise=True)
    open(O+"/bundle_hits.json","w",encoding="utf-8").write(r or "")
    print((r or "")[:200])
    await br.stop()
asyncio.run(main())
