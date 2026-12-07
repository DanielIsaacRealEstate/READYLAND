import asyncio, os, re, json
import zendriver as zd
O=r"C:\Users\Owner\or_recon\ps"; os.makedirs(O,exist_ok=True)
B="https://tarrant.tx.publicsearch.us"
async def cf(pg):
    for i in range(14):
        await pg.sleep(4)
        h = await pg.get_content()
        if "Just a moment" not in h: return h
    return h
async def main():
    br = await zd.start(headless=False, user_data_dir=O+"_prof")
    pg = await br.get(B+"/results?department=RP&limit=50&offset=0&recordedDateRange=20261201%2C20261204&searchOcrText=false&searchType=quickSearch&searchValue=lis%20pendens")
    await cf(pg); await pg.sleep(5)
    h = await pg.get_content(); open(O+"/results.html","w",encoding="utf-8").write(h)
    links = await pg.evaluate("JSON.stringify([...document.querySelectorAll('a')].map(a=>a.href).filter(h=>h.indexOf('/doc/')>=0))")
    print("LINKS", links)
    rowhtml = await pg.evaluate("(document.querySelector('tbody tr')||{}).outerHTML||''"); print("ROW", rowhtml[:1500])
    # state
    st = await pg.evaluate("JSON.stringify(Object.keys(window).filter(k=>/state|store|redux|__/i.test(k)))"); print("WIN", st)
    links = json.loads(links or "[]")
    if not links:
        await pg.evaluate("document.querySelector('tbody tr td:nth-child(5)').click()")
        await pg.sleep(6); print("URL after click", pg.url)
    else:
        pg = await br.get(links[0]); await cf(pg); await pg.sleep(6)
    h = await pg.get_content(); open(O+"/doc.html","w",encoding="utf-8").write(h)
    imgs = await pg.evaluate("JSON.stringify([...document.querySelectorAll('img')].map(i=>i.src))"); print("IMGS", imgs)
    res = await pg.evaluate("JSON.stringify(performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.indexOf('publicsearch')>=0 && !/[.](js|css|svg|woff2?|ico|mjs)/.test(n)))"); print("RES", res)
    t = await pg.evaluate("document.body.innerText.slice(0,1500)"); print("TEXT", t)
    await br.stop()
asyncio.run(main())
